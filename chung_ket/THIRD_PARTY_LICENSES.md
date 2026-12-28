# Third-Party Licenses & Compliance Transparency

This repository (**SPaDe Cutting Plan Studio**, team `UIT.BTTN.SPaDe`) is licensed under the **Apache License, Version 2.0** ([LICENSE](./LICENSE)), except for third-party components and font assets listed below, which retain their original licenses.

## 1. License Compatibility Summary

An exhaustive audit of all lockfiles (`solver/Cargo.lock`, `frontend/package-lock.json`, Python `.venv` package metadata & wheel SBOMs, and bundled assets) confirms:

- **Zero Strong Copyleft (`GPL-2.0`, `GPL-3.0` without runtime exception, or `AGPL-3.0`)** dependencies exist anywhere in the Rust solver, Python backend, or React frontend.
- **Weak Copyleft components** are strictly isolated and fully compatible with `Apache-2.0`:
  - `jagua-rs 2.0.0` (`MPL-2.0` — file-level weak copyleft): consumed as an **unmodified external crate** from crates.io under MPL-2.0 Section 3.3 (*Larger Work*).
  - `GEOS` (`LGPL-2.1`) & `libquadmath` (`LGPL-2.1-or-later`): dynamically linked native libraries inside upstream `shapely` / `scipy` PyPI wheels (not vendored or statically linked by this repository).
  - `certifi` (`MPL-2.0`): transitive Python CA bundle installed via `pip`.
  - `lightningcss` (`MPL-2.0`): build-time `devDependency` of Tailwind CSS v4 (not distributed in runtime output).
- **Font assets** (`IBM Plex Sans` & `IBM Plex Mono`) are governed separately by **SIL Open Font License 1.1** (`frontend/public/fonts/OFL.txt`).

---

## 2. Rust Dependencies (`solver/Cargo.toml`, `solver/Cargo.lock`)

| Crate | Version | Scope | License | Upstream / Notes |
|---|---:|---|---|---|
| `sparrow` *(vendored & modified)* | `0.3.0` | Direct (vendored) | **MIT** | https://github.com/JeroenGar/sparrow — Copyright (c) 2025 Jeroen Gardeyn, KU Leuven. Original `LICENSE` & `CITATION.cff` preserved in `solver/vendor/sparrow/`. Modifications documented in [NOTICE](./NOTICE). |
| `jagua-rs` | `2.0.0` | Direct (crates.io) | **MPL-2.0** | https://github.com/JeroenGar/jagua-rs — Unmodified external crate (file-level copyleft). |
| `i_overlay` | `4.5.2` | Transitive (`geo`/`jagua-rs`) | **MIT OR Apache-2.0** | https://github.com/iShape-Rust/iOverlay |
| `rstar` | `0.12.2` | Transitive (`geo`/`jagua-rs`) | **MIT OR Apache-2.0** | https://github.com/georust/rstar |
| `geo`, `geo-types` | `0.33.1` / `0.7.21` | Transitive (`jagua-rs`) | **MIT OR Apache-2.0** | https://github.com/georust/geo |
| `i_float`, `i_key_sort`, `i_shape`, `i_tree` | lock | Transitive (`i_overlay`) | **MIT** | iShape-Rust geometry primitives |
| `rayon` | `1.12.0` | Direct | **MIT OR Apache-2.0** | https://github.com/rayon-rs/rayon |
| `serde`, `serde_json` | `1.0.230` / `1.0.157` | Direct | **MIT OR Apache-2.0** | https://github.com/serde-rs/serde |
| `flate2` | `1.1.11` | Direct | **MIT OR Apache-2.0** | https://github.com/rust-lang/flate2-rs |
| `anyhow`, `rand`, `rand_distr`, `log` | lock | Direct | **MIT OR Apache-2.0** | Standard Rust ecosystem crates |
| `slotmap` | `1.1.1` | Transitive (`sparrow`/`jagua-rs`) | **Zlib** | https://github.com/orlp/slotmap |
| `svg` | `0.18.0` | Transitive (`sparrow`/`jagua-rs`) | **Apache-2.0 OR MIT** | https://github.com/bodoni/svg |
| `float-cmp`, `ordered-float`, `itertools`, `numfmt`, `tap` | lock | Transitive (`sparrow`) | **MIT** | Numerical & iterator utilities |
| `unicode-ident` | `1.0.27` | Transitive | **(MIT OR Apache-2.0) AND Unicode-3.0** | Unicode identifier tables |
| `r-efi` | `7.2.0` | Transitive | **MIT OR Apache-2.0 OR LGPL-2.1-or-later** | Permissive option (`MIT` / `Apache-2.0`) elected |
| Remaining 58 transitive crates | lock | Transitive | **MIT / Apache-2.0 / 0BSD / Unlicense** | All permissive |

> **Binary Distribution Note (MPL-2.0 Section 3.2):** If pre-compiled `finals-nest` or `finals-worker` binaries are distributed (e.g., via GitHub Releases), recipients may obtain the unmodified source code of `jagua-rs 2.0.0` (MPL-2.0) at https://github.com/JeroenGar/jagua-rs and https://crates.io/crates/jagua-rs.

---

## 3. Python Dependencies (`requirements.txt`, `backend/requirements.txt`)

| Package | Tested Version | License | Notes |
|---|---:|---|---|
| `fastapi` | `0.168.5` | **MIT** | Web API framework |
| `uvicorn` | `0.58.0` | **BSD-3-Clause** | ASGI server |
| `starlette` | `1.11.2` | **BSD-3-Clause** | ASGI toolkit (via FastAPI) |
| `pydantic`, `pydantic_core` | `2.14.4` / `2.50.5` | **MIT** | Schema validation |
| `httpx`, `httpcore` | `0.29.0` / `1.0.9` | **BSD-3-Clause** | HTTP keep-alive client (Orchestrator) |
| `python-multipart` | `0.0.37` | **Apache-2.0** | Multipart file upload |
| `numpy` | `2.5.5` | **BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0** | Numerical arrays |
| `scipy` | `1.18.1` | **BSD-3-Clause** | Bundles **HiGHS** (`MIT`), OpenBLAS/LAPACK (`BSD-3-Clause`); Linux wheel also bundles `libgfortran` (`GPL-3.0-or-later WITH GCC-exception-3.1`) and `libquadmath` (`LGPL-2.1-or-later`) |
| `shapely` | `2.2.0` | **BSD-3-Clause** | Wheel dynamically links **GEOS** (`LGPL-2.1`, https://libgeos.org) |
| `anyio`, `h11`, `pytest` | lock | **MIT** | Async, HTTP/1.1 & testing |
| `click`, `idna` | lock | **BSD-3-Clause** | CLI & IDNA utilities |
| `certifi` | `2026.11.20` | **MPL-2.0** | CA root certificates (via `httpx`) |

---

## 4. Frontend Dependencies (`frontend/package.json`, `frontend/package-lock.json`)

| Package | Version | Scope | License |
|---|---:|---|---|
| `react`, `react-dom` | `19.3.1` | Runtime | **MIT** |
| `lucide-react` | `0.475.0` | Runtime | **ISC** |
| `vite`, `@vitejs/plugin-react` | `6.4.6` / `4.7.0` | Build / Dev | **MIT** |
| `tailwindcss`, `@tailwindcss/vite` | `4.3.5` | Build / Dev | **MIT** |
| `typescript` | `5.9.3` | Build / Dev | **Apache-2.0** |
| `@types/react`, `@types/react-dom` | `19.3.4` / `19.3.0` | Dev | **MIT** |
| `lightningcss` (platform packages) | `1.33.0` | Build / Dev (via Tailwind v4) | **MPL-2.0** |
| `caniuse-lite` | `1.0.30001835` | Build / Dev | **CC-BY-4.0** |

---

## 5. Bundled Font Assets (`frontend/public/fonts/`)

| Asset | Files | Copyright | License |
|---|---|---|---|
| **IBM Plex Sans** (Variable 400–700, Latin & Vietnamese) | `ibm-plex-sans-{latin,vietnamese}.woff2` | Copyright © 2017 IBM Corp. | **SIL OFL 1.1** ([OFL.txt](./frontend/public/fonts/OFL.txt)) |
| **IBM Plex Mono** (400/500/600/700, Latin & Vietnamese) | `ibm-plex-mono-{400,500,600,700}-{latin,vietnamese}.woff2` | Copyright © 2017 IBM Corp. | **SIL OFL 1.1** ([OFL.txt](./frontend/public/fonts/OFL.txt)) |

---

## 6. Datasets

- **Included Synthetic Fixture (`data/sample_demo.json`):** 100% original geometric fixture authored by `UIT.BTTN.SPaDe` for smoke-testing and out-of-the-box local demo; covered under this repository's `Apache-2.0` license.
- **Official IT Hackathon 2026 Final Round Datasets:** Owned by the competition organizers and hosted externally at https://github.com/miqua2308/dataset-FinalHackathon (no open-source license file declared). They are intentionally excluded from this public repository; see [README.md](./README.md) for the single-command download instructions.

---

## 7. Algorithmic & Responsible AI Transparency (Criterion 6)

- **Deterministic / Mathematical Optimization Core:** All cutting plans and marker layouts are produced strictly by deterministic/seeded geometric nesting (Rust `finals-nest`: Fast LBF, 256-type NFP180, Guided Local Search separation, exact-polygon 2-DOF banded Cholesky LP compaction) and exact Mixed-Integer Linear Programming (SciPy HiGHS MILP). No generative AI model produces or alters garment coordinates.
- **Independent Geometric Verification:** Every returned layout and exported JSON is verified independently against `backend/validator.py` (`eps = 0.01 mm` overlap/boundary/rigid-transform tolerance, exact set completeness, and exact order matching with 0 surplus / 0 deficit).
- **Local-First Data Privacy:** All uploaded pattern JSON files are processed strictly in local RAM / local cluster memory; zero external API calls, zero cloud uploads, and zero CDN requests (UI fonts are self-hosted).
