# SpaDe — IT Hackathon 2026 Finals (Cutting Plan & 0°/180° Marker Nesting)

Automated **Cut Order Planning (COP)** and **2D Irregular Strip-Packing Marker Nesting** system for garment cutting, built for the IT Hackathon 2026 Finals.

## Architecture (MVP)

```
finals/
├── validator.py        # Independent spec validator (Sections 1-7) + 8 official KPIs + independent spreads
├── test_validator.py   # Full verification suite (official examples + 11/11 datasets + negative tests)
├── solver/             # Rust 0°/180° strip-packing marker solver (`finals-nest`, gap = 0 mm)
│   ├── src/main.rs     # Fast LBF + `--stitch` Seam-Zipping + AVX2 SIMD Sparrow GLS + `--stale-sec`
│   ├── src/model.rs    # Official JSON I/O, 3 orientation modes, piece locks, stitched warm-starts
│   ├── src/lp2.rs      # Pure-translation 2-DOF banded Cholesky exact-polygon compactor
│   └── vendor/sparrow/ # Vendored Sparrow + jagua-rs (MIT License) with 256-type NFP & frozen resize fix
├── executor.py         # Pluggable MarkerExecutor (LocalExecutor + HttpClusterExecutor with fallback)
├── worker.py           # Zero-dependency remote HTTP worker daemon for Tailscale worker nodes
├── planner.py          # Two-Level Ray-Corridor Beam DP + Seam-Zipping Cut Order Planner (>=3 plans)
├── test_planner.py     # Unit & integration tests (constrained COP + live HTTP cluster worker)
├── bench_marker.py     # Single-marker 11-dataset benchmark
└── bench_cop_11.py     # Full end-to-end 11-dataset Cut Order Planning benchmark
```

## Quick Start

### 1. Build the Rust Marker Solver (`finals-nest`)
```bash
cd solver
./build.sh
```

### 2. Install Python Dependencies
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 3. Run Tests & Planner
```bash
# Verify independent validator (official examples + 11 datasets + negative tests)
.venv/bin/python test_validator.py

# Verify planner (constrained limits + HTTP worker cluster)
.venv/bin/python test_planner.py

# Run Cut Order Planner on an official dataset JSON
.venv/bin/python planner.py /path/to/228.json --mode free_180 --out plan_out.json

# Validate output JSON independently
.venv/bin/python validator.py /path/to/228.json plan_out.json --mode free_180
```

### 4. Distributed Worker Mode (Optional)
On remote worker nodes (e.g., over Tailscale):
```bash
python3 worker.py --host 0.0.0.0 --port 8765 --slots 2 --threads-per-slot 4
```
On the coordinator node:
```bash
.venv/bin/python planner.py /path/to/228.json --workers http://100.x.x.x:8765 --out plan_out.json
```

## Benchmark Summary (Official Finals Datasets, 4 Local Threads, `free_180`)
- **Single-marker (`finals-nest`, 5s/dataset):** **11/11 VALID** (`0.0000 mm` violation), **86.50%** combined utilization (`282626` 89.62%, `IN51` 89.29%, `Z80252` 89.27%).
- **MVP Full COP (`0d4ea3e`, ~30s/dataset):** **11/11 VALID** (55/55 candidate plans valid), **85.72%** combined Section 7 utilization, 36 total independent spreads.
- **Two-Level Beam DP + `--stitch` Seam-Zipping (~45s/dataset vs MVP 30s & 3-min):**
  - `228.json`: **84.29%** in 50s (3 spreads; beats MVP 30s `82.89%` by `+1.40%` and MVP 191s `84.16%`)
  - `IN51.json`: **88.38%** in 43s (2 spreads; beats MVP 30s `87.60%` and MVP 156s `87.71%` by `+0.67%`)
  - `44720.json`: **88.85%** in 49s (2 spreads; beats MVP 30s `85.99%` by **`+2.86%`**)
  - `9968.json` (`W=1390`): **82.25%** in 42s (2 spreads; beats MVP 30s `81.74%` by `+0.51%`)
  - `dev3-105-pcs.json`: **95.15%** in 15.6s (1 marker / 1 spread; beats MVP `93.15%` by **`+2.00%`**)

## Third-Party Licenses & Attribution
- **Sparrow** (`vendor/sparrow`, MIT License, Jeroen Gardeyn) and **jagua-rs** (MIT/Apache-2.0): used as the collision-detection and GLS separation foundation, extended with AVX2 SIMD evaluation, 256-type 0°/180° NFP lookup, frozen-piece strip resizing, and exact-polygon 2-DOF LP compaction.
