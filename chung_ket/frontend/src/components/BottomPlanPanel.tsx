import { useEffect, useRef, useState } from 'react';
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

/** Row 1 (40px): Single-row 3-Plan Switcher (with marker counts) + Status + Flat Hairline Export Buttons */
export function PlanActionBar({
  planResult,
  selectedPlan,
  onSelectPlan,
  onExportJson,
  onExportReportHtml,
}: PlanActionBarProps) {
  return (
    <div className="h-10 shrink-0 border-b border-(--border-subtle) bg-(--bg-subtle) px-3.5 flex items-center justify-between gap-2">
      {/* 3 Plan Tabs: single-row safe at 968px (1280 viewport) */}
      <div className="flex min-w-0 items-center gap-1.5 overflow-x-auto">
        {planResult.plans.map((p, idx) => {
          const active = p.plan_id === selectedPlan.plan_id;
          const tag = PLAN_SHORT_TAG[p.plan_id] ?? `PA ${idx + 1}`;
          return (
            <button
              key={p.plan_id}
              type="button"
              title={`${p.title} — ${p.subtitle} (${p.metrics.num_markers} sơ đồ, ${p.metrics.num_spreads} bàn)`}
              onClick={() => onSelectPlan(p.plan_id)}
              className={`inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md border px-2.5 text-xs transition-colors cursor-pointer whitespace-nowrap ${
                active
                  ? 'border-(--border-default) bg-(--bg-surface) text-(--text-primary) shadow-[inset_0_-2px_0_var(--accent)]'
                  : 'border-transparent bg-transparent text-(--text-secondary) hover:border-(--border-subtle) hover:bg-(--bg-surface)/70 hover:text-(--text-primary)'
              }`}
            >
              <span className={active ? 'font-semibold text-(--text-primary)' : 'font-medium'}>
                {tag}
              </span>
              <span className="num-tech text-[12.5px] font-bold text-(--status-ok)">
                {p.metrics.overall_efficiency_pct.toFixed(2)}%
              </span>
              <span className="num-tech text-[11px] font-medium text-(--text-muted)">
                · {p.metrics.num_markers} SĐ
              </span>
              {p.recommended && (
                <span
                  title="Phương án có hiệu suất sử dụng vải cao nhất"
                  className="inline-flex items-center gap-0.5 text-[11px] font-semibold text-(--accent)"
                >
                  <span aria-hidden="true">★</span>
                  <span className="hidden min-[1440px]:inline text-[10.5px]">Tốt nhất</span>
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Validation Status + Flat Hairline Export Tools (zero dark solid buttons) */}
      <div className="flex shrink-0 items-center gap-1.5">
        <span
          className={`inline-flex h-7 shrink-0 items-center gap-1 rounded-md border px-2 text-[11.5px] font-semibold whitespace-nowrap ${
            selectedPlan.valid
              ? 'border-(--status-ok-bd) bg-(--status-ok-bg) text-(--status-ok)'
              : 'border-(--status-err-bd) bg-(--status-err-bg) text-(--status-err)'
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

        <div className="h-4 w-px bg-(--border-subtle)" />

        <button
          type="button"
          onClick={onExportJson}
          title="Xuất file JSON kết quả chuẩn để Ban Giám khảo kiểm tra"
          className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md border border-(--border-default) bg-(--bg-surface) px-2.5 text-xs font-medium text-(--text-primary) hover:border-(--border-strong) hover:bg-(--bg-hover) transition-colors cursor-pointer whitespace-nowrap"
        >
          <Download className="h-3.5 w-3.5 text-(--text-secondary)" />
          <span>Xuất JSON</span>
        </button>

        <button
          type="button"
          onClick={onExportReportHtml}
          title="Tải file báo cáo Cutting Plan (HTML kèm hình vẽ sơ đồ & bảng 8 chỉ tiêu, mở trình duyệt để in PDF)"
          className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md border border-(--border-default) bg-(--bg-surface) px-2.5 text-xs font-medium text-(--text-primary) hover:border-(--border-strong) hover:bg-(--bg-hover) transition-colors cursor-pointer whitespace-nowrap"
        >
          <FileText className="h-3.5 w-3.5 text-(--text-secondary)" />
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
 * Row 2 (46px): Single-row flat KPI strip for all 8 official indicators (no card-in-card, zero wrap).
 */
export function HeroMetricsBar({ planResult, selectedPlan }: HeroMetricsBarProps) {
  const [normPopoverOpen, setNormPopoverOpen] = useState(false);
  const normRef = useRef<HTMLDivElement>(null);
  const m = selectedPlan.metrics;
  const activeSizes = planResult.input_summary.active_sizes;
  const maxSizeLen = activeSizes.reduce((acc, s) => Math.max(acc, s.length), 0);
  const compactInlineNorm = activeSizes.length <= 5 && maxSizeLen <= 6;

  useEffect(() => {
    if (!normPopoverOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      if (normRef.current && !normRef.current.contains(e.target as Node)) {
        setNormPopoverOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setNormPopoverOpen(false);
    };
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [normPopoverOpen]);

  return (
    <div className="relative h-[46px] shrink-0 border-b border-(--border-subtle) bg-(--bg-surface) px-3.5 flex items-center justify-between gap-3">
      {/* Left: Primary Fabric Efficiency + Fabric Usage + Waste + Norm */}
      <div className="flex min-w-0 items-center gap-3.5">
        <div className="flex shrink-0 flex-col leading-none">
          <span className="text-[11px] font-medium text-(--text-secondary)">Hiệu suất giác</span>
          <span className="mt-0.5 num-tech text-[20px] font-bold leading-none text-(--status-ok)">
            {m.overall_efficiency_pct.toFixed(2)}%
          </span>
        </div>

        <div className="h-7 w-px shrink-0 bg-(--border-subtle)" />

        <div className="flex shrink-0 flex-col leading-none">
          <span className="text-[11px] font-medium text-(--text-secondary)">Tổng lượng vải</span>
          <span className="mt-1 num-tech text-[14px] font-bold leading-none text-(--text-primary)">
            {m.total_fabric_m.toFixed(2)}
            <span className="ml-0.5 text-[11px] font-normal text-(--text-muted)">m</span>
          </span>
        </div>

        <div className="h-7 w-px shrink-0 bg-(--border-subtle)" />

        <div className="flex shrink-0 flex-col leading-none">
          <span className="text-[11px] font-medium text-(--text-secondary)">Vải thừa</span>
          <span className="mt-1 num-tech text-[14px] font-bold leading-none text-(--text-primary)">
            {m.waste_fabric_m.toFixed(2)}
            <span className="ml-0.5 text-[11px] font-normal text-(--text-muted)">m</span>
          </span>
        </div>

        <div className="h-7 w-px shrink-0 bg-(--border-subtle)" />

        {/* Metric #6: Định mức bình quân + từng cỡ (popover at <1440px or >5 sizes; inline >=1440px) */}
        <div ref={normRef} className="relative flex min-w-0 flex-col leading-none">
          <span className="text-[11px] font-medium text-(--text-secondary) whitespace-nowrap">
            Định mức (m/SP)
          </span>
          <div className="mt-1 flex items-center gap-1.5">
            <span className="num-tech text-[14px] font-bold leading-none text-(--text-primary) whitespace-nowrap">
              {m.avg_norm_m_per_unit.toFixed(4)}
            </span>

            {compactInlineNorm && (
              <span className="hidden min-[1440px]:inline truncate num-tech text-[11px] font-normal text-(--text-muted)">
                ({activeSizes
                  .map((sz) => `${sz} ${(m.per_size_norm_m_per_unit[sz] ?? 0).toFixed(2)}`)
                  .join(' · ')})
              </span>
            )}

            <button
              type="button"
              aria-expanded={normPopoverOpen}
              onClick={() => setNormPopoverOpen((v) => !v)}
              className={`${
                compactInlineNorm ? 'inline-flex min-[1440px]:hidden' : 'inline-flex'
              } h-5 shrink-0 items-center gap-0.5 rounded border border-(--border-default) bg-(--bg-subtle) px-1.5 text-[10.5px] font-medium text-(--text-secondary) hover:border-(--border-strong) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer whitespace-nowrap`}
            >
              <span>Theo cỡ ({activeSizes.length})</span>
              <ChevronDown className="h-2.5 w-2.5" />
            </button>
          </div>

          {normPopoverOpen && (
            <div className="absolute left-0 top-full z-40 mt-2 w-72 rounded-md border border-(--border-default) bg-(--bg-surface) p-2.5 shadow-lg">
              <div className="mb-2 flex items-center justify-between border-b border-(--border-subtle) pb-1.5">
                <span className="text-xs font-semibold text-(--text-primary)">
                  Định mức từng cỡ (m/SP)
                </span>
                <button
                  type="button"
                  onClick={() => setNormPopoverOpen(false)}
                  aria-label="Đóng"
                  className="rounded p-0.5 text-(--text-muted) hover:bg-(--bg-hover) cursor-pointer"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
              <div className="max-h-56 overflow-y-auto grid grid-cols-2 gap-1.5 num-tech text-xs">
                {activeSizes.map((sz) => (
                  <div
                    key={sz}
                    title={sz}
                    className="flex items-center justify-between gap-2 rounded border border-(--border-subtle) bg-(--bg-subtle) px-2 py-1"
                  >
                    <span className="truncate font-semibold text-(--text-primary)">{sz}</span>
                    <span className="shrink-0 text-(--text-secondary)">
                      {(m.per_size_norm_m_per_unit[sz] ?? 0).toFixed(4)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Right: Operational Counts & Runtime (flat hairline dividers, no card-in-card) */}
      <div className="flex shrink-0 items-center gap-3">
        <div className="h-7 w-px bg-(--border-subtle)" />

        <div className="flex flex-col leading-none">
          <span className="text-[11px] font-medium text-(--text-secondary)">Số sơ đồ</span>
          <span className="mt-1 num-tech text-[14px] font-bold leading-none text-(--text-primary)">
            {m.num_markers}
            <span className="ml-1 font-sans text-[11px] font-normal text-(--text-muted)">SĐ</span>
          </span>
        </div>

        <div className="h-7 w-px bg-(--border-subtle)" />

        <div className="flex flex-col leading-none">
          <span className="text-[11px] font-medium text-(--text-secondary)">Số bàn trải</span>
          <span className="mt-1 num-tech text-[14px] font-bold leading-none text-(--text-primary)">
            {m.num_spreads}
            <span className="ml-1 font-sans text-[11px] font-normal text-(--text-muted)">bàn</span>
          </span>
        </div>

        <div className="h-7 w-px bg-(--border-subtle)" />

        <div
          className="flex flex-col leading-none"
          title={`Tổng thời gian xử lý: ${m.runtime_seconds.toFixed(2)} giây`}
        >
          <span className="text-[11px] font-medium text-(--text-secondary)">Thời gian</span>
          <span className="mt-1 num-tech text-[14px] font-bold leading-none text-(--text-primary)">
            {m.runtime_minutes.toFixed(3)}
            <span className="ml-1 font-sans text-[11px] font-normal text-(--text-muted)">phút</span>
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
 * Row 4: Full-width adaptive Cutting Plan Table with sticky thead, tfoot & Sơ đồ column.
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
      className={`shrink-0 border-t border-(--border-subtle) bg-(--bg-surface) flex flex-col transition-all ${
        collapsed ? 'h-8' : 'h-[168px] [@media(min-height:820px)]:h-[208px]'
      }`}
    >
      {/* Clean Hairline Section Header Bar (32px, no decorative vertical accent bar) */}
      <div className="flex h-8 shrink-0 items-center justify-between border-b border-(--border-subtle) bg-(--bg-subtle) px-3.5">
        <span className="text-[12px] font-semibold text-(--text-primary)">
          Kế hoạch cắt &amp; Chiều dài từng sơ đồ
        </span>

        <button
          type="button"
          onClick={() => setCollapsed((v) => !v)}
          title={collapsed ? 'Mở rộng bảng kế hoạch cắt' : 'Thu gọn để phóng lớn bản vẽ'}
          className="inline-flex h-6 items-center gap-1 rounded border border-(--border-default) bg-(--bg-surface) px-2 text-[11px] font-medium text-(--text-secondary) hover:border-(--border-strong) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer"
        >
          {collapsed ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
          <span>{collapsed ? 'Mở bảng' : 'Thu gọn'}</span>
        </button>
      </div>

      {/* Full-Width Cutting Plan Table (sticky thead, sticky tfoot, sticky left column) */}
      {!collapsed && (
        <div className="flex-1 min-h-0 overflow-auto">
          <table className="w-full border-collapse text-xs">
            <thead className="sticky top-0 z-20 bg-(--bg-subtle) shadow-[0_1px_0_var(--border-subtle)]">
              <tr className="text-[11px] font-medium text-(--text-secondary) whitespace-nowrap">
                <th className="sticky left-0 z-30 bg-(--bg-subtle) px-3.5 py-1.5 text-left font-semibold shadow-[1px_0_0_var(--border-subtle)]">
                  Sơ đồ
                </th>
                {activeSizes.map((sz) => (
                  <th key={sz} title={sz} className="px-3 py-1.5 text-right num-tech font-semibold">
                    {sz}
                  </th>
                ))}
                <th className="px-3 py-1.5 text-right font-semibold">Số bàn</th>
                <th className="px-3 py-1.5 text-left font-semibold">Số lớp từng bàn</th>
                <th className="px-3 py-1.5 text-right font-semibold">Chiều dài (m)</th>
                <th className="px-3.5 py-1.5 text-right font-semibold">Hiệu suất (%)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-(--border-subtle) num-tech text-xs">
              {selectedPlan.marker_details.map((md) => {
                const active = md.marker_id === selectedMarkerId;
                return (
                  <tr
                    key={md.marker_id}
                    tabIndex={0}
                    aria-selected={active}
                    onClick={() => onSelectMarker(md.marker_id)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        onSelectMarker(md.marker_id);
                      }
                    }}
                    className={`cursor-pointer transition-colors ${
                      active
                        ? 'bg-(--selected-row-bg) font-semibold'
                        : 'bg-(--bg-surface) hover:bg-(--bg-subtle)'
                    }`}
                  >
                    <td
                      className={`sticky left-0 z-10 px-3.5 py-1.5 text-left text-(--text-primary) whitespace-nowrap ${
                        active
                          ? 'bg-(--selected-row-bg) shadow-[inset_2px_0_0_var(--accent),1px_0_0_var(--border-subtle)]'
                          : 'bg-(--bg-surface) shadow-[1px_0_0_var(--border-subtle)]'
                      }`}
                    >
                      <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                        <span
                          className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                            md.valid ? 'bg-(--status-ok)' : 'bg-(--status-err)'
                          }`}
                        />
                        <span>Sơ đồ #{md.marker_id}</span>
                      </span>
                    </td>
                    {activeSizes.map((sz) => (
                      <td key={sz} className="px-3 py-1.5 text-right text-(--text-primary) whitespace-nowrap">
                        {md.ratio[sz] ?? 0}
                      </td>
                    ))}
                    <td className="px-3 py-1.5 text-right text-(--text-secondary) whitespace-nowrap">
                      {md.num_spreads}
                    </td>
                    <td className="px-3 py-1.5 text-left text-(--text-secondary) whitespace-nowrap">
                      [{md.spreads.join(', ')}]{' '}
                      <span className="font-sans text-(--text-muted)">· tổng {md.total_plies}</span>
                    </td>
                    <td className="px-3 py-1.5 text-right font-semibold text-(--text-primary) whitespace-nowrap">
                      {md.length_m.toFixed(3)}
                    </td>
                    <td className="px-3.5 py-1.5 text-right font-semibold text-(--status-ok) whitespace-nowrap">
                      {md.efficiency_pct.toFixed(2)}%
                    </td>
                  </tr>
                );
              })}
            </tbody>
            {/* Sticky Order-Verification Footer */}
            <tfoot className="sticky bottom-0 z-20 border-t border-(--border-subtle) bg-(--bg-subtle) num-tech text-xs font-semibold shadow-[0_-1px_0_var(--border-subtle)]">
              <tr>
                <td className="sticky left-0 z-30 bg-(--bg-subtle) px-3.5 py-1.5 text-left font-sans text-[11px] font-semibold text-(--text-secondary) whitespace-nowrap shadow-[1px_0_0_var(--border-subtle)]">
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
                        diff === 0 ? 'text-(--status-ok)' : 'text-(--status-err)'
                      }`}
                    >
                      {cut}/{req}
                    </td>
                  );
                })}
                <td colSpan={4} className="px-3 py-1.5 text-left font-sans text-[11.5px] font-medium whitespace-nowrap">
                  {allOrderMatched ? (
                    <span className="text-(--status-ok)">✓ Đúng đơn hàng (0 thừa, 0 thiếu)</span>
                  ) : (
                    <span className="text-(--status-err)">✗ Cảnh báo lệch số lượng đơn hàng</span>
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
