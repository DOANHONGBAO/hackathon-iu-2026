# SPaDe Cutting Plan Studio — IT Hackathon 2026 Finals

Automated **Cut Order Planning (COP)** and **2D Irregular Strip-Packing Marker Nesting** application for industrial garment cutting, built by team **`UIT.BTTN.SPaDe`** for the **IT Hackathon 2026 Final Round**.

## Highlights

- **High-Performance Rust Nesting Core (`solver/`):**
  - 0° / 180° rigid strip-packing solver (`finals-nest`) with AVX2 SIMD overlap evaluation, 256-type shared lock-free NFP180 lookup tables, Fast LBF, 180°-rotational symmetry search (`FLAT_SYM`), bottom-up seam-zipping (`--stitch`), per-piece angle locks (`--piece-angles`), bit-frozen manual locks (`--locked`), configurable clearance (`--min-gap`), and exact-polygon 2-DOF banded Cholesky LP compaction (`lp2.rs`).
  - Cross-platform (Linux + Windows) in-process HTTP worker (`finals-worker`) with shared RAM dataset/NFP cache and cooperative per-`run_id` cancellation (`POST /cancel`).
- **3-Phase Cut Order Planning & Distributed Cluster (`backend/`, `orchestrator.py`):**
  - Adaptive LP shadow-price column generation + size-template borrowing (`dress`) + HiGHS MILP selecting **3 distinct, 100% validated Cutting Plans** (*Pure Efficiency*, *Balanced*, *Minimal Markers*).
  - Strict Hard Wall-Clock Deadline enforcement across multi-node clusters (`orchestrator.py`: EMA RTT/overhead dynamic clamping, Straggler Quarantine, 2-level Circuit Breaker, and cooperative cancellation).
  - Independent geometric validator (`backend/validator.py`, `eps = 0.01 mm`) verifying zero overlap, boundary containment, exact rigid 0°/180° transforms, complete sets, exact order counts, and all 8 official competition KPIs.
- **Desktop-Grade Industrial CAD Web Studio (`frontend/`):**
  - React 19 + TypeScript + Tailwind CSS v4 split-pane CAD interface with self-hosted IBM Plex Sans & IBM Plex Mono fonts (100% offline-ready).
  - Real-scale interactive SVG marker viewport (Y-axis up, zoom/pan/fit, keyboard nudge, piece drag/rotate/lock/delete/restore, live completeness & clearance checks, and live re-nesting of unlocked pieces).
  - Real-time optimization telemetry (progress bar, live KPIs, sparkline) + official JSON, SVG, CSV, and printable HTML/PDF report exports.

---

## Repository Structure

```text
finals/
├── backend/                      # FastAPI single-port server, 3-strategy MILP planner, validator, reports
│   ├── main.py                   # REST APIs (/api/*) + static SPA hosting (port 8000)
│   ├── planner.py                # 3-Phase Cut Order Planning Engine + Single-Marker mode (1.3)
│   ├── spade_engine.py           # Rust finals-nest / Orchestrator bridge + validation & cache
│   ├── validator.py              # Strict competition checker (eps = 0.01 mm) + 8 official metrics
│   ├── report_gen.py             # Printable HTML/PDF & CSV Cutting Plan report generator
│   └── requirements.txt          # Backend Python dependencies
├── frontend/                     # React 19 + TypeScript + Tailwind CSS v4 CAD Web Studio
│   ├── public/fonts/             # Self-hosted IBM Plex Sans & Mono (.woff2 + SIL OFL 1.1)
│   └── src/                      # App, Header, MarkerSvgViewport, BottomPlanPanel, EmptyCadBlueprint
├── solver/                       # Rust 0°/180° Strip-Packing Solver & Cluster Worker
│   ├── src/                      # lib.rs, main.rs (finals-nest), lp2.rs, model.rs, bin/finals-worker.rs
│   ├── vendor/sparrow/           # Vendored Sparrow 0.3.0 (MIT License) with team SIMD/NFP/sym extensions
│   └── build.sh                  # Release build script (--features simd)
├── orchestrator.py               # CPU/RTT-aware cluster control plane (port 8700 + /monitor)
├── executor.py                   # Local, HTTP, and Orchestrator marker executors
├── worker.py                     # Lightweight Python fallback HTTP worker wrapper
├── manh_nhat/                    # CLI multi-seed short-mix & layout pool utilities
├── data/
│   └── sample_demo.json          # Self-authored synthetic demo fixture (4 sizes, ready out-of-the-box)
├── cluster.sh                    # Cluster management script (reads local cluster.env)
├── cluster.env.example           # Example node inventory template for cluster.sh
├── cluster_nodes.example.json    # Example Orchestrator node list template
├── start_server.sh               # One-command build & launch script (Linux/macOS; .ps1/.bat for Windows)
├── LICENSE                       # Apache License 2.0
├── NOTICE                        # Attribution & Sparrow modification summary
└── THIRD_PARTY_LICENSES.md       # Full dependency license audit & compliance transparency
```

---

## Quick Start (Local Single-Machine Demo)

### 1. Build the Rust Solver
Requires Rust nightly (`rustup toolchain install nightly`):
```bash
cd solver
./build.sh
cd ..
```

### 2. Install Python & Frontend Dependencies
```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

cd frontend
npm install
npm run build
cd ..
```

### 3. (Optional) Download Official Competition Datasets
Official IT Hackathon 2026 Final Round datasets are hosted separately by the competition organizers and are not redistributed in this repository. Without them, the studio automatically loads `data/sample_demo.json` so you can test immediately. To load all 11 official datasets:

```bash
git clone https://github.com/miqua2308/dataset-FinalHackathon.git data/dataset-FinalHackathon-main
```

### 4. Launch the Web Application (Single Port `8000`)
```bash
./start_server.sh
```
Open **`http://127.0.0.1:8000`** in your browser. For remote access over Cloudflare Tunnel:
```bash
cloudflared tunnel --url http://localhost:8000
```

### 5. Run Automated Tests
```bash
# Rust solver & cooperative-cancel unit tests
cd solver && cargo +nightly test --features simd && cd ..

# Python validator & API tests
.venv/bin/pytest tests/
```

---

## Distributed Multi-Node Cluster (Optional)

To distribute nesting jobs across multiple Linux/Windows machines over LAN or Tailscale:

1. Copy the example configuration files locally (both target files are gitignored):
   ```bash
   cp cluster.env.example cluster.env
   cp cluster_nodes.example.json cluster_nodes.json
   ```
2. Edit `cluster.env` with your own worker SSH targets, private IPs, and thread caps.
3. Deploy or start the cluster and Orchestrator (port `8700`, live monitor at `http://127.0.0.1:8700/monitor`):
   ```bash
   ./cluster.sh start
   ./cluster.sh status
   ```

---

## License & Third-Party Attribution

- **Project License:** All original code authored by team `UIT.BTTN.SPaDe` in this repository is licensed under the **Apache License, Version 2.0** — see [LICENSE](./LICENSE) and [NOTICE](./NOTICE).
- **Third-Party Components:** See [THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md) for the complete license audit. Key upstream components include:
  - **Sparrow** (`solver/vendor/sparrow/`, **MIT License**, Copyright (c) 2025 Jeroen Gardeyn, KU Leuven): collision-detection and GLS separation foundation, extended by our team with AVX2 SIMD evaluation, 256-type 0°/180° NFP lookup, frozen-piece strip resizing, and 180°-rotational symmetry search.
  - **jagua-rs** (`2.0.0`, **MPL-2.0**, Jeroen Gardeyn): consumed as an unmodified upstream crate dependency from crates.io under MPL-2.0 Section 3.3 (*Larger Work*).
  - **SciPy** (**BSD-3-Clause**) with **HiGHS** MILP solver (**MIT**), and **Shapely** (**BSD-3-Clause**) with dynamically linked **GEOS** (**LGPL-2.1**).
  - **IBM Plex Sans & IBM Plex Mono** (`frontend/public/fonts/`, **SIL Open Font License 1.1**, Copyright © 2017 IBM Corp., see [OFL.txt](./frontend/public/fonts/OFL.txt)).
  - **Competition Datasets:** Official datasets from `https://github.com/miqua2308/dataset-FinalHackathon` belong to the IT Hackathon 2026 organizers and are excluded from this repository's Apache-2.0 license.
