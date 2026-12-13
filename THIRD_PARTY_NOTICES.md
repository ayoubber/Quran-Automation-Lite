# Third-Party Notices & Asset Licenses

Quran Automation Lite's original Python code, GitHub Actions workflows, tests, and documentation are licensed under the **MIT License** (`LICENSE`).

Third-party fonts, Quran text, timing datasets, recitation recordings, and nature photographs are governed by their own licenses and terms, audited below.

---

## 1. Bundled Assets (Included in Repository)

### Amiri & Amiri Quran Fonts (`assets/font/`)
- **Files:** `AmiriQuran.ttf`, `Amiri-Regular.ttf`, `OFL.txt`
- **Source:** [Alif Type — Amiri v1.003](https://github.com/aliftype/amiri/tree/1.003)
- **Copyright:** Copyright 2010–2022 The Amiri Project Authors
- **License:** [SIL Open Font License 1.1](assets/font/OFL.txt)
- **Compliance:** Included unmodified alongside the full `OFL.txt` notice. Fonts may not be sold by themselves.

### Tanzil Uthmani Quran Text & Surah Metadata (`assets/text/`)
- **Files:** `quran-uthmani.txt` (SHA-256 `6933e133dd56db778c801bf738848454e43648105a151e8d84d86a7cae39ec5f`), `quran-data.xml` (SHA-256 `8867c1d88191472adec9db694b3cd9f135b1a2ef580574d32cf888dcb22c5c7a`)
- **Source:** [Tanzil Project](https://tanzil.net/) — Uthmani Version 1.1 (`txt-2` export with pause marks, sajdah signs, and tatweel)
- **License:** [Creative Commons Attribution 3.0 Unported (CC BY 3.0)](https://tanzil.net/docs/Text_License)
- **Compliance:**
  - Text is preserved verbatim without modification (enforced by SHA-256 verification on every run).
  - Original Tanzil copyright notice is preserved intact at the end of `assets/text/quran-uthmani.txt`.
  - Attribution and link to `https://tanzil.net/` are embedded in every generated MP4 file comment, post caption, and project documentation.

### Word-Timing Checksum Index (`data/timing-index.json`)
- **Source:** Derived Git blob SHA-1 checksums from [`its3li/quran-word-timings`](https://github.com/its3li/quran-word-timings/tree/32957d65bb0548b775661995bfb406c1cea632de) (commit `32957d65bb0548b775661995bfb406c1cea632de`)
- **License:** [CC0 1.0 Universal](https://github.com/its3li/quran-word-timings/blob/32957d65bb0548b775661995bfb406c1cea632de/LICENSE)

### Pre-Screened Passage Catalogs (`data/passages-15-20s.csv`, `data/passages-10-15s.csv`)
- **Content:** Curated passage boundary coordinates (Surah, start/end Ayah, millisecond boundaries, and verification hashes) cross-checked across:
  - Tanzil Project Uthmani 1.1 text
  - MP3Quran v4 official timings
  - `its3li/quran-word-timings` (CC0 1.0)
  - Quranic Semantic Units (QSU) boundary dataset (Mendeley Data)
  - QUD Technologies Quranic Universal Audio (`QUD-Technologies/quranic-universal-audio`, release `v5.2.0`)
  - WebRTC VAD inter-ayah pause checks
- **Accuracy Disclosure:** Every catalog row is explicitly marked `human_verified=false`. Automated multi-source alignment and pause verification reduces cutting errors substantially, **but is never represented as qualified human scholarly certification**. Please open an issue immediately if you notice any recitation or display discrepancy.

---

## 2. Externally Fetched Media (Downloaded On-Demand at Runtime, Not Bundled in Git)

### Quran Recitation Audio — Sheikh Muhammad Al-Luhaidan (`muhammad-luhaidan/r1`)
- **Source:** [MP3Quran](https://mp3quran.net/) CDN (`https://cdn.mp3quran.net/audio/muhammad-luhaidan/r1/{NNN}.mp3`), Hafs 'an 'Asim
- **Redistribution Policy:** Audio files are **not** stored in this repository. They are fetched on-demand at runtime and cryptographically verified against pinned SHA-256 checksums.
- **Published Terms:** MP3Quran's [Privacy & Copyright Policy](https://mp3quran.net/eng/privacy) explicitly states: *"All rights are available to everyone, and we allow copying any material on the site or using any URL on the website."*
- **Transparency Note:** Attribution to `MP3Quran.net` is included in every video's metadata and caption. Users publishing publicly remain responsible for complying with local regulations and each social platform's copyright policies (e.g., automated audio matching systems).

### Nature Background Photographs (`data/nature-library.json`)
- **Count:** 56 visually screened landscape/nature photographs (downloaded on-demand and SHA-256 verified against `original_sha256`; raw image files are not redistributed in Git, except the three small sample preview renders in `docs/assets/`).
- **License:** Every entry in `data/nature-library.json` is verified **[CC0 1.0 Universal (Public Domain Dedication)](https://creativecommons.org/publicdomain/zero/1.0/)**.
- **Attribution:** Even though CC0 does not legally require attribution, Quran Automation Lite records the original creator name, source URL, and CC0 license link inside every rendered MP4's metadata comment and post caption.
- **Sample Previews (`docs/assets/preview-*.png`):** Rendered with verified CC0 photographs from `data/nature-library.json` (photographers: *StockyPics* and *Image Catalog*, Flickr CC0 1.0).

---

## 3. Runtime Software Dependencies

- **Python** (PSF License)
- **FFmpeg / FFprobe** with `libass`, `HarfBuzz`, `FriBidi`, `libx264`, `aac` (LGPL / GPL — installed directly from Ubuntu APT repositories on GitHub Actions runners; not bundled in this repository)
- **Pillow** (MIT-CMU License)
- **requests** (Apache-2.0 License), **urllib3** (MIT), **certifi** (MPL-2.0), **charset-normalizer** (MIT), **idna** (BSD-3-Clause)
- **tzdata** (Apache-2.0 License)
