"""Unit tests for the official Buffer GraphQL + tus direct upload client."""

from __future__ import annotations

import base64
import unittest

import requests

from qvideo.publishing.buffer_client import (
    BUFFER_GRAPHQL_URL,
    BUFFER_UPLOAD_URL,
    BufferAmbiguousMutationError,
    BufferClient,
    BufferRateLimitError,
    build_create_post_input,
    parse_rate_limits,
    validate_channel_auto_publish,
)


class _FakeResponse:
    def __init__(self, status_code=200, json_data=None, text="", headers=None):
        self.status_code = status_code
        self._json = json_data
        self.text = text if text else ("" if json_data is None else str(json_data))
        self.headers = headers or {}

    def json(self):
        return self._json


class _FakeSession:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.handler(method, url, kwargs)


class BufferClientTests(unittest.TestCase):
    def test_create_post_payloads_match_official_schema(self):
        fb = build_create_post_input(
            platform="facebook",
            channel_id="ch_fb",
            text="سورة الرحمن",
            asset_id="asset_1",
            due_at="2026-12-20T09:00:00Z",
        )
        self.assertEqual(fb["schedulingType"], "automatic")
        self.assertEqual(fb["mode"], "customScheduled")
        self.assertFalse(fb["saveToDraft"])
        self.assertEqual(fb["metadata"], {"facebook": {"type": "reel"}})
        self.assertEqual(fb["assets"], [{"video": {"id": "asset_1"}}])

        ig = build_create_post_input(
            platform="instagram",
            channel_id="ch_ig",
            text="سورة الرحمن",
            asset_id="asset_1",
            due_at="2026-12-20T09:00:00Z",
        )
        self.assertEqual(
            ig["metadata"],
            {"instagram": {"type": "reel", "shouldShareToFeed": True, "isAiGenerated": False}},
        )
        self.assertEqual(ig["assets"][0]["video"]["metadata"]["thumbnailOffset"], 1000)

        tt = build_create_post_input(
            platform="tiktok",
            channel_id="ch_tt",
            text="سورة الرحمن",
            asset_id="asset_1",
            due_at="2026-12-20T09:00:00Z",
        )
        self.assertEqual(
            tt["metadata"],
            {"tiktok": {"isAiGenerated": False, "isBrandedContent": False, "isBrandOrganic": False}},
        )
        self.assertEqual(tt["assets"][0]["video"]["metadata"]["thumbnailOffset"], 1000)

    def test_auto_publish_compatibility_blocks_notification_or_wrong_account_types(self):
        self.assertEqual(
            validate_channel_auto_publish("facebook", {"type": "page", "allowedActions": ["scheduleUpdates"]}),
            [],
        )
        self.assertTrue(validate_channel_auto_publish("facebook", {"type": "group"}))
        self.assertTrue(validate_channel_auto_publish("facebook", {"type": "profile"}))

        self.assertEqual(
            validate_channel_auto_publish(
                "instagram", {"type": "business", "metadata": {"defaultToReminders": False}}
            ),
            [],
        )
        self.assertTrue(validate_channel_auto_publish("instagram", {"type": "profile"}))
        self.assertTrue(
            validate_channel_auto_publish("instagram", {"type": "creator", "metadata": {"defaultToReminders": True}})
        )
        self.assertTrue(
            validate_channel_auto_publish("tiktok", {"type": "profile", "metadata": {"defaultToReminders": True}})
        )
        self.assertTrue(validate_channel_auto_publish("tiktok", {"isDisconnected": True}))
        self.assertTrue(validate_channel_auto_publish("tiktok", {"isLocked": True}))

    def test_channel_discovery_and_multi_channel_disambiguation(self):
        def handler(method, url, kwargs):
            q = kwargs["json"]["query"]
            if "GetAccount" in q:
                return _FakeResponse(
                    200,
                    {
                        "data": {
                            "account": {
                                "id": "acc_1",
                                "name": "Demo",
                                "organizations": [
                                    {"id": "org_1", "name": "Org", "limits": {"channels": 3, "scheduledPosts": 10}}
                                ],
                            }
                        }
                    },
                    headers={"RateLimit": '"15m"; r=140; t=800, "24h"; r=590; t=80000'},
                )
            return _FakeResponse(
                200,
                {
                    "data": {
                        "channels": [
                            {"id": "fb_1", "service": "facebook", "type": "page", "name": "Page One", "displayName": "Page One"},
                            {"id": "fb_2", "service": "facebook", "type": "page", "name": "Page Two", "displayName": "Page Two"},
                            {"id": "ig_1", "service": "instagram", "type": "business", "name": "@quran_ig", "displayName": "@quran_ig"},
                            {"id": "tt_1", "service": "tiktok", "type": "profile", "name": "@quran_tt", "displayName": "@quran_tt"},
                        ]
                    }
                },
            )

        client = BufferClient("secret-key-123", session=_FakeSession(handler), sleep_fn=lambda _: None)
        # Without explicit selector, 2 Facebook pages must be flagged as ambiguous (never guess!)
        res = client.discover_channels(enabled_platforms=("facebook", "instagram", "tiktok"))
        self.assertIn("facebook", res["ambiguous"])
        self.assertEqual(len(res["ambiguous"]["facebook"]), 2)
        self.assertIn("instagram", res["resolved"])
        self.assertIn("tiktok", res["resolved"])
        self.assertEqual(client.last_rate_limits["15m"]["remaining"], 140)

        # With explicit selector (either display name or fingerprint), resolves cleanly!
        fp = res["ambiguous"]["facebook"][1]["fingerprint"]
        res2 = client.discover_channels(
            enabled_platforms=("facebook", "instagram", "tiktok"),
            channel_selectors={"facebook": fp},
        )
        self.assertFalse(res2["ambiguous"])
        self.assertEqual(res2["resolved"]["facebook"]["channel_id"], "fb_2")

    def test_tus_direct_upload_and_polling_backoff(self):
        polls = {"n": 0}
        sleeps = []

        def handler(method, url, kwargs):
            if url == BUFFER_UPLOAD_URL:
                hdrs = kwargs["headers"]
                self.assertEqual(hdrs["Tus-Resumable"], "1.0.0")
                self.assertEqual(hdrs["Content-Type"], "application/offset+octet-stream")
                self.assertIn(base64.b64encode(b"org_1").decode("ascii"), hdrs["Upload-Metadata"])
                return _FakeResponse(201, {"id": "asset_99", "status": "processing"})
            self.assertEqual(url, BUFFER_GRAPHQL_URL)
            polls["n"] += 1
            st = "ready" if polls["n"] >= 2 else "processing"
            return _FakeResponse(200, {"data": {"assets": {"edges": [{"node": {"id": "asset_99", "status": st}}]}}})

        client = BufferClient("secret-key-123", session=_FakeSession(handler), sleep_fn=sleeps.append)
        asset = client.upload_video_tus("org_1", "quran_055.mp4", b"\x00\x00\x00\x18ftypmp42")
        self.assertEqual(asset["id"], "asset_99")
        self.assertEqual(asset["status"], "ready")
        self.assertEqual(sleeps, [5, 10])

    def test_mutation_timeout_never_retries_blindly_and_redacts_key(self):
        calls = {"n": 0}

        def handler(method, url, kwargs):
            calls["n"] += 1
            raise requests.Timeout("timed out with Bearer super-secret-api-key-999")

        client = BufferClient("super-secret-api-key-999", session=_FakeSession(handler), sleep_fn=lambda _: None)
        with self.assertRaises(BufferAmbiguousMutationError) as ctx:
            client.create_scheduled_video_post(
                platform="instagram",
                channel_id="ch_ig",
                text="caption",
                asset_id="asset_1",
                due_at="2026-12-20T09:00:00Z",
            )
        # Exactly 1 attempt — never blindly retries a write mutation!
        self.assertEqual(calls["n"], 1)
        self.assertNotIn("super-secret-api-key-999", str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))

    def test_rate_limit_429_and_header_parser(self):
        parsed = parse_rate_limits({"RateLimit": '"15m"; r=4; t=612, "30d"; r=2400; t=90000'})
        self.assertEqual(parsed["15m"], {"remaining": 4, "reset_seconds": 612})

        def handler(method, url, kwargs):
            return _FakeResponse(429, text="rate limit exceeded", headers={"Retry-After": "120"})

        client = BufferClient("key-123", session=_FakeSession(handler), sleep_fn=lambda _: None)
        with self.assertRaises(BufferRateLimitError) as ctx:
            client.graphql("query { account { id } }")
        self.assertEqual(ctx.exception.retry_after_seconds, 120)


if __name__ == "__main__":
    unittest.main()
