"""Official Buffer GraphQL API (api.buffer.com) + tus direct upload (uploads.buffer.com) client.

Verified against official Buffer Developer Documentation:
- GraphQL API: https://api.buffer.com (Bearer API key)
- Direct video upload (tus 1.0.0): https://uploads.buffer.com/uploads (requires assets:write scope)
- Required API key scopes: account:read, posts:read, posts:write, assets:read, assets:write
- Supports Facebook Reels (Pages), Instagram Reels (Business/Creator), and TikTok video posts
- Strict automatic publishing only: never falls back silently to notification-based publishing
- Reuses one uploaded asset_id across all enabled platforms
- Never blindly retries ambiguous createPost mutations on network timeout or HTTP 5xx
"""

from __future__ import annotations

import base64
import os
import re
import time
from datetime import UTC, datetime, timedelta

import requests

from ..common import iso_utc, log, redact, short_hash

BUFFER_GRAPHQL_URL = "https://api.buffer.com"
BUFFER_UPLOAD_URL = "https://uploads.buffer.com/uploads"

FREE_PLAN_MAX_CHANNELS = 3
FREE_PLAN_MAX_SCHEDULED = 10
MAX_SINGLE_TUS_BYTES = 100 * 1024 * 1024
TRANSIENT_HTTP_CODES = frozenset({408, 429, 500, 502, 503, 504})

SUPPORTED_PLATFORMS = ("facebook", "instagram", "tiktok")

QUERY_ACCOUNT = """
query GetAccount {
  account {
    id
    name
    organizations {
      id
      name
      limits {
        channels
        scheduledPosts
      }
    }
  }
}
"""

QUERY_CHANNELS = """
query GetChannels($orgId: OrganizationId!) {
  channels(input: { organizationId: $orgId }) {
    id
    name
    displayName
    service
    type
    isDisconnected
    isLocked
    isQueuePaused
    allowedActions
    scopes
    metadata {
      ... on InstagramMetadata {
        defaultToReminders
      }
      ... on TiktokMetadata {
        defaultToReminders
      }
    }
  }
}
"""

QUERY_ASSETS = """
query GetAssets($orgId: OrganizationId!, $ids: [AssetId!]!) {
  assets(input: { organizationId: $orgId, ids: $ids }) {
    edges {
      node {
        id
        status
        type
        mimeType
        source
      }
    }
  }
}
"""

QUERY_POSTS = """
query GetPosts($input: PostsInput!, $first: Int, $after: String) {
  posts(first: $first, after: $after, input: $input) {
    edges {
      node {
        id
        channelId
        status
        dueAt
        sentAt
        sharedNow
        schedulingType
        text
        error {
          message
        }
        assets {
          id
          mimeType
          status
        }
      }
    }
    pageInfo {
      hasNextPage
      endCursor
    }
  }
}
"""

MUTATION_CREATE_POST = """
mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) {
    __typename
    ... on PostActionSuccess {
      post {
        id
        channelId
        channelService
        status
        dueAt
        sentAt
        sharedNow
        shareMode
        schedulingType
        text
        assets {
          id
          mimeType
          status
        }
      }
    }
    ... on MutationError {
      message
    }
  }
}
"""


class BufferRateLimitError(RuntimeError):
    """Raised when Buffer returns HTTP 429 or signals exhausted rate-limit budget."""

    def __init__(self, message: str, *, retry_after_seconds: int = 900):
        super().__init__(message)
        self.retry_after_seconds = max(60, int(retry_after_seconds))


class BufferAmbiguousMutationError(RuntimeError):
    """Raised when a createPost mutation times out or fails ambiguously after sending."""


class BufferAmbiguousChannelError(ValueError):
    """Raised when multiple connected Buffer channels match a platform and require explicit selection."""

    def __init__(self, platform: str, candidates: list[dict]):
        self.platform = platform
        self.candidates = candidates
        labels = ", ".join(f"{c['label']} (selector={c['fingerprint']})" for c in candidates)
        super().__init__(
            f"Multiple {platform} channels connected in Buffer: {labels}. "
            f"Re-run Setup and select the exact {platform} channel name or selector."
        )


def _normalize_match(value: str) -> str:
    return re.sub(r"^@", "", (value or "").strip()).lower()


def parse_rate_limits(headers: dict) -> dict[str, dict[str, int]]:
    """Parse Buffer structured RateLimit HTTP headers (e.g. '\"15m\"; r=140; t=820')."""
    raw = headers.get("RateLimit") or headers.get("ratelimit") or ""
    if not raw:
        return {}
    limits: dict[str, dict[str, int]] = {}
    for match in re.finditer(r'"([^"]+)"\s*;\s*r=(\d+)\s*;\s*t=(\d+)', raw):
        limits[match.group(1)] = {"remaining": int(match.group(2)), "reset_seconds": int(match.group(3))}
    return limits


def build_create_post_input(
    *,
    platform: str,
    channel_id: str,
    text: str,
    asset_id: str,
    due_at: str,
) -> dict:
    """Build verified Buffer CreatePostInput for Facebook Reels, Instagram Reels, or TikTok.

    Always sets schedulingType='automatic' and saveToDraft=False so Buffer never
    silently falls back to mobile reminder notifications.
    """
    if platform not in SUPPORTED_PLATFORMS:
        raise ValueError(f"Unsupported Buffer platform: {platform}")
    if not channel_id or not asset_id or not text.strip():
        raise ValueError("channel_id, asset_id, and caption text are required")
    utc_due = iso_utc(due_at)
    if not utc_due:
        raise ValueError("Valid ISO-8601 due_at timestamp is required for scheduling")

    if platform == "facebook":
        return {
            "channelId": channel_id,
            "text": text,
            "schedulingType": "automatic",
            "mode": "customScheduled",
            "saveToDraft": False,
            "dueAt": utc_due,
            "assets": [{"video": {"id": asset_id}}],
            "metadata": {"facebook": {"type": "reel"}},
        }
    if platform == "instagram":
        return {
            "channelId": channel_id,
            "text": text,
            "schedulingType": "automatic",
            "mode": "customScheduled",
            "saveToDraft": False,
            "dueAt": utc_due,
            "assets": [{"video": {"id": asset_id, "metadata": {"thumbnailOffset": 1000}}}],
            "metadata": {
                "instagram": {
                    "type": "reel",
                    "shouldShareToFeed": True,
                    "isAiGenerated": False,
                }
            },
        }
    return {
        "channelId": channel_id,
        "text": text,
        "schedulingType": "automatic",
        "mode": "customScheduled",
        "saveToDraft": False,
        "dueAt": utc_due,
        "assets": [{"video": {"id": asset_id, "metadata": {"thumbnailOffset": 1000}}}],
        "metadata": {
            "tiktok": {
                "isAiGenerated": False,
                "isBrandedContent": False,
                "isBrandOrganic": False,
            }
        },
    }


def validate_channel_auto_publish(platform: str, channel: dict) -> list[str]:
    """Return a list of blocking issues preventing automatic publishing on this channel."""
    issues: list[str] = []
    if channel.get("isDisconnected"):
        issues.append(f"{platform} channel is disconnected in Buffer — reconnect it in Buffer Settings > Channels")
    if channel.get("isLocked"):
        issues.append(f"{platform} channel is locked on the current Buffer plan (Free plan allows up to 3 channels)")
    actions = channel.get("allowedActions") or []
    if actions and "scheduleUpdates" not in actions:
        issues.append(f"Buffer API key/account lacks 'scheduleUpdates' permission on {platform} channel")

    ch_type = (channel.get("type") or "").strip().lower()
    meta = channel.get("metadata") or {}

    if platform == "facebook" and ch_type and ch_type != "page":
        issues.append(
            f"Facebook channel type is '{ch_type}', but automatic Facebook Reels publishing requires a Facebook Page ('page')"
        )
    if platform == "instagram":
        if ch_type and ch_type not in ("business", "creator"):
            issues.append(
                f"Instagram channel type is '{ch_type}', but automatic Instagram Reels publishing requires a Business or Creator Professional account"
            )
        if meta.get("defaultToReminders") is True:
            issues.append(
                "Instagram channel defaults to mobile reminders instead of automatic publishing — enable direct auto-publishing in Buffer"
            )
    if platform == "tiktok" and meta.get("defaultToReminders") is True:
        issues.append(
            "TikTok channel defaults to mobile reminders instead of automatic publishing — enable Direct Post in Buffer"
        )
    return issues


class BufferClient:
    """Lightweight official Buffer GraphQL + tus direct upload client."""

    def __init__(self, api_key: str | None = None, *, session: requests.Session | None = None, sleep_fn=time.sleep):
        self.api_key = (
            api_key
            if api_key is not None
            else (os.environ.get("BUFFER_API_KEY") or os.environ.get("QVIDEO_BUFFER_API_KEY") or "")
        ).strip()
        self.session = session or requests.Session()
        self.sleep = sleep_fn
        self.last_rate_limits: dict[str, dict[str, int]] = {}

    def _require_key(self) -> None:
        if not self.api_key:
            raise ValueError("Missing BUFFER_API_KEY environment variable")

    def rate_limit_exhausted(self, *, reserve: int = 5) -> tuple[bool, int]:
        """Return (is_low, recommended_cooldown_seconds) based on latest Buffer RateLimit headers."""
        max_wait = 0
        low = False
        for window, info in self.last_rate_limits.items():
            rem = int(info.get("remaining", 999))
            reset_s = int(info.get("reset_seconds", 900))
            if rem <= reserve:
                low = True
                max_wait = max(max_wait, reset_s)
                log("buffer_rate_limit_low", window=window, remaining=rem, reset_seconds=reset_s)
        return low, max_wait

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict | None = None,
        retries: int = 3,
        retry_on_ambiguous: bool = True,
        timeout: tuple[int, int] = (10, 120),
        **kwargs,
    ) -> requests.Response:
        self._require_key()
        req_headers = {"Authorization": f"Bearer {self.api_key}", **(headers or {})}
        max_attempts = retries if retry_on_ambiguous else 1
        for attempt in range(max_attempts):
            try:
                resp = self.session.request(method, url, headers=req_headers, timeout=timeout, **kwargs)
                parsed_rl = parse_rate_limits(resp.headers)
                if parsed_rl:
                    self.last_rate_limits = parsed_rl
                if resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", 0) or 0)
                    if not retry_on_ambiguous or attempt == max_attempts - 1 or retry_after > 30:
                        raise BufferRateLimitError(
                            f"Buffer API rate limit hit (HTTP 429): {redact(resp.text, (self.api_key,))}",
                            retry_after_seconds=retry_after or 900,
                        )
                    wait = max(2**attempt, min(retry_after or 2, 30))
                    log("buffer_http_retry", method=method, status=429, wait_s=wait)
                    self.sleep(wait)
                    continue
                if resp.status_code in TRANSIENT_HTTP_CODES:
                    if not retry_on_ambiguous:
                        raise BufferAmbiguousMutationError(
                            f"Ambiguous HTTP {resp.status_code} during write mutation: {redact(resp.text, (self.api_key,))}"
                        )
                    if attempt == max_attempts - 1:
                        raise RuntimeError(
                            f"Buffer HTTP {resp.status_code} after {max_attempts} attempts: {redact(resp.text, (self.api_key,))}"
                        )
                    wait = 2**attempt
                    log("buffer_http_retry", method=method, status=resp.status_code, wait_s=wait)
                    self.sleep(wait)
                    continue
                return resp
            except (requests.Timeout, requests.ConnectionError) as exc:
                msg = redact(exc, (self.api_key,))
                if not retry_on_ambiguous:
                    raise BufferAmbiguousMutationError(f"Ambiguous network failure during write mutation: {msg}") from exc
                if attempt == max_attempts - 1:
                    raise RuntimeError(f"Buffer network error after {max_attempts} attempts: {msg}") from exc
                log("buffer_network_retry", method=method, attempt=attempt + 1, error=msg)
                self.sleep(2**attempt)
        raise RuntimeError("Unreachable Buffer request loop")

    def graphql(self, query: str, variables: dict | None = None) -> dict:
        """Execute a GraphQL query or mutation against https://api.buffer.com."""
        is_mutation = query.lstrip().startswith("mutation")
        resp = self._request(
            "POST",
            BUFFER_GRAPHQL_URL,
            headers={"Content-Type": "application/json"},
            json={"query": query, "variables": variables or {}},
            retry_on_ambiguous=not is_mutation,
            timeout=(10, 60),
        )
        if resp.status_code == 401:
            raise ValueError("Buffer API key rejected (HTTP 401): check that BUFFER_API_KEY is valid and active")
        if resp.status_code == 403:
            raise ValueError(
                "Buffer API permission denied (HTTP 403): ensure API key has account:read, posts:read, posts:write, assets:read, and assets:write scopes"
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"Buffer GraphQL HTTP {resp.status_code}: {redact(resp.text, (self.api_key,))}")
        body = resp.json()
        if body.get("errors"):
            msgs = "; ".join(str(e.get("message", e)) for e in body["errors"])
            raise RuntimeError(f"Buffer GraphQL error: {redact(msgs, (self.api_key,))}")
        return body.get("data") or {}

    def discover_channels(
        self,
        *,
        enabled_platforms: tuple[str, ...] = SUPPORTED_PLATFORMS,
        channel_selectors: dict[str, str] | None = None,
    ) -> dict:
        """Discover Buffer organizations and resolve each enabled platform channel safely."""
        acct = (self.graphql(QUERY_ACCOUNT)).get("account") or {}
        orgs = acct.get("organizations") or []
        if not orgs:
            raise ValueError("Authenticated Buffer account has no organizations")

        selectors = {k: (v or "").strip() for k, v in (channel_selectors or {}).items()}
        by_platform: dict[str, list[dict]] = {p: [] for p in SUPPORTED_PLATFORMS}
        all_connected: list[dict] = []

        for org in orgs:
            org_limits = org.get("limits") or {}
            org_scheduled_cap = int(org_limits.get("scheduledPosts") or FREE_PLAN_MAX_SCHEDULED)
            org_channels_cap = int(org_limits.get("channels") or FREE_PLAN_MAX_CHANNELS)
            channels = (self.graphql(QUERY_CHANNELS, {"orgId": org["id"]})).get("channels") or []
            for ch in channels:
                service = (ch.get("service") or "").strip().lower()
                label = ch.get("displayName") or ch.get("name") or service
                record = {
                    "organization_id": org["id"],
                    "organization_name": org.get("name") or "",
                    "org_scheduled_limit": org_scheduled_cap,
                    "org_channels_limit": org_channels_cap,
                    "effective_max_scheduled": min(org_scheduled_cap, FREE_PLAN_MAX_SCHEDULED),
                    "channel_id": ch["id"],
                    "fingerprint": short_hash(ch["id"]),
                    "service": service,
                    "type": (ch.get("type") or "").strip().lower(),
                    "name": ch.get("name") or "",
                    "display_name": ch.get("displayName") or "",
                    "label": label,
                    "is_disconnected": bool(ch.get("isDisconnected")),
                    "is_locked": bool(ch.get("isLocked")),
                    "is_queue_paused": bool(ch.get("isQueuePaused")),
                    "allowed_actions": ch.get("allowedActions") or [],
                    "scopes": ch.get("scopes") or [],
                    "default_to_reminders": bool((ch.get("metadata") or {}).get("defaultToReminders")),
                    "auto_publish_issues": validate_channel_auto_publish(service, ch)
                    if service in SUPPORTED_PLATFORMS
                    else [],
                }
                all_connected.append(record)
                if service in by_platform:
                    by_platform[service].append(record)

        resolved: dict[str, dict] = {}
        missing: list[str] = []
        incompatible: dict[str, list[str]] = {}
        ambiguous: dict[str, list[dict]] = {}

        for platform in enabled_platforms:
            candidates = by_platform.get(platform) or []
            if not candidates:
                missing.append(platform)
                continue
            selector = selectors.get(platform, "")
            chosen = None
            if selector:
                sel_norm = _normalize_match(selector)
                matches = [
                    c
                    for c in candidates
                    if c["fingerprint"] == selector.lower()
                    or c["channel_id"] == selector
                    or _normalize_match(c["name"]) == sel_norm
                    or _normalize_match(c["display_name"]) == sel_norm
                ]
                if len(matches) == 1:
                    chosen = matches[0]
                elif len(matches) > 1:
                    ambiguous[platform] = matches
                    continue
                else:
                    missing.append(f"{platform} (selector '{selector}' not found)")
                    continue
            elif len(candidates) == 1:
                chosen = candidates[0]
            else:
                ambiguous[platform] = candidates
                continue

            if chosen["auto_publish_issues"]:
                incompatible[platform] = chosen["auto_publish_issues"]
            resolved[platform] = chosen

        # Enforce same organization if multiple platforms are resolved so a single tus asset can be shared.
        org_ids = {c["organization_id"] for c in resolved.values()}
        return {
            "organizations_count": len(orgs),
            "total_connected_channels": len(all_connected),
            "resolved": resolved,
            "missing": missing,
            "ambiguous": ambiguous,
            "incompatible": incompatible,
            "shared_organization_id": next(iter(org_ids)) if len(org_ids) == 1 else None,
            "multiple_organizations": len(org_ids) > 1,
            "rate_limits": self.last_rate_limits,
        }

    def upload_video_tus(self, org_id: str, filename: str, video_bytes: bytes) -> dict:
        """Upload MP4 bytes once via Buffer's tus 1.0.0 endpoint and wait until status == ready."""
        if not filename.lower().endswith(".mp4"):
            filename = f"{filename}.mp4"
        if not video_bytes:
            raise ValueError("Cannot upload an empty video file")
        if len(video_bytes) > MAX_SINGLE_TUS_BYTES:
            raise ValueError("Video exceeds 100 MB single-request tus limit")

        b64_name = base64.b64encode(filename.encode("utf-8")).decode("ascii")
        b64_org = base64.b64encode(str(org_id).encode("utf-8")).decode("ascii")
        resp = self._request(
            "POST",
            BUFFER_UPLOAD_URL,
            headers={
                "Tus-Resumable": "1.0.0",
                "Content-Type": "application/offset+octet-stream",
                "Upload-Length": str(len(video_bytes)),
                "Upload-Metadata": f"filename {b64_name},organizationId {b64_org}",
            },
            data=video_bytes,
            retries=3,
            retry_on_ambiguous=True,
            timeout=(15, 180),
        )
        if resp.status_code == 403:
            raise ValueError(
                "Buffer upload returned HTTP 403: ensure your Buffer API key includes the 'assets:write' scope"
            )
        if resp.status_code not in (200, 201, 202):
            raise RuntimeError(f"Buffer tus upload failed (HTTP {resp.status_code}): {redact(resp.text, (self.api_key,))}")
        asset = resp.json()
        asset_id = asset.get("id")
        if not asset_id:
            raise RuntimeError(f"Buffer tus upload returned no asset ID: {redact(resp.text, (self.api_key,))}")
        status = (asset.get("status") or "").lower()
        if status == "ready":
            return asset
        if status == "failed":
            raise RuntimeError(f"Buffer rejected uploaded video asset {asset_id}")
        return self.wait_for_asset_ready(org_id, asset_id)

    def wait_for_asset_ready(self, org_id: str, asset_id: str, *, max_polls: int = 6) -> dict:
        """Poll Buffer assets query with documented 5s->10s->20s->40s->60s backoff until ready."""
        wait_s = 5
        for _ in range(max_polls):
            self.sleep(wait_s)
            data = self.graphql(QUERY_ASSETS, {"orgId": org_id, "ids": [asset_id]})
            edges = (data.get("assets") or {}).get("edges") or []
            if not edges:
                raise RuntimeError(f"Buffer asset {asset_id} not found while polling")
            node = edges[0]["node"]
            status = (node.get("status") or "").lower()
            if status == "ready":
                return node
            if status == "failed":
                raise RuntimeError(f"Buffer video asset {asset_id} failed transcoding")
            wait_s = min(wait_s * 2, 60)
        raise RuntimeError(f"Buffer video asset {asset_id} still processing after {max_polls} polls")

    def create_scheduled_video_post(
        self,
        *,
        platform: str,
        channel_id: str,
        text: str,
        asset_id: str,
        due_at: str,
    ) -> dict:
        """Schedule an automatic video post on Facebook Reels, Instagram Reels, or TikTok."""
        post_input = build_create_post_input(
            platform=platform,
            channel_id=channel_id,
            text=text,
            asset_id=asset_id,
            due_at=due_at,
        )
        res = (self.graphql(MUTATION_CREATE_POST, {"input": post_input})).get("createPost") or {}
        if res.get("__typename") != "PostActionSuccess" or not res.get("post"):
            raise RuntimeError(
                f"Buffer createPost ({platform}) failed ({res.get('__typename', 'Unknown')}): "
                f"{redact(res.get('message', res), (self.api_key,))}"
            )
        post = res["post"]
        if not post.get("id") or post.get("channelId") != channel_id:
            raise RuntimeError(f"Buffer createPost ({platform}) returned unexpected channel or empty post ID")
        if (post.get("schedulingType") or "").lower() not in ("", "automatic"):
            raise RuntimeError(
                f"Buffer createPost ({platform}) unexpectedly returned schedulingType='{post.get('schedulingType')}'"
            )
        if not (post.get("assets") or []):
            raise RuntimeError(f"Buffer createPost ({platform}) returned post without attached video asset")
        return post

    def list_channel_posts(
        self,
        org_id: str,
        channel_id: str,
        *,
        statuses: tuple[str, ...] = ("draft", "scheduled", "sending", "sent", "error"),
        limit: int = 100,
    ) -> list[dict]:
        """List posts for a Buffer channel with cursor pagination (never modifies or deletes user posts)."""
        posts: list[dict] = []
        cursor = None
        while len(posts) < limit:
            data = self.graphql(
                QUERY_POSTS,
                {
                    "first": min(50, limit - len(posts)),
                    "after": cursor,
                    "input": {
                        "organizationId": org_id,
                        "filter": {"channelIds": [channel_id], "status": list(statuses)},
                    },
                },
            )
            res = data.get("posts") or {}
            edges = res.get("edges") or []
            posts.extend(e["node"] for e in edges if e.get("node"))
            page = res.get("pageInfo") or {}
            if not page.get("hasNextPage") or not page.get("endCursor"):
                break
            cursor = page["endCursor"]
        return posts


def cooldown_until_iso(seconds: int, *, now_dt: datetime | None = None) -> str:
    """Compute ISO-8601 UTC timestamp for rate-limit cooldown persistence."""
    base = (now_dt or datetime.now(UTC)).astimezone(UTC)
    return (base + timedelta(seconds=max(60, int(seconds)))).isoformat(timespec="seconds").replace("+00:00", "Z")
