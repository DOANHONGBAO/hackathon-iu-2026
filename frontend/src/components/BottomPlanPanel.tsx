import { useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  FileSpreadsheet,
  FileText,
  XCircle,
} from 'lucide-react';
import type { CuttingPlanOption, PlanRunResult } from '../types';

const SHORT_PLAN_LABELS: Record<string, string> = {
  pure_efficiency: 'Thuần tối ưu',
  balanced: 'Cân bằng',
  min_markers: 'Ít sơ đồ nhất',
};

interface TopKpiRibbonProps {
  selectedPlan: CuttingPlanOption;
  onExportJson: () => void;
  onExportReportHtml: () => void;
  onExportReportCsv: () => void;
}

export function TopKpiRibbon({
  selectedPlan,
  onExportJson,
  onExportReportHtml,
  onExportReportCsv,
}: TopKpiRibbonProps) {
  const m = selectedPlan.metrics;
  return (
    <div className="h-11 shrink-0 border-b border-[#E4E4E7] bg-white px-3 flex items-center justify-between gap-2">
      {/* Hairline-divided KPI metrics — fits cleanly on 1 line at 1280x800 and 1440x900 with zero scrollbar */}
      <div className="flex min-w-0 items-center gap-2.5 min-[1400px]:gap-3.5">
        <div className="flex items-baseline gap-1.5 shrink-0">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
            Hiệu suất
          </span>
          <span className="font-mono text-sm font-bold text-[#059669] tabular-nums">
            {m.overall_efficiency_pct.toFixed(2)}%
          </span>
        </div>

        <div className="h-4 w-px shrink-0 bg-[#E4E4E7]" />

        <div className="flex items-baseline gap-1.5 shrink-0">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
            Tổng vải
          </span>
          <span className="font-mono text-xs font-semibold text-[#0F172A] tabular-nums">
            {m.total_fabric_m.toFixed(2)}m
          </span>
        </div>

        <div className="h-4 w-px shrink-0 bg-[#E4E4E7]" />

        <div className="flex items-baseline gap-1.5 shrink-0">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
            Dài tối đa
          </span>
          <span className="font-mono text-xs font-semibold text-[#0F172A] tabular-nums">
            {m.max_marker_length_m.toFixed(3)}m
          </span>
        </div>

        <div className="h-4 w-px shrink-0 bg-[#E4E4E7]" />

        <div className="flex items-baseline gap-1.5 shrink-0">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
            SĐ / Bàn
          </span>
          <span className="font-mono text-xs font-semibold text-[#0F172A] tabular-nums">
            {m.num_markers}/{m.num_spreads}
          </span>
        </div>

        <div className="h-4 w-px shrink-0 bg-[#E4E4E7] hidden min-[1400px]:block" />

        <div className="hidden min-[1400px]:flex items-baseline gap-1.5 shrink-0">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
            Thời gian
          </span>
          <span className="font-mono text-xs font-semibold text-[#0F172A] tabular-nums">
            {m.runtime_minutes.toFixed(3)}p
          </span>
        </div>

        <div className="h-4 w-px shrink-0 bg-[#E4E4E7]" />

        {/* Muted Emerald / Red Validation Pill */}
        <span
          className={`inline-flex shrink-0 items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-semibold whitespace-nowrap ${
            selectedPlan.valid
              ? 'border-[#059669]/25 bg-[#ECFDF5] text-[#059669]'
              : 'border-[#DC2626]/30 bg-[#FEF2F2] text-[#DC2626]'
          }`}
        >
          {selectedPlan.valid ? (
            <>
              <CheckCircle2 className="h-3 w-3 shrink-0" />
              <span>Hợp lệ 100%</span>
            </>
          ) : (
            <>
              <XCircle className="h-3 w-3 shrink-0" />
              <span>Vi phạm ({selectedPlan.error_count})</span>
            </>
          )}
        </span>
      </div>

      {/* Compact Export Actions */}
      <div className="flex shrink-0 items-center gap-1.5">
        <button
          type="button"
          onClick={onExportJson}
          title="Xuất file JSON kết quả chuẩn Vòng Chung kết"
          className="inline-flex h-7 items-center gap-1 rounded-md bg-[#0F172A] px-2.5 text-[11px] font-semibold text-white hover:bg-[#1E293B] transition-colors cursor-pointer"
        >
          <Download className="h-3 w-3" />
          <span>JSON</span>
        </button>
        <button
          type="button"
          onClick={onExportReportHtml}
          title="Xuất báo cáo Cutting Plan (HTML / In PDF kèm sơ đồ SVG)"
          className="inline-flex h-7 items-center gap-1 rounded-md border border-[#D4D4D8] bg-[#F8FAFC] px-2.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F1F5F9] transition-colors cursor-pointer"
        >
          <FileText className="h-3 w-3" />
          <span>Báo cáo</span>
        </button>
        <button
          type="button"
          onClick={onExportReportCsv}
          title="Tải bảng Cutting Plan dạng CSV"
          className="inline-flex h-7 items-center gap-1 rounded-md border border-[#E4E4E7] bg-white px-2 text-[11px] font-medium text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A] transition-colors cursor-pointer"
        >
          <FileSpreadsheet className="h-3 w-3" />
          <span>CSV</span>
        </button>
      </div>
    </div>
  );
}

interface StrategySwitcherBarProps {
  planResult: PlanRunResult;
  selectedPlan: CuttingPlanOption;
  onSelectPlan: (planId: string) => void;
}

export function StrategySwitcherBar({
  planResult,
  selectedPlan,
  onSelectPlan,
}: StrategySwitcherBarProps) {
  const { proposed_limits } = planResult;
  return (
    <div className="shrink-0 border-b border-[#E4E4E7] bg-[#FAFAFA] px-3 py-1.5 flex items-center justify-between gap-2">
      {/* 3 Tight Clickable Strategy Pills */}
      <div className="flex min-w-0 items-center gap-1.5">
        {planResult.plans.map((p) => {
          const active = p.plan_id === selectedPlan.plan_id;
          const shortName = SHORT_PLAN_LABELS[p.plan_id] ?? p.title;
          return (
            <button
              key={p.plan_id}
              type="button"
              title={`${p.title} — ${p.subtitle}`}
              onClick={() => onSelectPlan(p.plan_id)}
              className={`inline-flex shrink-0 items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] transition-colors cursor-pointer whitespace-nowrap ${
                active
                  ? 'border-[#0F172A] bg-white font-semibold text-[#0F172A] ring-1 ring-[#0F172A]'
                  : 'border-[#E4E4E7] bg-white/70 text-[#475569] hover:border-[#94A3B8] hover:bg-white'
              }`}
            >
              <span>{shortName}</span>
              <span className="font-mono text-[11px] font-bold text-[#059669] tabular-nums">
                {p.metrics.overall_efficiency_pct.toFixed(2)}%
              </span>
              <span className="font-mono text-[10px] text-[#64748B] tabular-nums">
                {p.metrics.total_fabric_m.toFixed(1)}m·{p.metrics.num_markers}SĐ
              </span>
              {p.recommended && (
                <span className="rounded bg-[#0F172A] px-1 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-white">
                  Tốt nhất
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Compact Auto-Proposed Limits Badge — fits on same single row at 1280px+ */}
      <div
        title="Giới hạn cắt đang áp dụng (* = Phần mềm tự đề xuất)"
        className="hidden xl:flex shrink-0 items-center gap-1.5 rounded border border-[#E4E4E7] bg-white px-2 py-1 font-mono text-[10px] text-[#475569] tabular-nums whitespace-nowrap"
      >
        <span className="hidden min-[1400px]:inline font-sans font-semibold text-[#64748B]">
          Đề xuất:
        </span>
        <span>
          ≤<strong className="text-[#0F172A]">{proposed_limits.max_plies_per_spread.value}</strong> lớp
          {!proposed_limits.max_plies_per_spread.user_specified && '*'}
        </span>
        <span className="text-[#CBD5E1]">·</span>
        <span>
          ≤<strong className="text-[#0F172A]">{proposed_limits.max_sets_per_marker.value}</strong> bộ
          {!proposed_limits.max_sets_per_marker.user_specified && '*'}
        </span>
        <span className="text-[#CBD5E1]">·</span>
        <span>
          <strong className="text-[#0F172A]">
            {Math.round(proposed_limits.max_table_length.value).toLocaleString('en-US')}
          </strong>
          mm{!proposed_limits.max_table_length.user_specified && '*'}
        </span>
      </div>
    </div>
  );
}

interface BottomPlanPanelProps {
  planResult: PlanRunResult;
  selectedPlan: CuttingPlanOption;
  selectedMarkerId: number;
  onSelectMarker: (markerId: number) => void;
}

export function BottomPlanPanel({
  planResult,
  selectedPlan,
  selectedMarkerId,
  onSelectMarker,
}: BottomPlanPanelProps) {
  const [subTab, setSubTab] = useState<'table' | 'metrics'>('table');
  const [collapsed, setCollapsed] = useState(false);

  const activeSizes = planResult.input_summary.active_sizes;
  const m = selectedPlan.metrics;
  const lim = planResult.proposed_limits;

  return (
    <div
      className={`shrink-0 border-t border-[#E4E4E7] bg-white flex flex-col transition-all ${
        collapsed ? 'h-9' : 'h-[196px] xl:h-[214px]'
      }`}
    >
      {/* Docked Panel Header Tabs */}
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-[#E4E4E7] bg-[#FAFAFA] px-3">
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => {
              setSubTab('table');
              setCollapsed(false);
            }}
            className={`rounded px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer ${
              subTab === 'table' && !collapsed
                ? 'bg-[#0F172A] text-white'
                : 'text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]'
            }`}
          >
            Bảng kế hoạch cắt ({selectedPlan.marker_details.length} sơ đồ)
          </button>
          <button
            type="button"
            onClick={() => {
              setSubTab('metrics');
              setCollapsed(false);
            }}
            className={`rounded px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer ${
              subTab === 'metrics' && !collapsed
                ? 'bg-[#0F172A] text-white'
                : 'text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]'
            }`}
          >
            8 Chỉ tiêu chi tiết &amp; Định mức từng cỡ
          </button>
        </div>

        <div className="flex items-center gap-3">
          <span className="hidden sm:inline font-mono text-[10px] text-[#64748B] tabular-nums">
            Định mức BQ: <strong className="text-[#0F172A]">{m.avg_norm_m_per_unit.toFixed(4)}</strong> m/SP ·
            Vải thừa: <strong className="text-[#0F172A]">{m.waste_fabric_m.toFixed(2)}</strong> m
          </span>
          <button
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            title={collapsed ? 'Mở rộng bảng' : 'Thu gọn để phóng lớn Canvas'}
            className="inline-flex h-6 items-center gap-1 rounded border border-[#E4E4E7] bg-white px-2 text-[10px] font-medium text-[#475569] hover:bg-[#F1F5F9] cursor-pointer"
          >
            {collapsed ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
            <span>{collapsed ? 'Mở bảng' : 'Thu gọn'}</span>
          </button>
        </div>
      </div>

      {/* Body */}
      {!collapsed && (
        <div className="flex-1 overflow-y-auto">
          {subTab === 'table' ? (
            <table className="w-full border-collapse text-xs">
              <thead className="sticky top-0 bg-white shadow-[0_1px_0_#E4E4E7]">
                <tr className="text-[10px] uppercase tracking-wider text-[#64748B]">
                  <th className="px-3.5 py-1.5 text-left font-semibold">Sơ đồ</th>
                  {activeSizes.map((sz) => (
                    <th key={sz} className="px-2.5 py-1.5 text-right font-mono font-semibold">
                      {sz}
                    </th>
                  ))}
                  <th className="px-3 py-1.5 text-right font-semibold">Số bàn</th>
                  <th className="px-3 py-1.5 text-left font-semibold">Số lớp từng bàn</th>
                  <th className="px-3 py-1.5 text-right font-semibold">Dài sơ đồ (m)</th>
                  <th className="px-3 py-1.5 text-right font-semibold">Tổng vải (m)</th>
                  <th className="px-3.5 py-1.5 text-right font-semibold">Hiệu suất (%)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F1F5F9] font-mono text-[11px] tabular-nums">
                {selectedPlan.marker_details.map((md) => {
                  const active = md.marker_id === selectedMarkerId;
                  return (
                    <tr
                      key={md.marker_id}
                      onClick={() => onSelectMarker(md.marker_id)}
                      className={`cursor-pointer transition-colors ${
                        active
                          ? 'bg-[#EFF6FF]/70 font-semibold shadow-[inset_3px_0_0_#0F172A]'
                          : 'hover:bg-[#F8FAFC]'
                      }`}
                    >
                      <td className="px-3.5 py-1.5 text-left text-[#0F172A]">
                        <span className="inline-flex items-center gap-1.5">
                          <span
                            className={`h-1.5 w-1.5 rounded-full ${
                              md.valid ? 'bg-[#059669]' : 'bg-[#DC2626]'
                            }`}
                          />
                          <span>Sơ đồ #{md.marker_id}</span>
                          {active && (
                            <span className="rounded bg-[#0F172A] px-1 py-px font-sans text-[9px] font-medium text-white">
                              Đang xem
                            </span>
                          )}
                        </span>
                      </td>
                      {activeSizes.map((sz) => (
                        <td key={sz} className="px-2.5 py-1.5 text-right text-[#0F172A]">
                          {md.ratio[sz] ?? 0}
                        </td>
                      ))}
                      <td className="px-3 py-1.5 text-right text-[#475569]">{md.num_spreads}</td>
                      <td className="px-3 py-1.5 text-left text-[#475569]">
                        [{md.spreads.join(', ')}] <span className="text-[#94A3B8]">({md.total_plies} lớp)</span>
                      </td>
                      <td className="px-3 py-1.5 text-right text-[#0F172A]">{md.length_m.toFixed(3)}</td>
                      <td className="px-3 py-1.5 text-right text-[#475569]">{md.fabric_m.toFixed(2)}</td>
                      <td className="px-3.5 py-1.5 text-right font-semibold text-[#059669]">
                        {md.efficiency_pct.toFixed(2)}%
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <div className="grid grid-cols-1 gap-3 p-3 md:grid-cols-3">
              {/* 8 Official Metrics */}
              <div className="md:col-span-2 grid grid-cols-4 gap-2">
                {[
                  ['1. Số sơ đồ', `${m.num_markers} sơ đồ`],
                  ['2. Số bàn trải', `${m.num_spreads} bàn`],
                  ['3. Dài lớn nhất', `${m.max_marker_length_m.toFixed(3)} m`],
                  ['4. Hiệu suất tổng', `${m.overall_efficiency_pct.toFixed(2)}%`],
                  ['5. Tổng vải', `${m.total_fabric_m.toFixed(2)} m`],
                  ['6. Định mức BQ', `${m.avg_norm_m_per_unit.toFixed(4)} m/SP`],
                  ['7. Vải thừa', `${m.waste_fabric_m.toFixed(2)} m`],
                  ['8. Thời gian', `${m.runtime_minutes.toFixed(3)} phút`],
                ].map(([label, val]) => (
                  <div
                    key={label}
                    className="rounded border border-[#E4E4E7] bg-[#FAFAFA] px-2.5 py-1.5"
                  >
                    <div className="text-[10px] font-medium text-[#64748B]">{label}</div>
                    <div className="mt-0.5 font-mono text-xs font-bold text-[#0F172A] tabular-nums">
                      {val}
                    </div>
                  </div>
                ))}
              </div>

              {/* Per-Size Fabric Norm + Auto-Proposed Limits */}
              <div className="space-y-2 rounded border border-[#E4E4E7] bg-[#FAFAFA] p-2.5 text-[11px]">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
                  Định mức từng cỡ (m/SP)
                </div>
                <div className="grid grid-cols-2 gap-1 font-mono tabular-nums">
                  {activeSizes.map((sz) => (
                    <div
                      key={sz}
                      className="flex items-center justify-between rounded border border-[#E4E4E7] bg-white px-2 py-0.5"
                    >
                      <span className="font-semibold text-[#0F172A]">{sz}</span>
                      <span className="text-[#334155]">
                        {(m.per_size_norm_m_per_unit[sz] ?? 0).toFixed(4)}
                      </span>
                    </div>
                  ))}
                </div>
                <div className="border-t border-[#E4E4E7] pt-1.5 font-mono text-[10px] text-[#64748B] tabular-nums">
                  Đề xuất: ≤{lim.max_plies_per_spread.value} lớp · ≤{lim.max_sets_per_marker.value} bộ ·{' '}
                  {Math.round(lim.max_table_length.value)} mm
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
