import { useEffect, useMemo, useRef, useState } from 'react';
import { Download, Maximize2, Minus, Plus, Tag } from 'lucide-react';
import type { DirectionMode, InputSummary, MainTab } from '../types';

const DIRECTION_SHORT_LABEL: Record<DirectionMode, string> = {
  all_one_way: 'Tất cả 1 chiều (0°)',
  per_set_one_way: 'Mỗi bộ 1 chiều (0°/180°)',
  free_180: 'Tự do (0° / 180°)',
};

interface EmptyCadBlueprintProps {
  mode: MainTab;
  datasetName: string;
  inputSummary: InputSummary | null;
  maxTableLengthMm: number | null;
  directionMode: DirectionMode;
  minGapMm: number;
  singleModeLabel?: string;
}

/**
 * CAD Drafting Empty State: renders a real-scale empty fabric sheet with technical rulers
 * and a quiet hairline Title Block — zero duplicate CTA buttons and identical docked 28px
 * bottom status bar so the viewport never shifts when results arrive.
 */
export function EmptyCadBlueprint({
  mode,
  datasetName,
  inputSummary,
  maxTableLengthMm,
  directionMode,
  minGapMm,
  singleModeLabel,
}: EmptyCadBlueprintProps) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [vp, setVp] = useState({ width: 960, height: 520 });

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.floor(entry.contentRect.width);
        const h = Math.floor(entry.contentRect.height);
        if (w > 40 && h > 40) setVp({ width: w, height: h });
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const W = inputSummary?.W && inputSummary.W > 0 ? inputSummary.W : 1500;
  const hasExplicitTableLimit = maxTableLengthMm !== null && maxTableLengthMm > 0;
  // Use actual table length when specified, otherwise a balanced 6000 mm preview sheet with open right edge
  const sheetL = hasExplicitTableLimit ? Math.max(1200, maxTableLengthMm) : 6000;

  const fitBox = useMemo(() => {
    const padL = Math.max(220, sheetL * 0.045);
    const padR = Math.max(140, sheetL * 0.035);
    const padT = Math.max(200, W * 0.145);
    const padB = Math.max(150, W * 0.11);

    const contentW = sheetL + padL + padR;
    const contentH = W + padT + padB;
    const contentCx = -padL + contentW * 0.5;
    const contentCy = -padT + contentH * 0.5;

    const vpAspect = vp.width / Math.max(1, vp.height);
    const contentAspect = contentW / Math.max(1, contentH);

    let baseW = contentW;
    let baseH = contentH;
    if (vpAspect > contentAspect) {
      baseW = contentH * vpAspect;
    } else {
      baseH = contentW / vpAspect;
    }

    return {
      x: contentCx - baseW * 0.5,
      y: contentCy - baseH * 0.5,
      w: baseW,
      h: baseH,
    };
  }, [sheetL, W, vp.width, vp.height]);

  const pxPerMm = vp.width / Math.max(fitBox.w, 1e-6);
  const stroke1 = 1 / Math.max(pxPerMm, 0.01);
  const rulerFontMm = 10.5 / Math.max(pxPerMm, 0.01);

  const majorStepX = sheetL >= 6000 ? 1000 : sheetL >= 2500 ? 500 : 250;
  const gridStep = 500;
  const majorStepY = W >= 1000 ? 500 : 250;

  const xTicks: number[] = [];
  for (let x = 0; x <= sheetL + 0.1; x += majorStepX) xTicks.push(x);
  const yTicks: number[] = [];
  for (let y = 0; y <= W + 0.1; y += majorStepY) yTicks.push(y);

  const tableLabel = hasExplicitTableLimit
    ? `${Number((maxTableLengthMm / 1000).toFixed(2))} m`
    : 'Không giới hạn';

  return (
    <div className="flex flex-1 min-h-0 flex-col bg-(--bg-canvas)">
      {/* Quiet Top Blueprint Header (36px) */}
      <div className="flex h-9 shrink-0 items-center justify-between gap-2 border-b border-(--border-subtle) bg-(--bg-surface) px-3.5">
        <div className="flex min-w-0 items-center gap-2 text-xs">
          <span className="font-semibold text-(--text-primary) whitespace-nowrap">
            {mode === 'cutting_plan' ? 'Bản vẽ sơ đồ cắt' : 'Bản vẽ giác theo tỷ lệ cỡ'}
          </span>
          <span className="text-(--border-default)">|</span>
          <span className="truncate num-tech text-[11.5px] text-(--text-secondary)">
            {datasetName || 'Chưa chọn dữ liệu'}
          </span>
        </div>
        <div className="flex shrink-0 items-center gap-3 num-tech text-[11px] text-(--text-muted)">
          <span>Khổ W {W} mm</span>
          <span>Dài bàn: {tableLabel}</span>
        </div>
      </div>

      {/* Real-scale Empty Fabric Drafting Sheet */}
      <div ref={wrapRef} className="cad-surround relative flex-1 min-h-0 overflow-hidden select-none">
        <svg
          viewBox={`${fitBox.x} ${fitBox.y} ${fitBox.w} ${fitBox.h}`}
          preserveAspectRatio="xMidYMid meet"
          className="block h-full w-full"
          aria-label="Khung bản vẽ tấm vải chờ giác sơ đồ"
        >
          <defs>
            <clipPath id="emptyFabricClip">
              <rect x={0} y={0} width={sheetL} height={W} />
            </clipPath>
            <linearGradient id="openRightFade" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0" />
              <stop offset="100%" stopColor="#F2F3F5" stopOpacity="0.92" />
            </linearGradient>
          </defs>

          {/* White Fabric Sheet */}
          <rect x={0} y={0} width={sheetL} height={W} fill="#FFFFFF" />

          {/* 500 mm Technical Grid inside Fabric */}
          <g clipPath="url(#emptyFabricClip)" pointerEvents="none">
            {Array.from({ length: Math.floor(sheetL / gridStep) }, (_, i) => (i + 1) * gridStep).map(
              (x) => (
                <line
                  key={`egx-${x}`}
                  x1={x}
                  y1={0}
                  x2={x}
                  y2={W}
                  stroke={x % (gridStep * 2) === 0 ? '#E6E8EC' : '#F1F3F6'}
                  strokeWidth={stroke1}
                />
              )
            )}
            {Array.from({ length: Math.floor(W / gridStep) }, (_, i) => (i + 1) * gridStep).map(
              (y) => (
                <line
                  key={`egy-${y}`}
                  x1={0}
                  y1={W - y}
                  x2={sheetL}
                  y2={W - y}
                  stroke="#E6E8EC"
                  strokeWidth={stroke1}
                />
              )
            )}
          </g>

          {/* Fabric Borders: closed right edge if table limit set, open faded edge if unlimited */}
          {hasExplicitTableLimit ? (
            <>
              <rect
                x={0}
                y={0}
                width={sheetL}
                height={W}
                fill="none"
                stroke="#374151"
                strokeWidth={1.5 * stroke1}
              />
              <line
                x1={sheetL}
                y1={-16 * stroke1}
                x2={sheetL}
                y2={W + 12 * stroke1}
                stroke="#C81E1E"
                strokeWidth={1.4 * stroke1}
                strokeDasharray={`${6 * stroke1} ${4 * stroke1}`}
              />
              <text
                x={sheetL - 4 * stroke1}
                y={-15 * stroke1}
                textAnchor="end"
                fontFamily='"IBM Plex Mono", ui-monospace, monospace'
                fontSize={rulerFontMm}
                fontWeight="600"
                fill="#C81E1E"
              >
                Max {Number((maxTableLengthMm / 1000).toFixed(2))}m
              </text>
            </>
          ) : (
            <>
              <rect
                x={sheetL * 0.86}
                y={0}
                width={sheetL * 0.14}
                height={W}
                fill="url(#openRightFade)"
                pointerEvents="none"
              />
              <polyline
                points={`${sheetL},0 0,0 0,${W} ${sheetL},${W}`}
                fill="none"
                stroke="#374151"
                strokeWidth={1.5 * stroke1}
              />
              <line
                x1={sheetL}
                y1={0}
                x2={sheetL}
                y2={W}
                stroke="#9CA4B2"
                strokeWidth={1.2 * stroke1}
                strokeDasharray={`${5 * stroke1} ${5 * stroke1}`}
              />
              <text
                x={sheetL - 4 * stroke1}
                y={-15 * stroke1}
                textAnchor="end"
                fontFamily='"IBM Plex Mono", ui-monospace, monospace'
                fontSize={rulerFontMm}
                fontWeight="500"
                fill="#6B7485"
              >
                Dài bàn: Không giới hạn
              </text>
            </>
          )}

          {/* Origin (0,0) */}
          <circle cx={0} cy={W} r={3 * stroke1} fill="#111827" />

          {/* Bottom X-axis Ruler */}
          <g pointerEvents="none">
            {xTicks.map((x) => (
              <g key={`ext-${x}`}>
                <line
                  x1={x}
                  y1={W}
                  x2={x}
                  y2={W + 5 * stroke1}
                  stroke="#9CA4B2"
                  strokeWidth={stroke1}
                />
                <text
                  x={x}
                  y={W + 17 * stroke1}
                  textAnchor="middle"
                  fontFamily='"IBM Plex Mono", ui-monospace, monospace'
                  fontSize={rulerFontMm}
                  fill="#6B7485"
                >
                  {x === 0 ? '0' : x >= 1000 ? `${(x / 1000).toFixed(x % 1000 === 0 ? 0 : 1)}m` : `${x}`}
                </text>
              </g>
            ))}
          </g>

          {/* Left Y-axis Ruler (0 at bottom, W at top) */}
          <g pointerEvents="none">
            {yTicks.map((y) => (
              <g key={`eyt-${y}`}>
                <line
                  x1={-5 * stroke1}
                  y1={W - y}
                  x2={0}
                  y2={W - y}
                  stroke="#9CA4B2"
                  strokeWidth={stroke1}
                />
                <text
                  x={-9 * stroke1}
                  y={W - y + 3.5 * stroke1}
                  textAnchor="end"
                  fontFamily='"IBM Plex Mono", ui-monospace, monospace'
                  fontSize={rulerFontMm}
                  fill="#6B7485"
                >
                  {y}
                </text>
              </g>
            ))}
          </g>
        </svg>

        {/* Flat Architectural CAD Title Block (Zero Duplicate Primary CTA) */}
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-4">
          <div className="w-full max-w-[440px] rounded-md border border-(--border-default) bg-(--bg-surface)/94 px-4 py-3.5 backdrop-blur-[1px]">
            <div className="flex items-center justify-between gap-2 border-b border-(--border-subtle) pb-2">
              <span className="text-[12.5px] font-semibold text-(--text-primary)">
                {mode === 'cutting_plan'
                  ? 'Sẵn sàng lập kế hoạch cắt'
                  : 'Sẵn sàng giác sơ đồ theo tỷ lệ cỡ'}
              </span>
              <span className="num-tech text-[11px] font-medium text-(--text-muted)">
                {datasetName || 'Chưa nạp file'}
              </span>
            </div>

            <div className="grid grid-cols-3 divide-x divide-(--border-subtle) py-2.5 text-left">
              <div className="pr-2.5">
                <div className="text-[10.5px] text-(--text-muted)">Khổ vải</div>
                <div className="mt-0.5 num-tech text-xs font-semibold text-(--text-primary)">
                  {inputSummary ? `${inputSummary.W} mm` : '—'}
                </div>
              </div>
              <div className="px-2.5">
                <div className="text-[10.5px] text-(--text-muted)">
                  {mode === 'cutting_plan' ? 'Tổng đơn hàng' : 'Chế độ tỷ lệ'}
                </div>
                <div
                  className={`mt-0.5 truncate text-xs font-semibold text-(--text-primary) ${
                    mode === 'cutting_plan' ? 'num-tech' : ''
                  }`}
                >
                  {mode === 'cutting_plan'
                    ? inputSummary
                      ? `${inputSummary.total_order} SP (${inputSummary.active_sizes.length} cỡ)`
                      : '—'
                    : singleModeLabel || 'Tự gợi ý'}
                </div>
              </div>
              <div className="pl-2.5">
                <div className="text-[10.5px] text-(--text-muted)">Dài bàn cắt</div>
                <div className="mt-0.5 num-tech text-xs font-semibold text-(--text-primary)">
                  {tableLabel}
                </div>
              </div>
            </div>

            <div className="border-t border-(--border-subtle) pt-2 text-[11.5px] leading-relaxed text-(--text-secondary)">
              <span>{DIRECTION_SHORT_LABEL[directionMode]}</span>
              {minGapMm > 0 && (
                <span className="num-tech text-(--text-primary)"> · KC ≥ {minGapMm} mm</span>
              )}
              <span>
                . Thiết lập thông số ở bảng bên trái rồi nhấn{' '}
                <strong className="font-semibold text-(--text-primary)">
                  {mode === 'cutting_plan' ? 'Chạy tối ưu kế hoạch cắt' : 'Giác sơ đồ đơn'}
                </strong>
                .
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Docked Bottom CAD Status Bar (28px, disabled standby state — prevents layout shift) */}
      <div className="flex h-7 shrink-0 items-center justify-between gap-2 border-t border-(--border-subtle) bg-(--bg-surface) px-3 select-none">
        <span className="truncate num-tech text-[11px] text-(--text-muted)">
          Gốc (0, 0) mm · Trục X dọc cây vải · Trục Y ngang khổ ({W} mm)
        </span>

        <div className="flex shrink-0 items-center gap-1 text-(--text-disabled)">
          <span className="flex h-5 w-5 items-center justify-center">
            <Minus className="h-3 w-3" />
          </span>
          <span className="px-1 num-tech text-[11px]">100%</span>
          <span className="flex h-5 w-5 items-center justify-center">
            <Plus className="h-3 w-3" />
          </span>
          <span className="mx-1 h-3 w-px bg-(--border-subtle)" />
          <span className="inline-flex items-center gap-1 px-1.5 text-[11px]">
            <Maximize2 className="h-3 w-3" />
            <span>Vừa khung</span>
          </span>
          <span className="mx-1 h-3 w-px bg-(--border-subtle)" />
          <span className="inline-flex items-center gap-1 px-1.5 text-[11px]">
            <Tag className="h-3 w-3" />
            <span>Nhãn</span>
          </span>
          <span className="mx-1 h-3 w-px bg-(--border-subtle)" />
          <span className="inline-flex items-center gap-1 px-1.5 text-[11px]">
            <Download className="h-3 w-3" />
            <span>SVG</span>
          </span>
        </div>
      </div>
    </div>
  );
}
