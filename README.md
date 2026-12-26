# SpaDe — IT Hackathon 2026 Finals (Cutting Plan & 0°/180° Marker Nesting)

Automated **Cut Order Planning (COP)** and **2D Irregular Strip-Packing Marker Nesting** system for garment cutting, built for the IT Hackathon 2026 Finals.

## Architecture (MVP)

```
finals/
├── validator.py        # Independent spec validator (Sections 1-7) + 8 official KPIs + independent spreads
├── test_validator.py   # Full verification suite (official examples + 11/11 datasets + negative tests)
├── solver/             # Rust 0°/180° strip-packing marker solver (`finals-nest`, gap = 0 mm)
│   ├── src/main.rs     # Multi-start AVX2 SIMD Sparrow GLS + Swap/LNS + NFP180 + LP2 pipeline
│   ├── src/model.rs    # Official JSON I/O, 3 orientation modes, piece-angle locks, manual locked pieces
│   ├── src/lp2.rs      # Pure-translation 2-DOF banded Cholesky exact-polygon compactor
│   └── vendor/sparrow/ # Vendored Sparrow + jagua-rs (MIT License) with 256-type NFP & frozen resize fix
├── executor.py         # Pluggable MarkerExecutor (LocalExecutor + HttpClusterExecutor with fallback)
├── worker.py           # Zero-dependency remote HTTP worker daemon for Tailscale worker nodes
├── planner.py          # 3-layer Cut Order Planner (>=3 feasible plans, table-len feedback, weighted polish)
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

## MVP Benchmark Summary (11 Official Datasets, 4 Local Threads)
- **Single-marker (`finals-nest`, 5s/dataset, `free_180`):** **11/11 VALID** (`0.0000 mm` violation), **86.50%** combined utilization (`282626` 89.62%, `IN51` 89.29%, `Z80252` 89.27%).
- **Full Cut Order Planning (`planner.py`, ~30s/dataset, `free_180`):** **11/11 VALID** (55/55 candidate plans valid, 5 plans per dataset), **85.72%** combined Section 7 utilization (`dev3-105-pcs` **93.15%**), **36** total independent spreads.

## Third-Party Licenses & Attribution
- **Sparrow** (`vendor/sparrow`, MIT License, Jeroen Gardeyn) and **jagua-rs** (MIT/Apache-2.0): used as the collision-detection and GLS separation foundation, extended with AVX2 SIMD evaluation, 256-type 0°/180° NFP lookup, frozen-piece strip resizing, and exact-polygon 2-DOF LP compaction.
