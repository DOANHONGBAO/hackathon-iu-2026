"""Cutting Plan Report Generator (Printable HTML-to-PDF with Vector SVGs & Excel-ready CSV)."""

from __future__ import annotations

import csv
import html
import io
import math
from datetime import datetime
from typing import Any

from backend.validator import DIRECTION_LABELS_VI, sort_sizes

SIZE_COLORS = {
    "XXS": ("#F3E8FF", "#7E22CE"),
    "XS": ("#E0F2FE", "#0369A1"),
    "S": ("#DBEAFE", "#1D4ED8"),
    "M": ("#CCFBF1", "#0F766E"),
    "L": ("#FEF3C7", "#B45309"),
    "XL": ("#FFE4E6", "#BE123C"),
    "XXL": ("#E2E8F0", "#334155"),
    "2XL": ("#E2E8F0", "#334155"),
    "3XL": ("#FCE7F3", "#9D174D"),
}

FALLBACK_PALETTE = [
    ("#DBEAFE", "#1D4ED8"),
    ("#CCFBF1", "#0F766E"),
    ("#FEF3C7", "#B45309"),
    ("#FFE4E6", "#BE123C"),
    ("#EDE9FE", "#6D28D9"),
    ("#DCFCE7", "#15803D"),
    ("#FFEDD5", "#C2410C"),
    ("#E0F2FE", "#0369A1"),
    ("#FCE7F3", "#9D174D"),
    ("#ECFCCB", "#4D7C0F"),
    ("#E0E7FF", "#4338CA"),
    ("#FEF9C3", "#A16207"),
    ("#CFFAFE", "#0E7490"),
    ("#FAE8FF", "#A21CAF"),
    ("#FEE2E2", "#B91C1C"),
    ("#F1F5F9", "#334155"),
]


def _color_for_size(sz: str, size_index: dict[str, int] | None = None) -> tuple[str, str]:
    up = str(sz).strip().upper()
    if up in SIZE_COLORS:
        return SIZE_COLORS[up]
    if size_index is not None and sz in size_index:
        return FALLBACK_PALETTE[size_index[sz] % len(FALLBACK_PALETTE)]
    h = sum((i + 1) * ord(ch) for i, ch in enumerate(str(sz)))
    return FALLBACK_PALETTE[h % len(FALLBACK_PALETTE)]


def render_marker_svg_html(
    W: float,
    marker_id: int,
    length_mm: float,
    efficiency_pct: float,
    placements: list[dict[str, Any]],
) -> str:
    """Render a crisp Y-axis-UP vector SVG for one marker."""
    L = max(length_mm, 100.0)
    pad_l, pad_r, pad_t, pad_b = 180.0, 90.0, 90.0, 140.0
    vb_w = L + pad_l + pad_r
    vb_h = W + pad_t + pad_b

    def fx(x: float) -> str:
        return f"{pad_l + x:.2f}"

    def fy(y: float) -> str:
        return f"{pad_t + (W - y):.2f}"

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb_w:.1f} {vb_h:.1f}" '
        f'style="width:100%;height:auto;max-height:260px;background:#FAFAFA;border:1px solid #E4E4E7;border-radius:6px;">',
        f'<rect x="{pad_l:.1f}" y="{pad_t:.1f}" width="{L:.2f}" height="{W:.2f}" fill="#FFFFFF" stroke="#18181B" stroke-width="4"/>',
    ]

    # Rulers
    step_x = 1000.0 if L >= 4000 else (500.0 if L >= 1500 else 250.0)
    x_tick = 0.0
    while x_tick <= L + 1e-6:
        sx = fx(x_tick)
        parts.append(
            f'<line x1="{sx}" y1="{pad_t:.1f}" x2="{sx}" y2="{pad_t + W:.1f}" stroke="#F4F4F5" stroke-width="2"/>'
            f'<text x="{sx}" y="{pad_t + W + 52:.1f}" text-anchor="middle" font-family="monospace" font-size="38" fill="#71717A">{x_tick / 1000.0:.2g}m</text>'
        )
        x_tick += step_x

    step_y = 500.0 if W >= 1000 else 250.0
    y_tick = 0.0
    while y_tick <= W + 1e-6:
        sy = fy(y_tick)
        parts.append(
            f'<text x="{pad_l - 18:.1f}" y="{pad_t + (W - y_tick) + 12:.1f}" text-anchor="end" font-family="monospace" font-size="36" fill="#71717A">{int(y_tick)}</text>'
        )
        y_tick += step_y

    # Pieces
    ordered_sz = sort_sizes(list({str(pl.get("size", "")) for pl in placements}))
    sz_idx = {s: i for i, s in enumerate(ordered_sz)}
    for pl in placements:
        verts = pl.get("vertices") or []
        if len(verts) < 3:
            continue
        sz = str(pl.get("size", ""))
        sid = pl.get("set_id", 1)
        pid = str(pl.get("piece_id", ""))
        ang = int(pl.get("angle_deg", 0))
        fill, stroke = _color_for_size(sz, sz_idx)
        pts = " ".join(f"{fx(v[0])},{fy(v[1])}" for v in verts)
        parts.append(
            f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="3" stroke-linejoin="round"/>'
        )
        xs = [v[0] for v in verts]
        ys = [v[1] for v in verts]
        cx = sum(xs) / len(xs)
        cy = sum(ys) / len(ys)
        bw = max(xs) - min(xs)
        bh = max(ys) - min(ys)
        arrow = "←" if ang == 180 else "→"
        if min(bw, bh) >= 75:
            fs = max(18, min(32, min(bw, bh) * 0.22))
            parts.append(
                f'<text x="{fx(cx)}" y="{fy(cy)}" text-anchor="middle" dominant-baseline="middle" '
                f'font-family="monospace" font-size="{fs:.1f}" font-weight="600" fill="#09090B">'
                f'{html.escape(f"{sz}-{sid}-{pid} {arrow}")}</text>'
            )
        elif min(bw, bh) >= 22:
            fs = max(14, min(26, min(bw, bh) * 0.55))
            parts.append(
                f'<text x="{fx(cx)}" y="{fy(cy)}" text-anchor="middle" dominant-baseline="middle" '
                f'font-family="monospace" font-size="{fs:.1f}" font-weight="700" fill="{stroke}">'
                f'{arrow}</text>'
            )

    parts.append(
        f'<text x="{pad_l:.1f}" y="{pad_t - 26:.1f}" font-family="sans-serif" font-size="40" font-weight="700" fill="#09090B">'
        f'Sơ đồ #{marker_id} · Dài {length_mm / 1000.0:.3f} m ({length_mm:.1f} mm) · Hiệu suất {efficiency_pct:.2f}%</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def generate_report_html(
    dataset_name: str,
    inp: dict[str, Any],
    plan_result: dict[str, Any],
    selected_plan: dict[str, Any],
    team_config: dict[str, Any],
) -> str:
    """Build a self-contained printable HTML Cutting Plan Report (Save as PDF ready)."""
    W = float(inp["W"])
    order = {str(s): int(q) for s, q in inp.get("order", {}).items() if int(q) > 0}
    active_sizes = sort_sizes(list(order.keys()))
    metrics = selected_plan["metrics"]
    dm = plan_result.get("direction_mode", "free_180")
    dm_vi = DIRECTION_LABELS_VI.get(dm, dm)
    proposed = plan_result.get("proposed_limits", {})
    applied = plan_result.get("applied_constraints", {})
    min_gap_mm = float(applied.get("min_gap_mm") or metrics.get("min_gap_mm") or 0.0)
    min_actual_gap = metrics.get("min_actual_gap_mm")
    piece_angles = applied.get("piece_angles") or {}
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Group UI placements by marker_id
    pls_by_marker: dict[int, list[dict[str, Any]]] = {}
    for pl in selected_plan.get("ui_placements", selected_plan["official_output"]["placements"]):
        pls_by_marker.setdefault(int(pl["marker_id"]), []).append(pl)

    # Cutting Plan table rows
    size_headers = "".join(f"<th>{html.escape(s)}</th>" for s in active_sizes)
    table_rows = []
    for md in selected_plan["marker_details"]:
        sz_cells = "".join(f'<td class="num">{md["ratio"].get(s, 0)}</td>' for s in active_sizes)
        spreads_str = ", ".join(str(x) for x in md["spreads"])
        table_rows.append(
            f"<tr>"
            f'<td class="num"><strong>#{md["marker_id"]}</strong></td>'
            f"{sz_cells}"
            f'<td class="num">{md["num_spreads"]}</td>'
            f'<td class="mono">[{spreads_str}] ({md["total_plies"]} lớp)</td>'
            f'<td class="num">{md["length_m"]:.3f}</td>'
            f'<td class="num"><strong>{md["efficiency_pct"]:.2f}%</strong></td>'
            f"</tr>"
        )

    # Per-size fabric norm & exact order verification rows
    order_check = selected_plan.get("order_check") or {}
    norm_rows = []
    for sz in active_sizes:
        norm_val = metrics["per_size_norm_m_per_unit"].get(sz, 0.0)
        oc = order_check.get(sz) or {"required": order[sz], "cut": order[sz], "diff": 0}
        diff_val = int(oc.get("diff", 0))
        diff_badge = (
            '<span style="color:#059669;font-weight:600;">Khớp 0</span>'
            if diff_val == 0
            else f'<span style="color:#DC2626;font-weight:600;">{diff_val:+d}</span>'
        )
        norm_rows.append(
            f"<tr><td><strong>{html.escape(sz)}</strong></td>"
            f'<td class="num">{oc.get("required", order[sz])}</td>'
            f'<td class="num">{oc.get("cut", order[sz])}</td>'
            f'<td class="num">{diff_badge}</td>'
            f'<td class="num">{norm_val:.4f} m/SP</td></tr>'
        )

    marker_lengths_str = " · ".join(
        f"SĐ#{md['marker_id']}: {md['length_m']:.3f} m" for md in selected_plan["marker_details"]
    )
    gap_summary = (
        f"<strong>≥ {min_gap_mm:g} mm</strong>"
        + (f" <span class='tag'>Thực tế: {min_actual_gap:.3f} mm</span>" if min_actual_gap is not None else "")
        if min_gap_mm > 0
        else "<strong>0 mm</strong> <span class='tag'>Chạm biên (mặc định)</span>"
    )
    pa_summary = (
        ", ".join(f"{html.escape(str(k))}={int(v)}°" for k, v in sorted(piece_angles.items()))
        if piece_angles
        else "Tự do toàn bộ chi tiết"
    )

    # Marker SVGs
    svg_blocks = []
    for md in selected_plan["marker_details"]:
        mid = int(md["marker_id"])
        svg_html = render_marker_svg_html(
            W=W,
            marker_id=mid,
            length_mm=float(md["length_mm"]),
            efficiency_pct=float(md["efficiency_pct"]),
            placements=pls_by_marker.get(mid, []),
        )
        svg_blocks.append(f'<div class="marker-card">{svg_html}</div>')

    members_str = " · ".join(
        f"{html.escape(m.get('full_name', ''))} ({html.escape(m.get('student_id', ''))})"
        for m in team_config.get("members", [])
    )

    def _lim_label(key: str, unit: str) -> str:
        item = proposed.get(key) or {}
        val = item.get("value", "—")
        tag = "Người dùng nhập" if item.get("user_specified") else "Phần mềm đề xuất"
        return f"<strong>{val} {unit}</strong> <span class='tag'>{tag}</span>"

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8"/>
<title>Báo cáo Kế hoạch Cắt — {html.escape(dataset_name)}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: #09090B; margin: 0; padding: 24px; background: #FFFFFF; line-height: 1.45; }}
  .container {{ max-width: 1080px; margin: 0 auto; }}
  .header {{ display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #18181B; padding-bottom: 14px; margin-bottom: 18px; }}
  h1 {{ margin: 0 0 4px 0; font-size: 20px; }}
  h2 {{ font-size: 14px; text-transform: uppercase; letter-spacing: 0.05em; color: #52525B; margin: 22px 0 10px 0; border-bottom: 1px solid #E4E4E7; padding-bottom: 4px; }}
  .meta {{ font-size: 12px; color: #52525B; }}
  .badge {{ display: inline-block; padding: 3px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; background: #ECFDF5; color: #059669; border: 1px solid #A7F3D0; }}
  .badge.bad {{ background: #FEF2F2; color: #DC2626; border-color: #FECACA; }}
  .tag {{ display: inline-block; font-size: 10px; padding: 1px 6px; border-radius: 4px; background: #F4F4F5; color: #52525B; border: 1px solid #E4E4E7; margin-left: 4px; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 16px; }}
  .kpi {{ border: 1px solid #E4E4E7; border-radius: 6px; padding: 10px 12px; }}
  .kpi-label {{ font-size: 11px; color: #71717A; text-transform: uppercase; }}
  .kpi-val {{ font-size: 18px; font-weight: 700; font-family: ui-monospace, monospace; margin-top: 3px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-bottom: 14px; }}
  th, td {{ border: 1px solid #E4E4E7; padding: 7px 9px; text-align: left; }}
  th {{ background: #FAFAFA; font-weight: 600; color: #3F3F46; }}
  td.num, th.num {{ text-align: right; font-family: ui-monospace, monospace; }}
  td.mono {{ font-family: ui-monospace, monospace; }}
  .marker-card {{ margin-bottom: 16px; page-break-inside: avoid; }}
  .print-btn {{ background: #18181B; color: #fff; border: none; padding: 8px 14px; border-radius: 6px; font-size: 12px; font-weight: 600; cursor: pointer; }}
  @media print {{ .no-print {{ display: none; }} body {{ padding: 0; }} }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <div>
      <h1>BÁO CÁO KẾ HOẠCH CẮT &amp; GIÁC SƠ ĐỒ TỰ ĐỘNG</h1>
      <div class="meta">
        Đội thi: <strong>{html.escape(team_config.get("team_name", "SPaDe"))}</strong> · {members_str}<br/>
        Mã hàng: <strong>{html.escape(dataset_name)}</strong> · Khổ vải W = <strong>{W:g} mm</strong> · Chiều hướng: <strong>{html.escape(dm_vi)}</strong> · Xuất lúc {now_str}
      </div>
    </div>
    <div style="text-align:right;">
      <div class="badge {'bad' if not selected_plan['valid'] else ''}">
        {'Hợp lệ 100% (Validator eps=0.01mm)' if selected_plan['valid'] else 'Cần kiểm tra lỗi'}
      </div>
      <div style="margin-top:8px;" class="no-print">
        <button class="print-btn" onclick="window.print()">In / Lưu PDF</button>
      </div>
    </div>
  </div>

  <h2>1. Phương án được chọn &amp; Giới hạn áp dụng</h2>
  <p style="font-size:13px;margin:0 0 8px 0;">
    <strong>{html.escape(selected_plan["title"])}</strong> — {html.escape(selected_plan["subtitle"])}
  </p>
  <table>
    <tr>
      <th>Số lớp tối đa / bàn trải</th>
      <th>Số bộ tối đa / sơ đồ</th>
      <th>Chiều dài bàn cắt (mm)</th>
      <th>Khoảng cách giữa các giác</th>
    </tr>
    <tr>
      <td>{_lim_label("max_plies_per_spread", "lớp")}</td>
      <td>{_lim_label("max_sets_per_marker", "bộ")}</td>
      <td>{_lim_label("max_table_length", "mm")}</td>
      <td>{gap_summary}</td>
    </tr>
  </table>
  {f'<p style="font-size:12px;color:#52525B;margin:-6px 0 12px 0;">Góc xoay chi tiết khóa (chế độ Tự do): <span class="mono">{pa_summary}</span></p>' if dm == 'free_180' and piece_angles else ''}

  <h2>2. Bảng 8 Chỉ số Đánh giá Chính thức</h2>
  <div class="kpi-grid">
    <div class="kpi"><div class="kpi-label">1. Số lượng sơ đồ</div><div class="kpi-val">{metrics["num_markers"]} sơ đồ</div></div>
    <div class="kpi"><div class="kpi-label">2. Số bàn trải</div><div class="kpi-val">{metrics["num_spreads"]} bàn</div></div>
    <div class="kpi"><div class="kpi-label">3. Dài từng sơ đồ (Max {metrics["max_marker_length_m"]:.3f} m)</div><div class="kpi-val" style="font-size:12px;line-height:1.35;">{marker_lengths_str}</div></div>
    <div class="kpi"><div class="kpi-label">4. Hiệu suất tổng đơn</div><div class="kpi-val">{metrics["overall_efficiency_pct"]:.2f}%</div></div>
    <div class="kpi"><div class="kpi-label">5. Tổng lượng vải</div><div class="kpi-val">{metrics["total_fabric_m"]:.2f} m</div></div>
    <div class="kpi"><div class="kpi-label">6. Định mức bình quân</div><div class="kpi-val">{metrics["avg_norm_m_per_unit"]:.4f} m/SP</div></div>
    <div class="kpi"><div class="kpi-label">7. Lượng vải thừa</div><div class="kpi-val">{metrics["waste_fabric_m"]:.2f} m</div></div>
    <div class="kpi"><div class="kpi-label">8. Thời gian xử lý</div><div class="kpi-val">{metrics["runtime_minutes"]:.3f} phút</div></div>
  </div>

  <table>
    <thead><tr><th>Cỡ (Size)</th><th class="num">Yêu cầu đơn hàng</th><th class="num">Số lượng cắt</th><th class="num">Chênh lệch</th><th class="num">Định mức từng cỡ (m/SP)</th></tr></thead>
    <tbody>{''.join(norm_rows)}</tbody>
  </table>

  <h2>3. Bảng Kế hoạch Cắt Chi tiết (Cutting Plan)</h2>
  <table>
    <thead>
      <tr>
        <th class="num">Sơ đồ</th>
        {size_headers}
        <th class="num">Số bàn trải</th>
        <th>Số lớp từng bàn</th>
        <th class="num">Dài sơ đồ (m)</th>
        <th class="num">Hiệu suất (%)</th>
      </tr>
    </thead>
    <tbody>{''.join(table_rows)}</tbody>
  </table>

  <h2>4. Bản vẽ Sơ đồ Giác (Trục Y hướng lên, gốc (0,0) góc dưới-trái)</h2>
  {''.join(svg_blocks)}
</div>
</body>
</html>"""


def generate_report_csv(
    dataset_name: str,
    inp: dict[str, Any],
    selected_plan: dict[str, Any],
) -> str:
    """Generate UTF-8 BOM CSV for Excel export."""
    order = {str(s): int(q) for s, q in inp.get("order", {}).items() if int(q) > 0}
    active_sizes = sort_sizes(list(order.keys()))
    metrics = selected_plan["metrics"]

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["BÁO CÁO KẾ HOẠCH CẮT", dataset_name, selected_plan["title"]])
    writer.writerow(["Khổ vải W (mm)", inp["W"], "Hợp lệ", "PASS" if selected_plan["valid"] else "FAIL"])
    writer.writerow([])

    writer.writerow(["Sơ đồ", *active_sizes, "Tổng bộ", "Số bàn trải", "Số lớp từng bàn", "Tổng lớp", "Dài sơ đồ (m)", "Tổng vải sơ đồ (m)", "Hiệu suất (%)"])
    for md in selected_plan["marker_details"]:
        writer.writerow([
            md["marker_id"],
            *[md["ratio"].get(s, 0) for s in active_sizes],
            md["total_sets"],
            md["num_spreads"],
            " + ".join(str(x) for x in md["spreads"]),
            md["total_plies"],
            f"{md['length_m']:.4f}",
            f"{md['fabric_m']:.4f}",
            f"{md['efficiency_pct']:.2f}",
        ])

    writer.writerow([])
    writer.writerow(["8 CHỈ SỐ TỔNG HỢP", "GIÁ TRỊ", "ĐƠN VỊ"])
    writer.writerow(["1. Số lượng sơ đồ", metrics["num_markers"], "Sơ đồ"])
    writer.writerow(["2. Số bàn trải", metrics["num_spreads"], "Bàn"])
    writer.writerow([
        "3. Chiều dài từng sơ đồ",
        " | ".join(f"SĐ#{md['marker_id']}: {md['length_m']:.4f}m" for md in selected_plan["marker_details"]),
        "m",
    ])
    writer.writerow(["4. Hiệu suất giác tổng đơn", f"{metrics['overall_efficiency_pct']:.2f}", "%"])
    writer.writerow(["5. Tổng lượng vải sử dụng", f"{metrics['total_fabric_m']:.4f}", "m"])
    writer.writerow(["6. Định mức bình quân", f"{metrics['avg_norm_m_per_unit']:.4f}", "m/sản phẩm"])
    for sz in active_sizes:
        writer.writerow([f"   - Định mức cỡ {sz}", f"{metrics['per_size_norm_m_per_unit'].get(sz, 0.0):.4f}", "m/sản phẩm"])
    writer.writerow(["7. Lượng vải thừa", f"{metrics['waste_fabric_m']:.4f}", "m"])
    writer.writerow(["8. Thời gian xử lý", f"{metrics['runtime_minutes']:.4f}", "Phút"])
    if metrics.get("min_gap_mm", 0) > 0:
        writer.writerow(["Khoảng cách tối thiểu giữa các chi tiết (ngưỡng)", f"{metrics['min_gap_mm']:.3f}", "mm"])
        if metrics.get("min_actual_gap_mm") is not None:
            writer.writerow(["Khoảng cách thực tế nhỏ nhất", f"{metrics['min_actual_gap_mm']:.4f}", "mm"])

    order_check = selected_plan.get("order_check") or {}
    if order_check:
        writer.writerow([])
        writer.writerow(["ĐỐI CHIẾU ĐƠN HÀNG", "YÊU CẦU", "ĐÃ CẮT", "CHÊNH LỆCH"])
        for sz in active_sizes:
            oc = order_check.get(sz, {"required": order[sz], "cut": order[sz], "diff": 0})
            writer.writerow([sz, oc["required"], oc["cut"], oc["diff"]])

    return "\ufeff" + buf.getvalue()
