import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Lock,
  Maximize2,
  Minus,
  Plus,
  RefreshCw,
  RotateCcw,
  RotateCw,
  Tag,
  Trash2,
  Unlock,
  X,
} from 'lucide-react';
import type { DirectionMode, MarkerDetail, MarkerValidationResult, UIPlacement } from '../types';

export const SIZE_COLORS: Record<string, { fill: string; stroke: string }> = {
  XS: { fill: '#E0F2FE', stroke: '#0284C7' },
  S: { fill: '#DBEAFE', stroke: '#2563EB' },
  M: { fill: '#CCFBF1', stroke: '#0D9488' },
  L: { fill: '#FEF3C7', stroke: '#D97706' },
  XL: { fill: '#FFE4E6', stroke: '#E11D48' },
  XXL: { fill: '#E2E8F0', stroke: '#475569' },
};

function getSizeColor(sz: string) {
  return SIZE_COLORS[sz] ?? { fill: '#E2E8F0', stroke: '#334155' };
}

function round6(v: number): number {
  return Math.round(v * 1e6) / 1e6;
}

function polygonStats(verts: [number, number][]) {
  let minX = Infinity,
    minY = Infinity,
    maxX = -Infinity,
    maxY = -Infinity;
  let area2 = 0;
  let cx = 0;
  let cy = 0;
  const n = verts.length;
  for (let i = 0; i < n; i++) {
    const [x1, y1] = verts[i];
    const [x2, y2] = verts[(i + 1) % n];
    if (x1 < minX) minX = x1;
    if (y1 < minY) minY = y1;
    if (x1 > maxX) maxX = x1;
    if (y1 > maxY) maxY = y1;
    const cross = x1 * y2 - x2 * y1;
    area2 += cross;
    cx += (x1 + x2) * cross;
    cy += (y1 + y2) * cross;
  }
  const area = Math.abs(area2) * 0.5;
  // Use signed polygon centroid (stays inside concave bodies better than vertex avg); fallback to bbox center
  let centerX = (minX + maxX) * 0.5;
  let centerY = (minY + maxY) * 0.5;
  if (Math.abs(area2) > 1e-3) {
    const scx = cx / (3 * area2);
    const scy = cy / (3 * area2);
    if (scx >= minX && scx <= maxX && scy >= minY && scy <= maxY) {
      centerX = scx;
      centerY = scy;
    }
  }
  return {
    minX,
    minY,
    maxX,
    maxY,
    bw: Math.max(0, maxX - minX),
    bh: Math.max(0, maxY - minY),
    cx: centerX,
    cy: centerY,
    area,
  };
}

function chooseRulerStep(spanMm: number, pxPerMm: number): number {
  const targetMm = 92 / Math.max(pxPerMm, 1e-6);
  const steps = [20, 50, 100, 200, 250, 500, 1000, 2000];
  for (const s of steps) {
    if (s >= targetMm && spanMm / s <= 18) return s;
  }
  return 1000;
}

type LabelMode = 'auto' | 'on' | 'off';

interface MarkerSvgViewportProps {
  W: number;
  maxTableLength: number | null;
  directionMode: DirectionMode;
  placements: UIPlacement[];
  deletedPieces: UIPlacement[];
  validation: MarkerValidationResult | null;
  validating: boolean;
  renesting: boolean;
  // Optional active marker summary label (read-only indicator; switching happens in the Cutting Plan table below)
  activeMarker?: MarkerDetail;
  onChangePlacements: (next: UIPlacement[], runValidateNow?: boolean) => void;
  onDeletePiece: (idx: number) => void;
  onRestoreDeleted: () => void;
  onRenestUnlocked: () => void;
}

interface HoverTip {
  screenX: number;
  screenY: number;
  piece: UIPlacement;
  areaMm2: number;
}

export function MarkerSvgViewport({
  W,
  maxTableLength,
  directionMode,
  placements,
  deletedPieces,
  validation,
  validating,
  renesting,
  activeMarker,
  onChangePlacements,
  onDeletePiece,
  onRestoreDeleted,
  onRenestUnlocked,
}: MarkerSvgViewportProps) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const [vp, setVp] = useState({ width: 980, height: 460 });
  const [zoom, setZoom] = useState(1.0); // 1.0 = exact Fit-to-View (0..L_max fits 100% cleanly)
  const [pan, setPan] = useState({ x: 0, y: 0 }); // world-mm offset of viewBox center from fit center
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null);
  const [labelMode, setLabelMode] = useState<LabelMode>('auto');
  const [hoverTip, setHoverTip] = useState<HoverTip | null>(null);
  const [cursorMm, setCursorMm] = useState<{ x: number; y: number } | null>(null);

  const placementsRef = useRef(placements);
  placementsRef.current = placements;

  // Measure container size via ResizeObserver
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

  // Compute exact marker length L_max
  const markerLengthMm = useMemo(() => {
    let mx = 0;
    for (const pl of placements) {
      for (const [x] of pl.vertices) {
        if (x > mx) mx = x;
      }
    }
    return Math.max(mx, 800);
  }, [placements]);

  // Display sheet extent (fits 0..L_max and optional maxTableLength cleanly with ~5% margins + ruler space)
  const sheetL = useMemo(
    () => Math.max(markerLengthMm, maxTableLength ?? 0),
    [markerLengthMm, maxTableLength]
  );

  // Exact base fit viewBox in SVG world coordinates (Y-up mapped to sy = W - y)
  // Guarantees 0m..L_max fits 100% cleanly inside vp.width x vp.height with zero right clipping!
  const fitBox = useMemo(() => {
    const padL = Math.max(240, sheetL * 0.048);
    const padR = Math.max(150, sheetL * 0.036);
    const padT = Math.max(165, W * 0.12); // clear breathing room for L = ...m callout at all heights
    const padB = Math.max(210, W * 0.145); // room for X ruler + floating toolbar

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

    return { baseW, baseH, cx: contentCx, cy: contentCy };
  }, [sheetL, W, vp.width, vp.height]);

  // Current zoomed + panned SVG viewBox
  const vb = useMemo(() => {
    const w = fitBox.baseW / zoom;
    const h = fitBox.baseH / zoom;
    const x = fitBox.cx + pan.x - w * 0.5;
    const y = fitBox.cy + pan.y - h * 0.5;
    return { x, y, w, h };
  }, [fitBox, zoom, pan]);

  const pxPerMm = vp.width / Math.max(vb.w, 1e-6);

  const fitToView = useCallback(() => {
    setZoom(1.0);
    setPan({ x: 0, y: 0 });
  }, []);

  // Reset view smoothly when switching to a different marker or dataset
  const markerKeyRef = useRef('');
  useEffect(() => {
    const mid = placements[0]?.marker_id ?? 0;
    const key = `${mid}:${W}:${Math.round(sheetL / 200)}`;
    if (markerKeyRef.current !== key) {
      markerKeyRef.current = key;
      setZoom(1.0);
      setPan({ x: 0, y: 0 });
      setSelectedIdx(null);
      setHoverTip(null);
    }
  }, [placements, W, sheetL]);

  // Wheel zoom anchored at mouse cursor (attached to always-mounted container)
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      const fx = (e.clientX - rect.left) / Math.max(1, rect.width);
      const fy = (e.clientY - rect.top) / Math.max(1, rect.height);
      const factor = e.deltaY < 0 ? 1.2 : 1 / 1.2;

      setZoom((prevZoom) => {
        const nextZoom = Math.min(18, Math.max(0.5, prevZoom * factor));
        const oldW = fitBox.baseW / prevZoom;
        const oldH = fitBox.baseH / prevZoom;
        const newW = fitBox.baseW / nextZoom;
        const newH = fitBox.baseH / nextZoom;
        setPan((prevPan) => ({
          x: prevPan.x + (fx - 0.5) * (oldW - newW),
          y: prevPan.y + (fy - 0.5) * (oldH - newH),
        }));
        return nextZoom;
      });
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [fitBox.baseW, fitBox.baseH]);

  // Precompute piece geometry stats & SVG point strings
  const pieceGeom = useMemo(
    () =>
      placements.map((pl) => {
        const st = polygonStats(pl.vertices);
        const pts = pl.vertices.map(([x, y]) => `${x.toFixed(2)},${(W - y).toFixed(2)}`).join(' ');
        return { st, pts };
      }),
    [placements, W]
  );

  const overlapIndices = useMemo(() => {
    const s = new Set<number>();
    for (const ov of validation?.overlaps ?? []) {
      s.add(ov.idx_1);
      s.add(ov.idx_2);
    }
    return s;
  }, [validation]);

  const sizesPresent = useMemo(
    () => Array.from(new Set(placements.map((p) => p.size))),
    [placements]
  );

  // Convert client pointer position to exact world (mm, Y-up)
  const clientToWorld = (clientX: number, clientY: number) => {
    const el = wrapRef.current;
    if (!el) return { wx: 0, wy: 0, sx: 0, sy: 0 };
    const rect = el.getBoundingClientRect();
    const sx = clientX - rect.left;
    const sy = clientY - rect.top;
    const svgX = vb.x + (sx / Math.max(1, rect.width)) * vb.w;
    const svgY = vb.y + (sy / Math.max(1, rect.height)) * vb.h;
    return { wx: svgX, wy: W - svgY, sx, sy };
  };

  // Pointer drag state (synchronous ref read — zero React batching crash!)
  const dragRef = useRef<
    | null
    | { kind: 'pan'; startClientX: number; startClientY: number; origPanX: number; origPanY: number; scaleMmPerPx: number }
    | { kind: 'piece'; idx: number; startWx: number; startWy: number; origVerts: [number, number][] }
  >(null);

  const startPan = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    try {
      (e.currentTarget as Element).setPointerCapture(e.pointerId);
    } catch {
      // ignore
    }
    dragRef.current = {
      kind: 'pan',
      startClientX: e.clientX,
      startClientY: e.clientY,
      origPanX: pan.x,
      origPanY: pan.y,
      scaleMmPerPx: vb.w / Math.max(1, vp.width),
    };
  };

  const startPieceDrag = (idx: number, e: React.PointerEvent) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    setSelectedIdx(idx);
    setHoverTip(null);
    const target = placements[idx];
    if (!target || target.locked) return;
    try {
      svgRef.current?.setPointerCapture(e.pointerId);
    } catch {
      // ignore
    }
    const { wx, wy } = clientToWorld(e.clientX, e.clientY);
    dragRef.current = {
      kind: 'piece',
      idx,
      startWx: wx,
      startWy: wy,
      origVerts: target.vertices.map(([x, y]) => [x, y]),
    };
  };

  const handleSvgPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const { wx, wy } = clientToWorld(e.clientX, e.clientY);
    setCursorMm({ x: wx, y: wy });

    const dr = dragRef.current;
    if (!dr) return;

    if (dr.kind === 'pan') {
      const nx = dr.origPanX - (e.clientX - dr.startClientX) * dr.scaleMmPerPx;
      const ny = dr.origPanY - (e.clientY - dr.startClientY) * dr.scaleMmPerPx;
      setPan({ x: nx, y: ny });
    } else if (dr.kind === 'piece') {
      const dx = wx - dr.startWx;
      const dy = wy - dr.startWy;
      const moved: [number, number][] = dr.origVerts.map(([x, y]) => [
        round6(x + dx),
        round6(y + dy),
      ]);
      const next = placementsRef.current.map((p, i) =>
        i === dr.idx ? { ...p, vertices: moved } : p
      );
      onChangePlacements(next, false);
    }
  };

  const handleSvgPointerUp = (e: React.PointerEvent<SVGSVGElement>) => {
    try {
      if (e.currentTarget.hasPointerCapture(e.pointerId)) {
        e.currentTarget.releasePointerCapture(e.pointerId);
      }
    } catch {
      // ignore
    }
    const dr = dragRef.current;
    dragRef.current = null;
    if (dr && dr.kind === 'piece') {
      onChangePlacements(placementsRef.current, true);
    }
  };

  // Manual edit actions on selected piece
  const selectedPiece = selectedIdx !== null ? placements[selectedIdx] ?? null : null;
  const lockedCount = placements.filter((p) => p.locked).length;

  const toggleLockSelected = () => {
    if (selectedIdx === null) return;
    const next = placements.map((p, i) => (i === selectedIdx ? { ...p, locked: !p.locked } : p));
    onChangePlacements(next, false);
  };

  const rotateSelected180 = () => {
    if (selectedIdx === null || directionMode === 'all_one_way') return;
    const target = placements[selectedIdx];
    if (!target) return;

    const flipPiece = (pl: UIPlacement): UIPlacement => {
      const st = polygonStats(pl.vertices);
      const tx = 2 * st.cx;
      const ty = 2 * st.cy;
      return {
        ...pl,
        angle_deg: pl.angle_deg === 180 ? 0 : 180,
        vertices: pl.vertices.map(([x, y]) => [round6(tx - x), round6(ty - y)]),
      };
    };

    const next =
      directionMode === 'per_set_one_way'
        ? placements.map((p) => (p.set_id === target.set_id ? flipPiece(p) : p))
        : placements.map((p, i) => (i === selectedIdx ? flipPiece(p) : p));
    onChangePlacements(next, true);
  };

  // Grid & Ruler ticks
  const majorStepX = chooseRulerStep(sheetL, pxPerMm);
  const minorStepX = majorStepX / 2;
  const majorStepY = W >= 1000 ? 500 : 250;
  const minorStepY = majorStepY / 2;

  const xTicks: number[] = [];
  for (let x = 0; x <= sheetL + 0.1; x += majorStepX) xTicks.push(x);
  const yTicks: number[] = [];
  for (let y = 0; y <= W + 0.1; y += majorStepY) yTicks.push(y);

  // Screen-constant SVG stroke helper
  const stroke1 = 1 / Math.max(pxPerMm, 0.01);
  const rulerFontMm = 10.5 / Math.max(pxPerMm, 0.01);

  const cycleLabelMode = () => {
    setLabelMode((m) => (m === 'auto' ? 'on' : m === 'on' ? 'off' : 'auto'));
  };

  return (
    <div className="flex flex-1 min-h-0 flex-col bg-[#F4F5F7]">
      {/* Compact Integrated Canvas Header Bar (36px) */}
      <div className="flex h-9 shrink-0 items-center justify-between gap-2 border-b border-[#E4E4E7] bg-white px-3">
        {/* Left: Active Marker Indicator + Size Legend */}
        <div className="flex min-w-0 items-center gap-2.5">
          {activeMarker && (
            <>
              <div className="flex shrink-0 items-center gap-1.5 text-xs">
                <span className="font-semibold text-[#0F172A]">
                  Sơ đồ #{activeMarker.marker_id}
                </span>
                <span className="font-mono text-[11px] text-[#64748B] tabular-nums">
                  {Object.entries(activeMarker.ratio)
                    .filter(([, v]) => v > 0)
                    .map(([k, v]) => `${k}:${v}`)
                    .join(' ')}{' '}
                  · {activeMarker.length_m.toFixed(3)}m
                </span>
              </div>
              <div className="h-4 w-px shrink-0 bg-[#E4E4E7]" />
            </>
          )}

          {/* Compact Size Color Legend */}
          <div className="flex shrink-0 items-center gap-2 text-[11px]">
            {sizesPresent.map((sz) => {
              const c = getSizeColor(sz);
              return (
                <span key={sz} className="inline-flex items-center gap-1 font-mono font-semibold text-[#334155]">
                  <span
                    className="h-2.5 w-2.5 rounded-[2px] border"
                    style={{ backgroundColor: c.fill, borderColor: c.stroke }}
                  />
                  {sz}
                </span>
              );
            })}
            <span className="hidden lg:inline font-mono text-[10px] text-[#94A3B8]">
              → 0° · ← 180°
            </span>
          </div>
        </div>

        {/* Right: Unobtrusive Valid Pill + Locked Count + Restore + Re-nest */}
        <div className="flex shrink-0 items-center gap-1.5">
          {validation?.valid && (
            <span className="hidden md:inline-flex items-center gap-1 rounded border border-[#059669]/25 bg-[#ECFDF5] px-2 py-0.5 text-[11px] font-medium text-[#059669] whitespace-nowrap">
              {validating ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <CheckCircle2 className="h-3 w-3" />
              )}
              <span>
                Hợp lệ 100%
                <span className="hidden min-[1400px]:inline"> · 0 va chạm</span>
              </span>
            </span>
          )}

          {lockedCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-[#F8FAFC] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#0F172A]">
              <Lock className="h-2.5 w-2.5" />
              {lockedCount}
            </span>
          )}

          {deletedPieces.length > 0 && (
            <button
              type="button"
              onClick={onRestoreDeleted}
              className="inline-flex h-6 items-center gap-1 rounded border border-[#D97706]/40 bg-[#FFFBEB] px-2 text-[11px] font-medium text-[#B45309] hover:bg-[#FEF3C7] cursor-pointer"
            >
              <RotateCcw className="h-3 w-3" />
              <span>Khôi phục ({deletedPieces.length})</span>
            </button>
          )}

          <button
            type="button"
            disabled={renesting || placements.length === 0}
            onClick={onRenestUnlocked}
            className="inline-flex h-6 items-center gap-1 rounded bg-[#0F172A] px-2.5 text-[11px] font-medium text-white hover:bg-[#1E293B] disabled:opacity-40 transition-colors cursor-pointer"
          >
            {renesting ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <RefreshCw className="h-3 w-3" />
            )}
            <span>Tự động giác lại phần còn lại</span>
          </button>
        </div>
      </div>

      {/* Prominent Red Alert Bar ONLY when an actual validation violation occurs! */}
      {validation && !validation.valid && (
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[#DC2626]/30 bg-[#FEF2F2] px-3.5 py-1.5 text-xs text-[#DC2626]">
          <div className="flex items-center gap-2 min-w-0">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            <span className="font-medium truncate">
              Cảnh báo ({validation.errors.length} lỗi): {validation.errors.slice(0, 2).join(' · ')}
            </span>
          </div>
          {deletedPieces.length > 0 && (
            <button
              type="button"
              onClick={onRestoreDeleted}
              className="shrink-0 rounded bg-[#DC2626] px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-[#B91C1C] cursor-pointer"
            >
              Khôi phục chi tiết
            </button>
          )}
        </div>
      )}

      {/* HERO SVG Drafting Area */}
      <div ref={wrapRef} className="cad-surround relative flex-1 min-h-0 overflow-hidden select-none">
        <svg
          ref={svgRef}
          viewBox={`${vb.x} ${vb.y} ${vb.w} ${vb.h}`}
          preserveAspectRatio="xMidYMid meet"
          className="block h-full w-full cursor-grab active:cursor-grabbing"
          onPointerDown={(e) => {
            setSelectedIdx(null);
            startPan(e);
          }}
          onPointerMove={handleSvgPointerMove}
          onPointerUp={handleSvgPointerUp}
          onPointerCancel={handleSvgPointerUp}
          onPointerLeave={() => {
            setHoverTip(null);
            setCursorMm(null);
          }}
          onDoubleClick={fitToView}
        >
          <defs>
            {/* Subtle diagonal hatch pattern for locked pieces */}
            <pattern
              id="lockedHatch"
              width={18 * stroke1}
              height={18 * stroke1}
              patternUnits="userSpaceOnUse"
              patternTransform="rotate(45)"
            >
              <line
                x1="0"
                y1="0"
                x2="0"
                y2={18 * stroke1}
                stroke="#0F172A"
                strokeOpacity="0.16"
                strokeWidth={2 * stroke1}
              />
            </pattern>
            <clipPath id="fabricSheetClip">
              <rect x={0} y={0} width={sheetL} height={W} />
            </clipPath>
          </defs>

          {/* White Fabric Drafting Sheet */}
          <rect
            x={0}
            y={0}
            width={sheetL}
            height={W}
            fill="#FFFFFF"
            stroke="#334155"
            strokeWidth={1.6 * stroke1}
          />

          {/* Subtle Minor & Major CAD Hairline Grid inside Fabric */}
          <g clipPath="url(#fabricSheetClip)" pointerEvents="none">
            {Array.from(
              { length: Math.floor(sheetL / minorStepX) },
              (_, i) => (i + 1) * minorStepX
            ).map((x) => (
              <line
                key={`gx-${x}`}
                x1={x}
                y1={0}
                x2={x}
                y2={W}
                stroke={x % majorStepX === 0 ? '#E2E8F0' : '#F1F5F9'}
                strokeWidth={stroke1}
              />
            ))}
            {Array.from(
              { length: Math.floor(W / minorStepY) },
              (_, i) => (i + 1) * minorStepY
            ).map((y) => (
              <line
                key={`gy-${y}`}
                x1={0}
                y1={W - y}
                x2={sheetL}
                y2={W - y}
                stroke={y % majorStepY === 0 ? '#E2E8F0' : '#F1F5F9'}
                strokeWidth={stroke1}
              />
            ))}
          </g>

          {/* Marker End Line L_max (emerald hairline guide) */}
          <g pointerEvents="none">
            <line
              x1={markerLengthMm}
              y1={-16 * stroke1}
              x2={markerLengthMm}
              y2={W + 10 * stroke1}
              stroke="#059669"
              strokeWidth={1.3 * stroke1}
              strokeDasharray={`${5 * stroke1} ${3 * stroke1}`}
            />
            <text
              x={markerLengthMm - 2 * stroke1}
              y={-18 * stroke1}
              textAnchor="end"
              fontFamily="JetBrains Mono, ui-monospace, monospace"
              fontSize={rulerFontMm}
              fontWeight="600"
              fill="#059669"
            >
              L = {(markerLengthMm / 1000).toFixed(3)}m
            </text>
          </g>

          {/* Optional Table Length Limit Line */}
          {maxTableLength !== null && maxTableLength > 0 && (
            <g pointerEvents="none">
              <line
                x1={maxTableLength}
                y1={-16 * stroke1}
                x2={maxTableLength}
                y2={W + 14 * stroke1}
                stroke="#DC2626"
                strokeWidth={1.5 * stroke1}
                strokeDasharray={`${6 * stroke1} ${4 * stroke1}`}
              />
            </g>
          )}

          {/* Origin (0,0) dot at bottom-left */}
          <circle cx={0} cy={W} r={3 * stroke1} fill="#0F172A" pointerEvents="none" />

          {/* Bottom X-axis Ruler (0..L_max in m/mm) */}
          <g pointerEvents="none">
            {xTicks.map((x) => (
              <g key={`xt-${x}`}>
                <line
                  x1={x}
                  y1={W}
                  x2={x}
                  y2={W + 5 * stroke1}
                  stroke="#94A3B8"
                  strokeWidth={stroke1}
                />
                <text
                  x={x}
                  y={W + 17 * stroke1}
                  textAnchor="middle"
                  fontFamily="JetBrains Mono, ui-monospace, monospace"
                  fontSize={rulerFontMm}
                  fill="#64748B"
                >
                  {x === 0 ? '0' : x >= 1000 ? `${(x / 1000).toFixed(x % 1000 === 0 ? 0 : 1)}m` : `${x}`}
                </text>
              </g>
            ))}
          </g>

          {/* Left Y-axis Ruler (0 at BOTTOM, W at TOP!) */}
          <g pointerEvents="none">
            {yTicks.map((y) => (
              <g key={`yt-${y}`}>
                <line
                  x1={-5 * stroke1}
                  y1={W - y}
                  x2={0}
                  y2={W - y}
                  stroke="#94A3B8"
                  strokeWidth={stroke1}
                />
                <text
                  x={-9 * stroke1}
                  y={W - y + 3.5 * stroke1}
                  textAnchor="end"
                  fontFamily="JetBrains Mono, ui-monospace, monospace"
                  fontSize={rulerFontMm}
                  fill="#64748B"
                >
                  {y}
                </text>
              </g>
            ))}
          </g>

          {/* Placed Polygons + Smart Non-Overlapping Labels */}
          {placements.map((pl, idx) => {
            const { st, pts } = pieceGeom[idx];
            const col = getSizeColor(pl.size);
            const isSelected = selectedIdx === idx;
            const isOverlap = overlapIndices.has(idx);

            const screenW = st.bw * pxPerMm;
            const screenH = st.bh * pxPerMm;

            // Smart labeling: strictly hide inline text on small polygons in 'auto' mode so labels NEVER collide!
            const showText =
              labelMode === 'on'
                ? screenW > 24 && screenH > 11
                : labelMode === 'auto'
                ? screenW > 56 && screenH > 19
                : false;

            const showArrowOnly = !showText && labelMode !== 'off' && screenW > 22 && screenH > 13;

            const rawLabel = `${pl.size}-${pl.set_id}-${pl.piece_id}`;
            const maxChars = Math.max(4, Math.floor((screenW - 14) / 6.2));
            const displayLabel =
              rawLabel.length > maxChars ? `${rawLabel.slice(0, maxChars - 1)}…` : rawLabel;
            const arrow = pl.angle_deg === 180 ? '←' : '→';
            const fontPx = Math.min(10.5, Math.max(8, screenH * 0.34));
            const fontMm = fontPx / Math.max(pxPerMm, 0.01);

            const cxSvg = st.cx;
            const cySvg = W - st.cy;

            return (
              <g
                key={`${pl.marker_id}-${pl.set_id}-${pl.size}-${pl.piece_id}-${idx}`}
                onPointerDown={(e) => startPieceDrag(idx, e)}
                onPointerEnter={(e) => {
                  if (dragRef.current) return;
                  const rect = wrapRef.current?.getBoundingClientRect();
                  if (!rect) return;
                  setHoverTip({
                    screenX: e.clientX - rect.left,
                    screenY: e.clientY - rect.top,
                    piece: pl,
                    areaMm2: st.area,
                  });
                }}
                onPointerMove={(e) => {
                  if (dragRef.current) return;
                  const rect = wrapRef.current?.getBoundingClientRect();
                  if (!rect) return;
                  setHoverTip({
                    screenX: e.clientX - rect.left,
                    screenY: e.clientY - rect.top,
                    piece: pl,
                    areaMm2: st.area,
                  });
                }}
                onPointerLeave={() => setHoverTip(null)}
                className={pl.locked ? 'cursor-pointer' : 'cursor-move'}
              >
                <polygon
                  points={pts}
                  fill={isOverlap ? '#FEE2E2' : col.fill}
                  stroke={isOverlap ? '#DC2626' : isSelected ? '#0F172A' : col.stroke}
                  strokeWidth={(isSelected || isOverlap ? 2.2 : pl.locked ? 1.8 : 1.2) * stroke1}
                  strokeLinejoin="round"
                  strokeDasharray={pl.locked && !isSelected ? `${4 * stroke1} ${2 * stroke1}` : undefined}
                />
                {pl.locked && (
                  <polygon points={pts} fill="url(#lockedHatch)" pointerEvents="none" />
                )}

                {showText && (
                  <text
                    x={cxSvg}
                    y={cySvg}
                    textAnchor="middle"
                    dominantBaseline="central"
                    fontFamily="JetBrains Mono, ui-monospace, monospace"
                    fontSize={fontMm}
                    fontWeight="600"
                    fill={isOverlap ? '#991B1B' : '#0F172A'}
                    pointerEvents="none"
                  >
                    {pl.locked ? '▪ ' : ''}
                    {displayLabel} {arrow}
                  </text>
                )}

                {showArrowOnly && (
                  <text
                    x={cxSvg}
                    y={cySvg}
                    textAnchor="middle"
                    dominantBaseline="central"
                    fontFamily="JetBrains Mono, ui-monospace, monospace"
                    fontSize={9 / Math.max(pxPerMm, 0.01)}
                    fill={col.stroke}
                    opacity={0.8}
                    pointerEvents="none"
                  >
                    {arrow}
                  </text>
                )}
              </g>
            );
          })}
        </svg>

        {/* Contextual Floating Selection Action Pill (ONLY when a piece is selected) */}
        {selectedPiece && (
          <div className="absolute left-1/2 top-2.5 z-20 -translate-x-1/2 flex items-center gap-1 rounded-lg border border-[#CBD5E1] bg-white/95 px-2 py-1 shadow-md backdrop-blur-sm">
            <span className="px-1.5 font-mono text-[11px] font-semibold text-[#0F172A]">
              {selectedPiece.size}-{selectedPiece.set_id}-{selectedPiece.piece_id} · {selectedPiece.angle_deg}°
            </span>
            <div className="h-4 w-px bg-[#E4E4E7]" />

            <button
              type="button"
              disabled={directionMode === 'all_one_way'}
              title={
                directionMode === 'all_one_way'
                  ? 'Chế độ Tất cả 1 chiều chỉ cho phép góc 0°'
                  : directionMode === 'per_set_one_way'
                  ? 'Xoay cả bộ 180°'
                  : 'Xoay chi tiết 0° / 180°'
              }
              onClick={rotateSelected180}
              className="inline-flex h-6 items-center gap-1 rounded px-2 text-[11px] font-medium text-[#0F172A] hover:bg-[#F1F5F9] disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
            >
              <RotateCw className="h-3 w-3" />
              <span>{directionMode === 'per_set_one_way' ? 'Xoay bộ 180°' : 'Xoay 180°'}</span>
            </button>

            <button
              type="button"
              onClick={toggleLockSelected}
              className={`inline-flex h-6 items-center gap-1 rounded px-2 text-[11px] font-medium cursor-pointer ${
                selectedPiece.locked
                  ? 'bg-[#0F172A] text-white'
                  : 'text-[#0F172A] hover:bg-[#F1F5F9]'
              }`}
            >
              {selectedPiece.locked ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
              <span>{selectedPiece.locked ? 'Mở khóa' : 'Khóa'}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                const idx = selectedIdx!;
                setSelectedIdx(null);
                onDeletePiece(idx);
              }}
              className="inline-flex h-6 items-center gap-1 rounded px-2 text-[11px] font-medium text-[#DC2626] hover:bg-[#FEF2F2] cursor-pointer"
            >
              <Trash2 className="h-3 w-3" />
              <span>Xóa thử</span>
            </button>

            <button
              type="button"
              onClick={() => setSelectedIdx(null)}
              aria-label="Bỏ chọn"
              className="flex h-6 w-6 items-center justify-center rounded text-[#64748B] hover:bg-[#F1F5F9] cursor-pointer"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* Crisp Hover Tooltip (reveals full info for small pieces without inline clutter) */}
        {hoverTip && !dragRef.current && (
          <div
            className="pointer-events-none absolute z-30 rounded-md border border-[#CBD5E1] bg-white/96 px-2.5 py-1.5 text-[11px] shadow-md backdrop-blur-xs"
            style={{
              left: Math.min(hoverTip.screenX + 14, vp.width - 210),
              top: Math.max(8, hoverTip.screenY - 64),
            }}
          >
            <div className="flex items-center justify-between gap-3 font-mono font-semibold text-[#0F172A]">
              <span>
                {hoverTip.piece.size} · Bộ #{hoverTip.piece.set_id} · {hoverTip.piece.piece_id}
              </span>
              {hoverTip.piece.locked && (
                <span className="rounded bg-[#0F172A] px-1 text-[9px] text-white">KHÓA</span>
              )}
            </div>
            <div className="mt-0.5 flex items-center gap-2.5 font-mono text-[10px] text-[#64748B] tabular-nums">
              <span>Góc: {hoverTip.piece.angle_deg}°</span>
              <span>DT: {(hoverTip.areaMm2 / 100).toFixed(1)} cm²</span>
            </div>
          </div>
        )}

        {/* Subtle Bottom-Left Status Footer (compact so it never touches centered floating toolbar) */}
        <div className="pointer-events-none absolute bottom-2.5 left-3 z-10 hidden sm:flex items-center gap-2 rounded border border-[#E4E4E7] bg-white/90 px-2 py-0.5 text-[10px] text-[#64748B] backdrop-blur-xs">
          {cursorMm ? (
            <span className="font-mono font-medium text-[#0F172A] tabular-nums">
              X {cursorMm.x.toFixed(0)} · Y {cursorMm.y.toFixed(0)} mm
            </span>
          ) : (
            <span>Kéo di chuyển · Cuộn zoom · Click chọn</span>
          )}
        </div>

        {/* Sleek Floating Bottom-Center CAD Toolbar */}
        <div className="absolute bottom-2.5 left-1/2 z-20 -translate-x-1/2 flex items-center gap-1 rounded-lg border border-[#E4E4E7] bg-white/94 px-1.5 py-1 shadow-sm backdrop-blur-md">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.5, z / 1.25))}
            aria-label="Thu nhỏ"
            className="flex h-6 w-6 items-center justify-center rounded text-[#475569] hover:bg-[#F1F5F9] hover:text-[#0F172A] cursor-pointer"
          >
            <Minus className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={fitToView}
            className="h-6 rounded px-1.5 font-mono text-[11px] font-medium text-[#0F172A] tabular-nums hover:bg-[#F1F5F9] cursor-pointer"
          >
            {Math.round(zoom * 100)}%
          </button>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(18, z * 1.25))}
            aria-label="Phóng to"
            className="flex h-6 w-6 items-center justify-center rounded text-[#475569] hover:bg-[#F1F5F9] hover:text-[#0F172A] cursor-pointer"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>

          <div className="mx-0.5 h-3.5 w-px bg-[#E4E4E7]" />

          <button
            type="button"
            onClick={fitToView}
            className="inline-flex h-6 items-center gap-1 rounded px-2 text-[11px] font-medium text-[#334155] hover:bg-[#F1F5F9] hover:text-[#0F172A] cursor-pointer whitespace-nowrap"
          >
            <Maximize2 className="h-3 w-3" />
            <span>Vừa khung</span>
          </button>

          <div className="mx-0.5 h-3.5 w-px bg-[#E4E4E7]" />

          <button
            type="button"
            onClick={cycleLabelMode}
            title="Chuyển chế độ nhãn: Tự động (ẩn nhãn nhỏ) → Bật hết → Tắt"
            className={`inline-flex h-6 items-center gap-1 rounded px-2 text-[11px] font-medium cursor-pointer whitespace-nowrap ${
              labelMode === 'off'
                ? 'text-[#64748B] hover:bg-[#F1F5F9]'
                : 'bg-[#F1F5F9] text-[#0F172A]'
            }`}
          >
            <Tag className="h-3 w-3" />
            <span>
              Nhãn: {labelMode === 'auto' ? 'Tự động' : labelMode === 'on' ? 'Bật' : 'Tắt'}
            </span>
          </button>
        </div>
      </div>
    </div>
  );
}
