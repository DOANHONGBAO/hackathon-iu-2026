import { useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  FileText,
  X,
  XCircle,
} from 'lucide-react';
import type { CuttingPlanOption, PlanRunResult } from '../types';

const PLAN_SHORT_TAG: Record<string, string> = {
  pure_efficiency: 'PA 1',
  balanced: 'PA 2',
  min_markers: 'PA 3',
};

interface PlanActionBarProps {
  planResult: PlanRunResult;
  selectedPlan: CuttingPlanOption;
  onSelectPlan: (planId: string) => void;
  onExportJson: () => void;
  onExportReportHtml: () => void;
}

/** Row 1: Compact 3-Plan Switcher (bold % efficiency) + Validation Pill + Xuất JSON & Báo cáo */
export function PlanActionBar({
  planResult,
  selectedPlan,
  onSelectPlan,
  onExportJson,
  onExportReportHtml,
}: PlanActionBarProps) {
  return (
    <div className="shrink-0 border-b border-[#E4E4E7] bg-[#FAFAFA] px-4 py-1.5 flex flex-wrap items-center justify-between gap-2">
      {/* 3 Clean Plan Pills — big bold % efficiency */}
      <div className="flex min-w-0 items-center gap-2 overflow-x-auto">
        {planResult.plans.map((p, idx) => {
          const active = p.plan_id === selectedPlan.plan_id;
          const tag = PLAN_SHORT_TAG[p.plan_id] ?? `PA ${idx + 1}`;
          return (
            <button
              key={p.plan_id}
              type="button"
              title={`${p.title} — ${p.subtitle}`}
              onClick={() => onSelectPlan(p.plan_id)}
              className={`inline-flex shrink-0 items-center gap-2 rounded-md border px-3 py-1 transition-colors cursor-pointer whitespace-nowrap ${
                active
                  ? 'border-[#0F172A] bg-white text-[#0F172A] ring-1 ring-[#0F172A]'
                  : 'border-[#E4E4E7] bg-white/75 text-[#475569] hover:border-[#94A3B8] hover:bg-white'
              }`}
            >
              <span className={`text-[13px] ${active ? 'font-bold text-[#0F172A]' : 'font-semibold text-[#475569]'}`}>
                {tag}
              </span>
              <span className="font-mono text-sm font-extrabold text-[#059669] tabular-nums">
                {p.metrics.overall_efficiency_pct.toFixed(2)}%
              </span>
              {p.recommended && (
                <span className="rounded bg-[#0F172A] px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-white">
                  Tốt nhất
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Validation Status + Export Buttons */}
      <div className="flex shrink-0 items-center gap-2">
        <span
          className={`inline-flex shrink-0 items-center gap-1 rounded border px-2 py-0.5 text-xs font-semibold whitespace-nowrap ${
            selectedPlan.valid
              ? 'border-[#059669]/25 bg-[#ECFDF5] text-[#059669]'
              : 'border-[#DC2626]/30 bg-[#FEF2F2] text-[#DC2626]'
          }`}
        >
          {selectedPlan.valid ? (
            <>
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              <span>Hợp lệ 100%</span>
            </>
          ) : (
            <>
              <XCircle className="h-3.5 w-3.5 shrink-0" />
              <span>Vi phạm ({selectedPlan.error_count})</span>
            </>
          )}
        </span>

        <div className="h-4 w-px bg-[#E4E4E7]" />

        <button
          type="button"
          onClick={onExportJson}
          title="Xuất file JSON kết quả chuẩn để Ban Giám khảo kiểm tra"
          className="inline-flex h-8 items-center gap-1.5 rounded-md bg-[#0F172A] px-3 text-xs font-semibold text-white hover:bg-[#1E293B] transition-colors cursor-pointer"
        >
          <Download className="h-3.5 w-3.5" />
          <span>Xuất JSON</span>
        </button>

        <button
          type="button"
          onClick={onExportReportHtml}
          title="Tải file báo cáo Cutting Plan (HTML kèm hình vẽ sơ đồ & bảng 8 chỉ tiêu, mở trình duyệt để in PDF)"
          className="inline-flex h-8 items-center gap-1.5 rounded-md border border-[#D4D4D8] bg-white px-2.5 text-xs font-medium text-[#0F172A] hover:bg-[#F1F5F9] transition-colors cursor-pointer"
        >
          <FileText className="h-3.5 w-3.5" />
          <span>Báo cáo</span>
        </button>
      </div>
    </div>
  );
}

interface HeroMetricsBarProps {
  planResult: PlanRunResult;
  selectedPlan: CuttingPlanOption;
}

/**
 * Row 2: Dedicated single-home Hero Bar for global Official Metrics (Section 3.2).
 * Adapts cleanly when there are 1 size, 4 sizes, or 12+ arbitrary/numeric/special-char sizes!
 */
export function HeroMetricsBar({ planResult, selectedPlan }: HeroMetricsBarProps) {
  const [normPopoverOpen, setNormPopoverOpen] = useState(false);
  const m = selectedPlan.metrics;
  const activeSizes = planResult.input_summary.active_sizes;
  const maxSizeLen = activeSizes.reduce((acc, s) => Math.max(acc, s.length), 0);
  const compactInlineNorm = activeSizes.length <= 5 && maxSizeLen <= 6;

  return (
    <div className="relative shrink-0 border-b border-[#E4E4E7] bg-white px-4 py-2.5 flex flex-wrap items-center justify-between gap-x-5 gap-y-2">
      {/* Primary Competition Metrics */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5">
        <div className="flex flex-col">
          <span className="text-[11px] font-bold uppercase tracking-wide text-[#047857]">
            Hiệu suất giác
          </span>
          <span className="font-mono text-2xl font-extrabold leading-tight text-[#059669] tabular-nums">
            {m.overall_efficiency_pct.toFixed(2)}%
          </span>
        </div>

        <div className="h-9 w-px bg-[#E4E4E7]" />

        <div className="flex flex-col">
          <span className="text-[11px] font-bold uppercase tracking-wide text-[#334155]">
            Tổng lượng vải
          </span>
          <span className="font-mono text-lg font-extrabold leading-tight text-[#0F172A] tabular-nums">
            {m.total_fabric_m.toFixed(2)}{' '}
            <span className="text-xs font-semibold text-[#64748B]">m</span>
          </span>
        </div>

        <div className="h-9 w-px bg-[#E4E4E7]" />

        <div className="flex flex-col">
          <span className="text-[11px] font-bold uppercase tracking-wide text-[#334155]">
            Lượng vải thừa
          </span>
          <span className="font-mono text-base font-extrabold leading-tight text-[#0F172A] tabular-nums">
            {m.waste_fabric_m.toFixed(2)}{' '}
            <span className="text-xs font-semibold text-[#64748B]">m</span>
          </span>
        </div>

        <div className="h-9 w-px bg-[#E4E4E7]" />

        {/* Metric #6: Định mức bình quân + từng cỡ (adaptive for any count/format of sizes!) */}
        <div className="relative flex flex-col">
          <span className="text-[11px] font-bold uppercase tracking-wide text-[#334155]">
            Định mức (m/SP)
          </span>
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <span className="font-mono text-base font-extrabold leading-tight text-[#0F172A] tabular-nums">
              {m.avg_norm_m_per_unit.toFixed(4)}
            </span>
            {compactInlineNorm ? (
              <span className="font-mono text-[11px] font-medium text-[#475569] tabular-nums">
                ({activeSizes
                  .map((sz) => `${sz} ${(m.per_size_norm_m_per_unit[sz] ?? 0).toFixed(2)}`)
                  .join(' · ')})
              </span>
            ) : (
              <button
                type="button"
                onClick={() => setNormPopoverOpen((v) => !v)}
                className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-[#F8FAFC] px-2 py-0.5 text-[11px] font-semibold text-[#1D4ED8] hover:bg-[#EFF6FF] cursor-pointer whitespace-nowrap"
              >
                <span>Theo cỡ ({activeSizes.length})</span>
                <ChevronDown className="h-3 w-3" />
              </button>
            )}
          </div>

          {!compactInlineNorm && normPopoverOpen && (
            <div className="absolute left-0 top-full z-40 mt-2 w-72 rounded-lg border border-[#CBD5E1] bg-white p-2.5 shadow-xl">
              <div className="mb-2 flex items-center justify-between border-b border-[#E4E4E7] pb-1.5">
                <span className="text-xs font-bold text-[#0F172A]">
                  Định mức từng cỡ (m/SP)
                </span>
                <button
                  type="button"
                  onClick={() => setNormPopoverOpen(false)}
                  className="rounded p-0.5 text-[#64748B] hover:bg-[#F1F5F9] cursor-pointer"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
              <div className="max-h-56 overflow-y-auto grid grid-cols-2 gap-1.5 font-mono text-xs tabular-nums">
                {activeSizes.map((sz) => (
                  <div
                    key={sz}
                    title={sz}
                    className="flex items-center justify-between gap-2 rounded border border-[#E4E4E7] bg-[#F8FAFC] px-2 py-1"
                  >
                    <span className="truncate font-bold text-[#0F172A]">{sz}</span>
                    <span className="shrink-0 font-semibold text-[#334155]">
                      {(m.per_size_norm_m_per_unit[sz] ?? 0).toFixed(4)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Operational Counts & Runtime */}
      <div className="flex items-center gap-4 rounded-md border border-[#E4E4E7] bg-[#F8FAFC] px-3.5 py-1.5">
        <div className="flex flex-col">
          <span className="text-[11px] font-bold text-[#334155]">Số sơ đồ</span>
          <span className="font-mono text-sm font-extrabold text-[#0F172A] tabular-nums">
            {m.num_markers} <span className="text-[11px] font-medium text-[#64748B]">sơ đồ</span>
          </span>
        </div>

        <div className="h-6 w-px bg-[#E4E4E7]" />

        <div className="flex flex-col">
          <span className="text-[11px] font-bold text-[#334155]">Số bàn trải</span>
          <span className="font-mono text-sm font-extrabold text-[#0F172A] tabular-nums">
            {m.num_spreads} <span className="text-[11px] font-medium text-[#64748B]">bàn</span>
          </span>
        </div>

        <div className="h-6 w-px bg-[#E4E4E7]" />

        <div className="flex flex-col" title={`Tổng thời gian chạy: ${m.runtime_seconds.toFixed(2)} giây`}>
          <span className="text-[11px] font-bold text-[#334155]">Thời gian</span>
          <span className="font-mono text-sm font-extrabold text-[#0F172A] tabular-nums">
            {m.runtime_minutes.toFixed(3)}{' '}
            <span className="text-[11px] font-medium text-[#64748B]">phút</span>
          </span>
        </div>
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

/**
 * Row 4: Full-width adaptive Cutting Plan Table (horizontal + vertical scroll with sticky Sơ đồ column for 10+ sizes).
 */
export function BottomPlanPanel({
  planResult,
  selectedPlan,
  selectedMarkerId,
  onSelectMarker,
}: BottomPlanPanelProps) {
  const [collapsed, setCollapsed] = useState(false);

  const activeSizes = planResult.input_summary.active_sizes;
  const orderCheck = selectedPlan.order_check ?? {};
  const allOrderMatched = activeSizes.every((sz) => (orderCheck[sz]?.diff ?? 0) === 0);

  return (
    <div
      className={`shrink-0 border-t border-[#E4E4E7] bg-white flex flex-col transition-all ${
        collapsed ? 'h-9' : 'h-[200px] xl:h-[218px]'
      }`}
    >
      {/* Prominent Section Header Bar */}
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-[#E4E4E7] bg-[#FAFAFA] px-4">
        <span className="border-l-[3px] border-[#2563EB] pl-2.5 text-[13.5px] font-bold tracking-tight text-[#0F172A]">
          Kế hoạch cắt &amp; Chiều dài từng sơ đồ
        </span>

        <button
          type="button"
          onClick={() => setCollapsed((v) => !v)}
          title={collapsed ? 'Mở rộng bảng kế hoạch cắt' : 'Thu gọn để phóng lớn bản vẽ'}
          className="inline-flex h-6 items-center gap-1 rounded border border-[#E4E4E7] bg-white px-2 text-[11px] font-semibold text-[#475569] hover:bg-[#F1F5F9] cursor-pointer"
        >
          {collapsed ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
          <span>{collapsed ? 'Mở bảng' : 'Thu gọn'}</span>
        </button>
      </div>

      {/* Full-Width Cutting Plan Table (horizontal + vertical scroll safe for any size count!) */}
      {!collapsed && (
        <div className="flex-1 min-h-0 overflow-auto">
          <table className="w-full border-collapse text-xs">
            <thead className="sticky top-0 z-20 bg-white shadow-[0_1px_0_#E4E4E7]">
              <tr className="text-[11px] uppercase tracking-wider text-[#334155] whitespace-nowrap">
                <th className="sticky left-0 z-30 bg-white px-4 py-1.5 text-left font-bold shadow-[1px_0_0_#F1F5F9]">
                  Sơ đồ
                </th>
                {activeSizes.map((sz) => (
                  <th key={sz} title={sz} className="px-3 py-1.5 text-right font-mono font-bold normal-case">
                    {sz}
                  </th>
                ))}
                <th className="px-3 py-1.5 text-right font-bold">Số bàn</th>
                <th className="px-3 py-1.5 text-left font-bold">Số lớp từng bàn</th>
                <th className="px-3 py-1.5 text-right font-bold">Chiều dài (m)</th>
                <th className="px-4 py-1.5 text-right font-bold">Hiệu suất (%)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F1F5F9] font-mono text-xs tabular-nums">
              {selectedPlan.marker_details.map((md) => {
                const active = md.marker_id === selectedMarkerId;
                return (
                  <tr
                    key={md.marker_id}
                    onClick={() => onSelectMarker(md.marker_id)}
                    className={`cursor-pointer transition-colors ${
                      active
                        ? 'bg-[#EFF6FF] font-semibold'
                        : 'bg-white hover:bg-[#F8FAFC]'
                    }`}
                  >
                    <td
                      className={`sticky left-0 z-10 px-4 py-1.5 text-left text-[#0F172A] whitespace-nowrap shadow-[1px_0_0_#F1F5F9] ${
                        active ? 'bg-[#EFF6FF] shadow-[inset_3px_0_0_#2563EB,1px_0_0_#DBEAFE]' : 'bg-white'
                      }`}
                    >
                      <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                        <span
                          className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                            md.valid ? 'bg-[#059669]' : 'bg-[#DC2626]'
                          }`}
                        />
                        <span>Sơ đồ #{md.marker_id}</span>
                        {active && (
                          <span className="rounded bg-[#2563EB] px-1.5 py-px font-sans text-[10px] font-semibold text-white whitespace-nowrap">
                            Đang xem
                          </span>
                        )}
                      </span>
                    </td>
                    {activeSizes.map((sz) => (
                      <td key={sz} className="px-3 py-1.5 text-right text-[#0F172A] whitespace-nowrap">
                        {md.ratio[sz] ?? 0}
                      </td>
                    ))}
                    <td className="px-3 py-1.5 text-right text-[#475569] whitespace-nowrap">{md.num_spreads}</td>
                    <td className="px-3 py-1.5 text-left text-[#475569] whitespace-nowrap">
                      [{md.spreads.join(', ')}] <span className="text-[#94A3B8]">({md.total_plies} lớp)</span>
                    </td>
                    <td className="px-3 py-1.5 text-right font-bold text-[#0F172A] whitespace-nowrap">
                      {md.length_m.toFixed(3)}
                    </td>
                    <td className="px-4 py-1.5 text-right font-bold text-[#059669] whitespace-nowrap">
                      {md.efficiency_pct.toFixed(2)}%
                    </td>
                  </tr>
                );
              })}
            </tbody>
            {/* Sticky Order-Verification Footer */}
            <tfoot className="sticky bottom-0 z-20 border-t border-[#E4E4E7] bg-[#F8FAFC] font-mono text-xs font-bold tabular-nums">
              <tr>
                <td className="sticky left-0 z-30 bg-[#F8FAFC] px-4 py-1.5 text-left font-sans text-[11px] font-bold uppercase tracking-wider text-[#334155] whitespace-nowrap shadow-[1px_0_0_#E4E4E7]">
                  Tổng cắt / ĐH
                </td>
                {activeSizes.map((sz) => {
                  const oc = orderCheck[sz];
                  const req = oc?.required ?? planResult.input_summary.order[sz] ?? 0;
                  const cut = oc?.cut ?? req;
                  const diff = oc?.diff ?? 0;
                  return (
                    <td
                      key={sz}
                      title={`Cỡ ${sz}: cắt ${cut} / yêu cầu ${req} (chênh lệch ${diff})`}
                      className={`px-3 py-1.5 text-right whitespace-nowrap ${
                        diff === 0 ? 'text-[#059669]' : 'text-[#DC2626]'
                      }`}
                    >
                      {cut}/{req}
                    </td>
                  );
                })}
                <td colSpan={4} className="px-3 py-1.5 text-left font-sans text-xs font-semibold whitespace-nowrap">
                  {allOrderMatched ? (
                    <span className="text-[#059669]">✓ Đúng đơn hàng (0 thừa, 0 thiếu)</span>
                  ) : (
                    <span className="text-[#DC2626]">✗ Cảnh báo lệch số lượng đơn hàng</span>
                  )}
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </div>
  );
}
