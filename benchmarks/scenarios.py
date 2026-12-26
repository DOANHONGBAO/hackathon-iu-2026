"""Dynamic Benchmark Scenario Generator (Suites A, B, and C).

Computes realistic per-dataset geometry thresholds (such as `L_1set`, conservative
single-set packed length for the largest active size) directly from each JSON's
piece polygons, fabric width `W`, and `order` quantities — zero hardcoded table
lengths that break across small/large garment types.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from shapely.geometry import Polygon

from benchmarks.validator import VALID_ORIENTATION_MODES, sort_sizes

DEFAULT_DATASET_DIR = Path(__file__).resolve().parents[1] / "data" / "dataset-FinalHackathon-main"

# 3 diverse real production datasets for `--mode quick`:
# - 228.json    : balanced 4-size medium garment, W=1500, 810 pcs, L_1set ~ 1210 mm
# - 9968.json   : narrow fabric W=1390, 19 pcs/set, 860 pcs, L_1set ~ 1185 mm
# - 232161.json : large order 1,330 pcs, compact L_1set ~ 884 mm
QUICK_REPRESENTATIVE_DATASETS: tuple[str, ...] = (
    "228.json",
    "9968.json",
    "232161.json",
)


def _round_to(value: float, step: int) -> float:
    return float(max(step, int(math.ceil(value / step) * step)))


@dataclass(frozen=True)
class DatasetProfile:
    name: str
    path: str
    W: float
    order: dict[str, int]
    active_sizes: list[str]
    total_order: int
    pieces_per_size: dict[str, int]
    area_by_size_mm2: dict[str, float]
    max_piece_span_x_mm: float
    l_1set_mm: float
    # Dynamic user-override calibration values for Suite B
    override_max_plies: int
    override_max_sets: int
    override_table_length_mm: float


@dataclass(frozen=True)
class BenchmarkScenario:
    case_id: str
    suite: str  # "A_baseline" | "B_override" | "C_stress"
    sub_suite: str  # e.g. "auto_orient", "override_bitmask", "sweep_table_len", "sweep_plies", "sweep_sets", "combined_tight"
    config_tag: str  # stable aggregation key across datasets (e.g. "A_free_180", "B4_110_plies_sets", "C1_1.3x_L1")
    dataset_name: str
    dataset_path: str
    max_plies: int | None
    max_sets_per_marker: int | None
    max_table_length: float | None
    orientation_mode: str
    l_1set_mm: float
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def profile_dataset(path: Path) -> DatasetProfile:
    raw = json.loads(path.read_text(encoding="utf-8"))
    W = float(raw["W"])
    order = {str(s): int(q) for s, q in raw["order"].items() if int(q) > 0}
    active_sizes = sort_sizes(list(order.keys()))
    total_order = sum(order.values())

    area_by_sz: dict[str, float] = {s: 0.0 for s in active_sizes}
    pcs_by_sz: dict[str, int] = {s: 0 for s in active_sizes}
    max_dx_by_sz: dict[str, float] = {s: 0.0 for s in active_sizes}

    for pc in raw["pieces"]:
        sz = str(pc["size"])
        if sz not in area_by_sz:
            continue
        pts = pc["vertices"]
        xs = [float(pt[0]) for pt in pts]
        qty = int(pc["quantity"])
        area_by_sz[sz] += float(Polygon(pts).area) * qty
        pcs_by_sz[sz] += qty
        max_dx_by_sz[sz] = max(max_dx_by_sz[sz], max(xs) - min(xs))

    # Conservative single-set length estimate for each active size:
    # must comfortably exceed both area/(0.72*W) and the longest single piece's x-span.
    l_1set_per_size = {
        sz: max(area_by_sz[sz] / (0.72 * W), max_dx_by_sz[sz] * 1.05)
        for sz in active_sizes
    }
    l_1set_mm = round(max(l_1set_per_size.values()), 1) if l_1set_per_size else 1000.0
    max_piece_span_x = round(max(max_dx_by_sz.values(), default=0.0), 1)

    # Tight user-override calibration values for Suite B (strict stress: 10 plies, 2 sets, 3000 mm table)
    max_ord_single = max(order.values()) if order else 10
    override_max_plies = min(10, max(1, max_ord_single))
    override_max_sets = min(2, max(1, total_order))
    override_table_length_mm = max(3000.0, _round_to(1.35 * l_1set_mm, 50))

    return DatasetProfile(
        name=path.name,
        path=str(path.resolve()),
        W=W,
        order=order,
        active_sizes=active_sizes,
        total_order=total_order,
        pieces_per_size=pcs_by_sz,
        area_by_size_mm2={s: round(v, 2) for s, v in area_by_sz.items()},
        max_piece_span_x_mm=max_piece_span_x,
        l_1set_mm=l_1set_mm,
        override_max_plies=override_max_plies,
        override_max_sets=override_max_sets,
        override_table_length_mm=override_table_length_mm,
    )


def discover_datasets(
    dataset_dir: Path = DEFAULT_DATASET_DIR,
    *,
    mode: str = "full",
    selected_names: list[str] | None = None,
    exclude_dev: bool = False,
) -> list[DatasetProfile]:
    all_files = sorted(dataset_dir.glob("*.json"), key=lambda p: p.name.lower())
    if exclude_dev:
        all_files = [p for p in all_files if not p.name.lower().startswith("dev")]

    if selected_names:
        wanted = {n.strip().lower() for n in selected_names if n.strip()}
        matched = [
            p
            for p in all_files
            if p.name.lower() in wanted or p.stem.lower() in wanted
        ]
        if not matched:
            raise ValueError(
                f"Không tìm thấy dataset khớp với {sorted(wanted)} trong {dataset_dir}."
            )
        all_files = matched
    elif mode == "quick":
        wanted_quick = {n.lower() for n in QUICK_REPRESENTATIVE_DATASETS}
        quick_files = [p for p in all_files if p.name.lower() in wanted_quick]
        all_files = quick_files if quick_files else all_files[:3]

    return [profile_dataset(p) for p in all_files]


def generate_scenarios(
    profiles: list[DatasetProfile],
    *,
    mode: str = "full",
    suites: tuple[str, ...] = ("A", "B", "C"),
) -> list[BenchmarkScenario]:
    """Generate the complete Suite A + Suite B + Suite C benchmark matrix."""
    suites_up = {s.upper() for s in suites}
    scenarios: list[BenchmarkScenario] = []

    # ------------------------------------------------------------------
    # SUITE A — Baseline Auto-Optimize (all datasets x 3 orientation modes)
    # ------------------------------------------------------------------
    if "A" in suites_up:
        for prof in profiles:
            for omode in VALID_ORIENTATION_MODES:
                scenarios.append(
                    BenchmarkScenario(
                        case_id=f"A__{Path(prof.name).stem}__{omode}",
                        suite="A_baseline",
                        sub_suite="auto_orient",
                        config_tag=f"A_auto_{omode}",
                        dataset_name=prof.name,
                        dataset_path=prof.path,
                        max_plies=None,
                        max_sets_per_marker=None,
                        max_table_length=None,
                        orientation_mode=omode,
                        l_1set_mm=prof.l_1set_mm,
                        notes="All 3 limits None -> solver auto-optimizes & proposes optimal limits",
                    )
                )

    # ------------------------------------------------------------------
    # SUITE B — Partial Override Matrix (full 2^3 = 8 combinations)
    # ------------------------------------------------------------------
    if "B" in suites_up and profiles:
        # In quick mode, exercise all 8 bitmask states on the primary dataset (profiles[0])
        # In full mode, exercise all 8 bitmask states across every dataset
        b_profiles = profiles[:1] if mode == "quick" else profiles
        bitmask_defs = [
            ("B0_000_all_none", False, False, False, "000: all None (auto)"),
            ("B1_100_plies_only", True, False, False, "100: user max_plies only"),
            ("B2_010_sets_only", False, True, False, "010: user max_sets only"),
            ("B3_001_table_only", False, False, True, "001: user max_table_length only"),
            ("B4_110_plies_sets", True, True, False, "110: user max_plies + max_sets"),
            ("B5_101_plies_table", True, False, True, "101: user max_plies + max_table_length"),
            ("B6_011_sets_table", False, True, True, "011: user max_sets + max_table_length"),
            ("B7_111_all_set", True, True, True, "111: all 3 hard constraints set"),
        ]
        for prof in b_profiles:
            for tag, use_plies, use_sets, use_table, desc in bitmask_defs:
                scenarios.append(
                    BenchmarkScenario(
                        case_id=f"{tag}__{Path(prof.name).stem}",
                        suite="B_override",
                        sub_suite="override_bitmask",
                        config_tag=tag,
                        dataset_name=prof.name,
                        dataset_path=prof.path,
                        max_plies=prof.override_max_plies if use_plies else None,
                        max_sets_per_marker=prof.override_max_sets if use_sets else None,
                        max_table_length=prof.override_table_length_mm if use_table else None,
                        orientation_mode="free_180",
                        l_1set_mm=prof.l_1set_mm,
                        notes=desc,
                    )
                )

    # ------------------------------------------------------------------
    # SUITE C — Stress & Sensitivity Sweep (tight -> loose + combined tight)
    # ------------------------------------------------------------------
    if "C" in suites_up and profiles:
        c_sweep_profiles = profiles[:1] if mode == "quick" else profiles
        c_tight_profiles = profiles[:2] if mode == "quick" else profiles

        # C1: max_table_length sweep (tight dynamic 1.3x L_1set + strict 3000mm / 6000mm judge tables)
        for prof in c_sweep_profiles:
            tight_13 = _round_to(1.3 * prof.l_1set_mm, 50)
            table_specs = (
                [
                    ("C1_table_1.3xL1", tight_13, f"Tight 1.3*L_1set = {tight_13:.0f}mm"),
                    ("C1_table_3000mm", max(3000.0, tight_13), "Strict short table <= 3000mm"),
                    ("C1_table_6000mm", max(6000.0, tight_13), "Standard factory table <= 6000mm"),
                ]
                if mode == "quick"
                else [
                    ("C1_table_1.3xL1", tight_13, f"Tight 1.3*L_1set = {tight_13:.0f}mm"),
                    ("C1_table_3000mm", max(3000.0, tight_13), "Strict short table <= 3000mm"),
                    ("C1_table_4500mm", max(4500.0, tight_13), "Medium table <= 4500mm"),
                    ("C1_table_6000mm", max(6000.0, tight_13), "Standard factory table <= 6000mm"),
                ]
            )
            for tag, tlen, desc in table_specs:
                scenarios.append(
                    BenchmarkScenario(
                        case_id=f"{tag}__{Path(prof.name).stem}",
                        suite="C_stress",
                        sub_suite="sweep_table_len",
                        config_tag=tag,
                        dataset_name=prof.name,
                        dataset_path=prof.path,
                        max_plies=None,
                        max_sets_per_marker=None,
                        max_table_length=tlen,
                        orientation_mode="free_180",
                        l_1set_mm=prof.l_1set_mm,
                        notes=desc,
                    )
                )

        # C2: max_plies sweep (tight 5/10 -> 100)
        plies_levels = (10, 20, 50) if mode == "quick" else (5, 10, 20, 50, 100)
        for prof in c_sweep_profiles:
            for p_cap in plies_levels:
                tag = f"C2_plies_{p_cap}"
                scenarios.append(
                    BenchmarkScenario(
                        case_id=f"{tag}__{Path(prof.name).stem}",
                        suite="C_stress",
                        sub_suite="sweep_plies",
                        config_tag=tag,
                        dataset_name=prof.name,
                        dataset_path=prof.path,
                        max_plies=p_cap,
                        max_sets_per_marker=None,
                        max_table_length=None,
                        orientation_mode="free_180",
                        l_1set_mm=prof.l_1set_mm,
                        notes=f"Spread-splitting sensitivity sweep: max_plies={p_cap}",
                    )
                )

        # C3: max_sets_per_marker sweep (tight 1-2 sets up to 10)
        sets_levels = (1, 2, 4) if mode == "quick" else (1, 2, 3, 4, 6, 10)
        for prof in c_sweep_profiles:
            for s_cap in sets_levels:
                eff_s = min(s_cap, prof.total_order)
                tag = f"C3_sets_{s_cap}"
                scenarios.append(
                    BenchmarkScenario(
                        case_id=f"{tag}__{Path(prof.name).stem}",
                        suite="C_stress",
                        sub_suite="sweep_sets",
                        config_tag=tag,
                        dataset_name=prof.name,
                        dataset_path=prof.path,
                        max_plies=None,
                        max_sets_per_marker=eff_s,
                        max_table_length=None,
                        orientation_mode="free_180",
                        l_1set_mm=prof.l_1set_mm,
                        notes=f"Sets-per-marker convergence sweep: max_sets={eff_s}",
                    )
                )

        # C4: Combined Tight Stress (10 plies + 1-2 sets + 3000/6000mm table across all 3 orientation modes)
        for prof in c_tight_profiles:
            tight_3000 = max(3000.0, _round_to(1.35 * prof.l_1set_mm, 50))
            scenarios.append(
                BenchmarkScenario(
                    case_id=f"C4_tight_10_2_3000_free180__{Path(prof.name).stem}",
                    suite="C_stress",
                    sub_suite="combined_tight",
                    config_tag="C4_tight_10_2_3000_free180",
                    dataset_name=prof.name,
                    dataset_path=prof.path,
                    max_plies=10,
                    max_sets_per_marker=2,
                    max_table_length=tight_3000,
                    orientation_mode="free_180",
                    l_1set_mm=prof.l_1set_mm,
                    notes=f"Combined tight stress: plies<=10, sets<=2, table<={tight_3000:.0f}mm (free_180)",
                )
            )
            scenarios.append(
                BenchmarkScenario(
                    case_id=f"C4_tight_10_2_6000_perset__{Path(prof.name).stem}",
                    suite="C_stress",
                    sub_suite="combined_tight",
                    config_tag="C4_tight_10_2_6000_perset",
                    dataset_name=prof.name,
                    dataset_path=prof.path,
                    max_plies=10,
                    max_sets_per_marker=2,
                    max_table_length=6000.0,
                    orientation_mode="per_set_one_way",
                    l_1set_mm=prof.l_1set_mm,
                    notes="Combined tight stress: plies<=10, sets<=2, table<=6000mm (per_set_one_way)",
                )
            )
            scenarios.append(
                BenchmarkScenario(
                    case_id=f"C4_ultra_10_1_3000_oneway__{Path(prof.name).stem}",
                    suite="C_stress",
                    sub_suite="combined_tight",
                    config_tag="C4_ultra_10_1_3000_oneway",
                    dataset_name=prof.name,
                    dataset_path=prof.path,
                    max_plies=10,
                    max_sets_per_marker=1,
                    max_table_length=tight_3000,
                    orientation_mode="all_one_way",
                    l_1set_mm=prof.l_1set_mm,
                    notes=f"Combined ultra-tight stress: plies<=10, sets<=1, table<={tight_3000:.0f}mm (all_one_way)",
                )
            )

    return scenarios


def generate_official_3mode_matrix(profiles: list[DatasetProfile]) -> list[BenchmarkScenario]:
    """Generate the Tight Official 10-Dataset x 3-Orientation-Mode Matrix:
    - P0_auto_none        : No user hyperparameters (None, None, None) x 3 orientation modes
    - P1_table_6000       : Judge table <= 6000 mm only (plies & sets auto-proposed) x 3 modes
    - P2_table_3000       : Tight short table <= 3000 mm only (plies & sets auto-proposed) x 3 modes
    - P3_tight_10_2_3000  : Tight combined (plies<=10, sets<=2, table<=3000 mm) x 3 modes
    - P4_ultra_10_1_3000  : Ultra-tight combined (plies<=10, sets<=1, table<=3000 mm) x 3 modes
    - P5_tight_10_2_6000  : Tight plies & sets on 6000 mm table (plies<=10, sets<=2, table<=6000 mm) x 3 modes
    """
    scenarios: list[BenchmarkScenario] = []
    for prof in profiles:
        stem = Path(prof.name).stem
        t3000 = max(3000.0, _round_to(1.35 * prof.l_1set_mm, 50))
        t6000 = max(6000.0, t3000)
        profile_specs = [
            (
                "A_baseline",
                "auto_orient",
                "P0_auto_none",
                None,
                None,
                None,
                "Không nhập hyperparameters (tự đề xuất toàn bộ)",
            ),
            (
                "U_user_hparams",
                "user_table_6000",
                "P1_table_6000",
                None,
                None,
                t6000,
                f"BGK chỉ nhập chiều dài bàn {t6000:.0f}mm (lớp & bộ tự đề xuất)",
            ),
            (
                "U_user_hparams",
                "user_table_3000",
                "P2_table_3000",
                None,
                None,
                t3000,
                f"BGK nhập bàn cắt ngắn {t3000:.0f}mm (lớp & bộ tự đề xuất)",
            ),
            (
                "U_user_hparams",
                "user_tight_10_2_3000",
                "P3_tight_10_2_3000",
                10,
                2,
                t3000,
                f"Ép chặt cả 3 (lớp<=10, bộ<=2, bàn<={t3000:.0f}mm)",
            ),
            (
                "U_user_hparams",
                "user_ultra_10_1_3000",
                "P4_ultra_10_1_3000",
                10,
                1,
                t3000,
                f"Ép cực chặt (lớp<=10, bộ<=1, bàn<={t3000:.0f}mm)",
            ),
            (
                "U_user_hparams",
                "user_tight_10_2_6000",
                "P5_tight_10_2_6000",
                10,
                2,
                t6000,
                f"Ép lớp<=10 & bộ<=2 trên bàn {t6000:.0f}mm",
            ),
        ]
        for suite, sub, tag, mp, ms, mt, desc in profile_specs:
            for omode in VALID_ORIENTATION_MODES:
                scenarios.append(
                    BenchmarkScenario(
                        case_id=f"{tag}__{stem}__{omode}",
                        suite=suite,
                        sub_suite=sub,
                        config_tag=tag,
                        dataset_name=prof.name,
                        dataset_path=prof.path,
                        max_plies=mp,
                        max_sets_per_marker=ms,
                        max_table_length=mt,
                        orientation_mode=omode,
                        l_1set_mm=prof.l_1set_mm,
                        notes=desc,
                    )
                )
    return scenarios
