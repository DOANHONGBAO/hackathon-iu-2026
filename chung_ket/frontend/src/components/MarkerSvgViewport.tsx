import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ClipboardCheck,
  Download,
  Loader2,
  Lock,
  Maximize2,
  Minus,
  Plus,
  RefreshCw,
  RotateCcw,
  RotateCw,
  Ruler,
  Tag,
  Trash2,
  Unlock,
  X,
} from 'lucide-react';
import { triggerFileDownload } from '../api';
import type { DirectionMode, MarkerDetail, MarkerValidationResult, UIPlacement } from '../types';

export const SIZE_COLORS: Record<string, { fill: string; stroke: string }> = {
  XXS: { fill: '#F3E8FF', stroke: '#7E22CE' },
  XS: { fill: '#E0F2FE', stroke: '#0284C7' },
  S: { fill: '#DBEAFE', stroke: '#2563EB' },
  M: { fill: '#CCFBF1', stroke: '#0D9488' },
  L: { fill: '#FEF3C7', stroke: '#D97706' },
  XL: { fill: '#FFE4E6', stroke: '#E11D48' },
  XXL: { fill: '#E2E8F0', stroke: '#475569' },
  '2XL': { fill: '#E2E8F0', stroke: '#475569' },
  '3XL': { fill: '#FCE7F3', stroke: '#9D174D' },
};

const DYNAMIC_SIZE_PALETTE: { fill: string; stroke: string }[] = [
  { fill: '#DBEAFE', stroke: '#1D4ED8' },
  { fill: '#CCFBF1', stroke: '#0F766E' },
  { fill: '#FEF3C7', stroke: '#B45309' },
  { fill: '#FFE4E6', stroke: '#BE123C' },
  { fill: '#EDE9FE', stroke: '#6D28D9' },
  { fill: '#DCFCE7', stroke: '#15803D' },
  { fill: '#FFEDD5', stroke: '#C2410C' },
  { fill: '#E0F2FE', stroke: '#0369A1' },
  { fill: '#FCE7F3', stroke: '#9D174D' },
  { fill: '#ECFCCB', stroke: '#4D7C0F' },
  { fill: '#E0E7FF', stroke: '#4338CA' },
  { fill: '#FEF9C3', stroke: '#A16207' },
  { fill: '#CFFAFE', stroke: '#0E7490' },
  { fill: '#FAE8FF', stroke: '#A21CAF' },
  { fill: '#FEE2E2', stroke: '#B91C1C' },
  { fill: '#F1F5F9', stroke: '#334155' },
];

function getSizeColor(sz: string, sizeIndexMap?: Map<string, number>) {
  const up = sz.trim().toUpperCase();
  if (SIZE_COLORS[up]) return SIZE_COLORS[up];
  if (sizeIndexMap && sizeIndexMap.has(sz)) {
    return DYNAMIC_SIZE_PALETTE[sizeIndexMap.get(sz)! % DYNAMIC_SIZE_PALETTE.length];
  }
  let h = 0;
  for (let i = 0; i < sz.length; i++) {
    h = (h * 31 + sz.charCodeAt(i)) >>> 0;
  }
  return DYNAMIC_SIZE_PALETTE[h % DYNAMIC_SIZE_PALETTE.length];
}

function escapeXml(str: string): string {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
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

function resolveLockedPieceAngle(
  pieceAngles: Record<string, number> | undefined,
  size: string,
  pieceId: string
): number | null {
  if (!pieceAngles) return null;
  for (const key of [`${size}:${pieceId}`, `${pieceId}:${size}`, pieceId]) {
    const val = pieceAngles[key];
    if (val === 0 || val === 180) return val;
  }
  return null;
}

type LabelMode = 'auto' | 'on' | 'off';

interface MarkerSvgViewportProps {
  W: number;
  maxTableLength: number | null;
  directionMode: DirectionMode;
  minGapMm?: number;
  pieceAngles?: Record<string, number>;
  allSizes?: string[];
  placements: UIPlacement[];
  deletedPieces: UIPlacement[];
  validation: MarkerValidationResult | null;
  validating: boolean;
  renesting: boolean;
  activeMarker?: MarkerDetail;
  exportLabel?: string;
  fitResetKey?: string | number;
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
  minX: number;
  minY: number;
}

export function MarkerSvgViewport({
  W,
  maxTableLength,
  directionMode,
  minGapMm = 0,
  pieceAngles,
  allSizes,
  placements,
  deletedPieces,
  validation,
  validating,
  renesting,
  activeMarker,
  exportLabel,
  fitResetKey,
  onChangePlacements,
  onDeletePiece,
  onRestoreDeleted,
  onRenestUnlocked,
}: MarkerSvgViewportProps) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const [vp, setVp] = useState({ width: 980, height: 460 });
  const [zoom, setZoom] = useState(1.0);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null);
  const [labelMode, setLabelMode] = useState<LabelMode>('auto');
  const [hoverTip, setHoverTip] = useState<HoverTip | null>(null);
  const [cursorMm, setCursorMm] = useState<{ x: number; y: number } | null>(null);
  const [inspectorOpen, setInspectorOpen] = useState(false);

  const placementsRef = useRef(placements);
  placementsRef.current = placements;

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

  const markerLengthMm = useMemo(() => {
    let mx = 0;
    for (const pl of placements) {
      for (const [x] of pl.vertices) {
        if (x > mx) mx = x;
      }
    }
    return Math.max(mx, 800);
  }, [placements]);

  // Only expand the sheet and show the red table-length guide when the limit is close to
  // or tighter than the marker length (so an 8 m default table does not shrink a 1.7 m marker).
  const showTableLimitLine =
    maxTableLength !== null && maxTableLength > 0 && maxTableLength <= markerLengthMm * 1.35;

  const sheetL = useMemo(
    () => (showTableLimitLine && maxTableLength ? Math.max(markerLengthMm, maxTableLength) : markerLengthMm),
    [markerLengthMm, maxTableLength, showTableLimitLine]
  );

  const fitBox = useMemo(() => {
    const padL = Math.max(220, sheetL * 0.045);
    const padR = Math.max(120, sheetL * 0.032);
    const padT = Math.max(195, W * 0.145);
    const padB = Math.max(145, W * 0.105);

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

  const markerKeyRef = useRef('');
  useEffect(() => {
    const mid = activeMarker?.marker_id ?? placements[0]?.marker_id ?? 0;
    const key = `${fitResetKey ?? ''}:${exportLabel ?? ''}:${mid}:${W}`;
    if (markerKeyRef.current !== key) {
      markerKeyRef.current = key;
      setZoom(1.0);
      setPan({ x: 0, y: 0 });
      setSelectedIdx(null);
      setHoverTip(null);
    }
  }, [fitResetKey, activeMarker?.marker_id, placements, W, exportLabel]);

  useEffect(() => {
    if (!inspectorOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setInspectorOpen(false);
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [inspectorOpen]);

  useEffect(() => {
    if (selectedIdx !== null && selectedIdx >= placements.length) {
      setSelectedIdx(null);
    }
  }, [selectedIdx, placements.length]);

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

  const clearanceIndices = useMemo(() => {
    const s = new Set<number>();
    for (const cv of validation?.clearance_violations ?? []) {
      if (!overlapIndices.has(cv.idx_1)) s.add(cv.idx_1);
      if (!overlapIndices.has(cv.idx_2)) s.add(cv.idx_2);
    }
    return s;
  }, [validation, overlapIndices]);

  const incompleteSetIds = useMemo(() => {
    const s = new Set<number>();
    for (const inc of validation?.incomplete_sets ?? []) {
      s.add(inc.set_id);
    }
    return s;
  }, [validation]);

  const sizesPresent = useMemo(() => {
    const present = new Set(placements.map((p) => p.size));
    if (allSizes && allSizes.length > 0) {
      const ordered = allSizes.filter((s) => present.has(s));
      for (const s of present) {
        if (!ordered.includes(s)) ordered.push(s);
      }
      return ordered;
    }
    return Array.from(present);
  }, [placements, allSizes]);

  const sizeIndexMap = useMemo(() => {
    const map = new Map<string, number>();
    const list = allSizes && allSizes.length > 0 ? allSizes : sizesPresent;
    list.forEach((s, i) => map.set(s, i));
    sizesPresent.forEach((s) => {
      if (!map.has(s)) map.set(s, map.size);
    });
    return map;
  }, [allSizes, sizesPresent]);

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

  const selectedPiece = selectedIdx !== null ? placements[selectedIdx] ?? null : null;
  const selectedStats = selectedIdx !== null ? pieceGeom[selectedIdx]?.st ?? null : null;
  const lockedCount = placements.filter((p) => p.locked).length;

  const selectedPieceAngleLock = useMemo(() => {
    if (!selectedPiece || directionMode !== 'free_180') return null;
    return resolveLockedPieceAngle(pieceAngles, selectedPiece.size, selectedPiece.piece_id);
  }, [selectedPiece, directionMode, pieceAngles]);

  const selectedSetHasLocked = useMemo(() => {
    if (!selectedPiece || directionMode !== 'per_set_one_way') return false;
    return placements.some((p) => p.set_id === selectedPiece.set_id && p.locked);
  }, [selectedPiece, directionMode, placements]);

  const canRotateSelected = Boolean(
    selectedPiece &&
      directionMode !== 'all_one_way' &&
      selectedPieceAngleLock === null &&
      !selectedPiece.locked &&
      !selectedSetHasLocked
  );

  const toggleLockSelected = useCallback(() => {
    if (selectedIdx === null) return;
    const next = placementsRef.current.map((p, i) =>
      i === selectedIdx ? { ...p, locked: !p.locked } : p
    );
    onChangePlacements(next, false);
  }, [selectedIdx, onChangePlacements]);

  const unlockAllPieces = useCallback(() => {
    const next = placementsRef.current.map((p) => (p.locked ? { ...p, locked: false } : p));
    onChangePlacements(next, false);
  }, [onChangePlacements]);

  const rotateSelected180 = useCallback(() => {
    if (selectedIdx === null || directionMode === 'all_one_way') return;
    const cur = placementsRef.current;
    const target = cur[selectedIdx];
    if (!target || target.locked) return;
    if (
      directionMode === 'per_set_one_way' &&
      cur.some((p) => p.set_id === target.set_id && p.locked)
    ) {
      return;
    }
    if (directionMode === 'free_180') {
      const fixed = resolveLockedPieceAngle(pieceAngles, target.size, target.piece_id);
      if (fixed !== null) return;
    }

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
        ? cur.map((p) => (p.set_id === target.set_id ? flipPiece(p) : p))
        : cur.map((p, i) => (i === selectedIdx ? flipPiece(p) : p));
    onChangePlacements(next, true);
  }, [selectedIdx, directionMode, pieceAngles, onChangePlacements]);

  // Keyboard precision editing: Arrow keys nudge 1mm (Shift = 10mm), R = rotate 180°, L = lock, Esc = clear
  const nudgeTimerRef = useRef<number | null>(null);
  useEffect(() => {
    if (selectedIdx === null) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      const target = placementsRef.current[selectedIdx];
      if (!target) return;

      if (e.key === 'Escape') {
        setSelectedIdx(null);
        return;
      }
      if (e.key === 'l' || e.key === 'L') {
        e.preventDefault();
        toggleLockSelected();
        return;
      }
      if (e.key === 'r' || e.key === 'R') {
        e.preventDefault();
        rotateSelected180();
        return;
      }
      if (target.locked) return;

      const step = e.shiftKey ? 10 : 1;
      let dx = 0;
      let dy = 0;
      if (e.key === 'ArrowLeft') dx = -step;
      else if (e.key === 'ArrowRight') dx = step;
      else if (e.key === 'ArrowUp') dy = step;
      else if (e.key === 'ArrowDown') dy = -step;
      else return;

      e.preventDefault();
      const moved: [number, number][] = target.vertices.map(([x, y]) => [
        round6(x + dx),
        round6(y + dy),
      ]);
      const next = placementsRef.current.map((p, i) =>
        i === selectedIdx ? { ...p, vertices: moved } : p
      );
      onChangePlacements(next, false);
      if (nudgeTimerRef.current !== null) window.clearTimeout(nudgeTimerRef.current);
      nudgeTimerRef.current = window.setTimeout(() => {
        onChangePlacements(placementsRef.current, true);
      }, 220);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      if (nudgeTimerRef.current !== null) window.clearTimeout(nudgeTimerRef.current);
    };
  }, [selectedIdx, toggleLockSelected, rotateSelected180, onChangePlacements]);

  const handleDownloadSvg = () => {
    const padL = 160;
    const padR = 90;
    const padT = 95;
    const padB = 120;
    const L = Math.max(markerLengthMm, 100);
    const totalW = L + padL + padR;
    const totalH = W + padT + padB;
    const fx = (x: number) => (padL + x).toFixed(2);
    const fy = (y: number) => (padT + (W - y)).toFixed(2);

    const polys = placements
      .map((pl, idx) => {
        const col = getSizeColor(pl.size, sizeIndexMap);
        const st = pieceGeom[idx].st;
        const pts = pl.vertices.map(([x, y]) => `${fx(x)},${fy(y)}`).join(' ');
        const arrow = pl.angle_deg === 180 ? '←' : '→';
        let labelEl = '';
        if (Math.min(st.bw, st.bh) >= 65) {
          const fs = Math.max(16, Math.min(30, Math.min(st.bw, st.bh) * 0.22)).toFixed(1);
          const safeLbl = escapeXml(`${pl.size}-${pl.set_id}-${pl.piece_id} ${arrow}`);
          labelEl = `<text x="${fx(st.cx)}" y="${fy(st.cy)}" text-anchor="middle" dominant-baseline="central" font-family="monospace" font-size="${fs}" font-weight="600" fill="#0F172A">${safeLbl}</text>`;
        } else if (Math.min(st.bw, st.bh) >= 22) {
          const fs = Math.max(12, Math.min(24, Math.min(st.bw, st.bh) * 0.5)).toFixed(1);
          labelEl = `<text x="${fx(st.cx)}" y="${fy(st.cy)}" text-anchor="middle" dominant-baseline="central" font-family="monospace" font-size="${fs}" font-weight="700" fill="${col.stroke}">${arrow}</text>`;
        }
        return `<polygon points="${pts}" fill="${col.fill}" stroke="${col.stroke}" stroke-width="2.5" stroke-linejoin="round"/>${labelEl}`;
      })
      .join('\n  ');

    const title = escapeXml(
      activeMarker
        ? `Sơ đồ #${activeMarker.marker_id} · Dài ${(markerLengthMm / 1000).toFixed(3)} m · Hiệu suất ${activeMarker.efficiency_pct.toFixed(2)}%${minGapMm > 0 ? ` · KC ≥ ${minGapMm}mm` : ''}`
        : `Sơ đồ giác · Dài ${(markerLengthMm / 1000).toFixed(3)} m${minGapMm > 0 ? ` · KC ≥ ${minGapMm}mm` : ''}`
    );

    const svgStr = `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${totalW.toFixed(1)} ${totalH.toFixed(1)}">
  <rect x="0" y="0" width="${totalW.toFixed(1)}" height="${totalH.toFixed(1)}" fill="#FAFAFA"/>
  <rect x="${padL}" y="${padT}" width="${L.toFixed(2)}" height="${W.toFixed(2)}" fill="#FFFFFF" stroke="#0F172A" stroke-width="3.5"/>
  <text x="${padL}" y="${padT - 26}" font-family="sans-serif" font-size="36" font-weight="700" fill="#0F172A">${title}</text>
  <text x="${padL - 16}" y="${padT + W + 4}" text-anchor="end" font-family="monospace" font-size="30" fill="#64748B">0</text>
  <text x="${padL - 16}" y="${padT + 10}" text-anchor="end" font-family="monospace" font-size="30" fill="#64748B">${W}</text>
  <text x="${padL + L}" y="${padT + W + 48}" text-anchor="end" font-family="monospace" font-size="30" fill="#059669">L = ${(markerLengthMm / 1000).toFixed(3)} m</text>
  ${polys}
</svg>`;
    const fname = exportLabel
      ? `${exportLabel}_marker_${activeMarker?.marker_id ?? 1}.svg`
      : `marker_${activeMarker?.marker_id ?? 1}.svg`;
    triggerFileDownload(svgStr, fname, 'image/svg+xml;charset=utf-8');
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

  const stroke1 = 1 / Math.max(pxPerMm, 0.01);
  const rulerFontMm = 10.5 / Math.max(pxPerMm, 0.01);
  const maxLabelAnchorLeft = maxTableLength !== null && maxTableLength * pxPerMm >= 95;
  const maxLabelNearMarkerEnd =
    showTableLimitLine &&
    maxTableLength !== null &&
    Math.abs(maxTableLength - markerLengthMm) * pxPerMm < 120;

  const cycleLabelMode = () => {
    setLabelMode((m) => (m === 'auto' ? 'on' : m === 'on' ? 'off' : 'auto'));
  };

  const setStatusList = validation?.set_status ?? [];
  const completeSetsCount = setStatusList.filter((s) => s.complete).length;
  const incompleteSetsCount = validation?.incomplete_sets?.length ?? 0;
  const clearanceViolCount = validation?.clearance_violations?.length ?? 0;
  const effectiveMinGap = validation?.min_gap_mm ?? minGapMm;
  const actualMinGap = validation?.min_actual_gap_mm ?? activeMarker?.min_actual_gap_mm ?? null;

  return (
    <div className="flex flex-1 min-h-0 flex-col bg-(--bg-canvas)">
      {/* Compact Integrated Canvas Header Bar (36px) */}
      <div className="relative flex h-9 shrink-0 items-center justify-between gap-2 border-b border-(--border-subtle) bg-(--bg-surface) px-3.5">
        {/* Left: Active Marker Indicator + Adaptive Size Color Legend */}
        <div className="flex min-w-0 flex-1 items-center gap-2.5 overflow-x-auto">
          {activeMarker && (
            <>
              <div className="flex shrink-0 items-center gap-2">
                <span className="rounded border border-(--border-default) bg-(--bg-subtle) px-2 py-0.5 text-[12px] font-semibold text-(--text-primary) shadow-[inset_2px_0_0_var(--accent)] whitespace-nowrap">
                  Sơ đồ #{activeMarker.marker_id}
                </span>
                <span
                  title={Object.entries(activeMarker.ratio)
                    .filter(([, v]) => v > 0)
                    .map(([k, v]) => `${k}:${v}`)
                    .join(' · ')}
                  className="max-w-[220px] truncate num-tech text-xs font-medium text-(--text-secondary)"
                >
                  {Object.entries(activeMarker.ratio)
                    .filter(([, v]) => v > 0)
                    .map(([k, v]) => `${k}:${v}`)
                    .join(' ')}
                </span>
              </div>
              <div className="h-4 w-px shrink-0 bg-(--border-subtle)" />
            </>
          )}

          {/* Adaptive Size Color Legend */}
          <div className="flex shrink-0 items-center gap-2 text-[11px]">
            {sizesPresent.map((sz) => {
              const c = getSizeColor(sz, sizeIndexMap);
              return (
                <span
                  key={sz}
                  className="inline-flex shrink-0 items-center gap-1 num-tech font-semibold text-(--text-secondary) whitespace-nowrap"
                >
                  <span
                    className="h-2.5 w-2.5 shrink-0 rounded-[2px] border"
                    style={{ backgroundColor: c.fill, borderColor: c.stroke }}
                  />
                  {sz}
                </span>
              );
            })}
            <span className="hidden min-[1440px]:inline shrink-0 num-tech text-[10.5px] text-(--text-muted) whitespace-nowrap">
              → 0° · ← 180°
            </span>
          </div>
        </div>

        {/* Right: Set-Completeness Pill + Clearance Pill + Locks + Restore + Hairline Re-nest */}
        <div className="flex shrink-0 items-center gap-1.5">
          {validation && (
            <button
              type="button"
              aria-expanded={inspectorOpen}
              onClick={() => setInspectorOpen((v) => !v)}
              title="Kiểm tra đủ bộ & chi tiết kiểm định sơ đồ"
              className={`inline-flex h-6 items-center gap-1 rounded border px-2 text-[11px] font-medium whitespace-nowrap cursor-pointer transition-colors ${
                incompleteSetsCount > 0
                  ? 'border-(--status-err-bd) bg-(--status-err-bg) text-(--status-err) hover:bg-[#FEE2E2]'
                  : 'border-(--border-default) bg-(--bg-subtle) text-(--text-secondary) hover:border-(--border-strong) hover:bg-(--bg-hover) hover:text-(--text-primary)'
              }`}
            >
              <ClipboardCheck className="h-3 w-3 shrink-0" />
              <span className="num-tech">
                {incompleteSetsCount > 0
                  ? `Thiếu bộ (${incompleteSetsCount})`
                  : setStatusList.length > 0
                  ? `Đủ bộ (${completeSetsCount}/${setStatusList.length})`
                  : `Đủ bộ (${validation.total_sets})`}
              </span>
            </button>
          )}

          {effectiveMinGap > 0 && validation && (
            <button
              type="button"
              onClick={() => setInspectorOpen((v) => !v)}
              title={`Ngưỡng khoảng cách tối thiểu >= ${effectiveMinGap} mm${
                actualMinGap !== null ? ` · Thực tế nhỏ nhất: ${actualMinGap.toFixed(3)} mm` : ''
              }`}
              className={`hidden sm:inline-flex h-6 items-center gap-1 rounded border px-2 num-tech text-[10.5px] font-semibold whitespace-nowrap cursor-pointer ${
                clearanceViolCount > 0 || (validation.overlaps?.length ?? 0) > 0
                  ? 'border-(--status-warn-bd) bg-(--status-warn-bg) text-(--status-warn)'
                  : 'border-(--status-ok-bd) bg-(--status-ok-bg) text-(--status-ok)'
              }`}
            >
              <Ruler className="h-3 w-3 shrink-0" />
              <span>
                {clearanceViolCount > 0
                  ? `KC < ${effectiveMinGap}mm (${clearanceViolCount})`
                  : actualMinGap !== null
                  ? `KC ${actualMinGap.toFixed(2)}≥${effectiveMinGap}mm`
                  : `KC ≥ ${effectiveMinGap}mm`}
              </span>
            </button>
          )}

          {validating && <Loader2 className="h-3.5 w-3.5 animate-spin text-(--text-muted)" />}

          {lockedCount > 0 && (
            <div className="inline-flex h-6 items-center overflow-hidden rounded border border-(--selected-chip-bd) bg-(--selected-chip-bg) text-[10.5px] font-semibold text-(--text-primary)">
              <span className="inline-flex items-center gap-1 px-1.5 num-tech">
                <Lock className="h-2.5 w-2.5" />
                {lockedCount}
              </span>
              <button
                type="button"
                onClick={unlockAllPieces}
                title="Mở khóa tất cả chi tiết"
                className="border-l border-(--selected-chip-bd) px-1.5 py-0.5 text-[10.5px] font-medium text-(--text-secondary) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer"
              >
                Mở hết
              </button>
            </div>
          )}

          {deletedPieces.length > 0 && (
            <button
              type="button"
              onClick={onRestoreDeleted}
              className="inline-flex h-6 items-center gap-1 rounded border border-(--status-warn-bd) bg-(--status-warn-bg) px-2 text-[11px] font-medium text-(--status-warn) hover:bg-[#FEF3C7] cursor-pointer whitespace-nowrap"
            >
              <RotateCcw className="h-3 w-3" />
              <span className="num-tech">Khôi phục ({deletedPieces.length})</span>
            </button>
          )}

          <button
            type="button"
            disabled={renesting || placements.length === 0}
            onClick={onRenestUnlocked}
            title="Giữ nguyên các chi tiết đang khóa và tự động giác tối ưu lại phần còn lại"
            className="inline-flex h-6 items-center gap-1 rounded border border-(--border-default) bg-(--bg-surface) px-2.5 text-[11px] font-medium text-(--text-primary) hover:border-(--border-strong) hover:bg-(--bg-hover) disabled:opacity-40 transition-colors cursor-pointer whitespace-nowrap"
          >
            {renesting ? (
              <Loader2 className="h-3 w-3 animate-spin text-(--accent)" />
            ) : (
              <RefreshCw className="h-3 w-3 text-(--text-secondary)" />
            )}
            <span>
              <span className="hidden min-[1440px]:inline">Tự động </span>
              Giác lại phần còn lại
            </span>
          </button>
        </div>

        {/* Structured Set Completeness & Validation Inspector Popover */}
        {inspectorOpen && validation && (
          <div className="absolute right-3 top-9 z-40 w-[390px] max-w-[calc(100vw-24px)] rounded-md border border-(--border-default) bg-(--bg-surface) shadow-lg overflow-hidden">
            <div className="flex items-center justify-between border-b border-(--border-subtle) bg-(--bg-subtle) px-3 py-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-(--text-primary)">
                <ClipboardCheck className="h-3.5 w-3.5 text-(--text-secondary)" />
                <span>Kiểm tra đủ bộ &amp; Kiểm định sơ đồ</span>
              </div>
              <button
                type="button"
                onClick={() => setInspectorOpen(false)}
                aria-label="Đóng"
                className="rounded p-0.5 text-(--text-muted) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="max-h-80 overflow-y-auto p-3 space-y-3 text-xs">
              {/* Clearance Summary */}
              <div className="flex items-center justify-between rounded border border-(--border-subtle) bg-(--bg-subtle) px-2.5 py-1.5 num-tech text-[11px]">
                <span className="font-sans text-(--text-secondary)">Khoảng cách giữa các chi tiết:</span>
                <span
                  className={`font-semibold ${
                    clearanceViolCount > 0 ? 'text-(--status-err)' : 'text-(--status-ok)'
                  }`}
                >
                  {actualMinGap !== null ? `${actualMinGap.toFixed(3)} mm` : '—'}
                  {effectiveMinGap > 0 ? ` (≥ ${effectiveMinGap} mm)` : ' (chạm biên OK)'}
                </span>
              </div>

              {/* Per-Set Completeness Table */}
              <div>
                <div className="mb-1 flex items-center justify-between text-[11px] font-medium text-(--text-secondary)">
                  <span className="num-tech">Trạng thái đủ bộ ({setStatusList.length} bộ)</span>
                  {incompleteSetsCount > 0 ? (
                    <span className="font-semibold text-(--status-err)">Thiếu {incompleteSetsCount} bộ</span>
                  ) : (
                    <span className="font-semibold text-(--status-ok)">Đủ 100%</span>
                  )}
                </div>
                {setStatusList.length > 0 ? (
                  <div className="divide-y divide-(--border-subtle) rounded border border-(--border-subtle) overflow-hidden">
                    {setStatusList.map((st) => (
                      <div
                        key={st.set_id}
                        className={`flex items-start justify-between gap-2 px-2.5 py-1.5 text-[11px] ${
                          st.complete ? 'bg-(--bg-surface)' : 'bg-(--status-err-bg)'
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="num-tech font-semibold text-(--text-primary)">
                            Bộ #{st.set_id} · Cỡ {st.size}
                          </div>
                          {!st.complete && (
                            <div className="mt-0.5 text-[10.5px] text-(--status-err)">
                              {st.missing.length > 0 && `Thiếu: ${st.missing.join(', ')}`}
                              {st.missing.length > 0 && st.extra.length > 0 && ' · '}
                              {st.extra.length > 0 && `Thừa: ${st.extra.join(', ')}`}
                            </div>
                          )}
                        </div>
                        <span
                          className={`shrink-0 rounded px-1.5 py-0.5 num-tech text-[10.5px] font-semibold ${
                            st.complete
                              ? 'bg-(--status-ok-bg) text-(--status-ok)'
                              : 'bg-[#FEE2E2] text-(--status-err)'
                          }`}
                        >
                          {st.placed_pieces}/{st.required_pieces} {st.complete ? '✓' : '✗'}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-[11px] text-(--text-muted)">Chưa có dữ liệu bộ trên sơ đồ.</div>
                )}
              </div>

              {/* All Validation Errors */}
              {validation.errors.length > 0 && (
                <div>
                  <div className="mb-1 text-[11px] font-semibold text-(--status-err)">
                    Chi tiết lỗi ({validation.errors.length})
                  </div>
                  <ul className="space-y-1 rounded border border-(--status-err-bd) bg-(--status-err-bg) p-2 text-[11px] text-(--status-err)">
                    {validation.errors.map((err, idx) => (
                      <li key={idx} className="leading-snug">
                        • {err}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Prominent Red Alert Bar ONLY when an actual validation violation occurs */}
      {validation && !validation.valid && (
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-(--status-err-bd) bg-(--status-err-bg) px-3.5 py-1 text-xs text-(--status-err)">
          <div className="flex items-center gap-2 min-w-0">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            <span className="font-medium truncate">
              {incompleteSetsCount > 0 ? 'Báo thiếu bộ — ' : ''}
              Cảnh báo ({validation.errors.length} lỗi): {validation.errors.slice(0, 2).join(' · ')}
            </span>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => setInspectorOpen(true)}
              className="rounded border border-(--status-err-bd) bg-(--bg-surface) px-2 py-0.5 text-[11px] font-semibold text-(--status-err) hover:bg-[#FEE2E2] cursor-pointer"
            >
              Xem chi tiết ({validation.errors.length})
            </button>
            {deletedPieces.length > 0 && (
              <button
                type="button"
                onClick={onRestoreDeleted}
                className="rounded bg-(--status-err) px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-[#9B1C1C] cursor-pointer"
              >
                Khôi phục chi tiết
              </button>
            )}
          </div>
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
            setInspectorOpen(false);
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
            stroke="#374151"
            strokeWidth={1.5 * stroke1}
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
                stroke={x % majorStepX === 0 ? '#E6E8EC' : '#F2F4F7'}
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
                stroke={y % majorStepY === 0 ? '#E6E8EC' : '#F2F4F7'}
                strokeWidth={stroke1}
              />
            ))}
          </g>

          {/* Marker End Line L_max (emerald hairline guide) */}
          <g pointerEvents="none">
            <line
              x1={markerLengthMm}
              y1={-15 * stroke1}
              x2={markerLengthMm}
              y2={W + 10 * stroke1}
              stroke="#057A55"
              strokeWidth={1.3 * stroke1}
              strokeDasharray={`${5 * stroke1} ${3 * stroke1}`}
            />
            <text
              x={markerLengthMm - 3 * stroke1}
              y={-14 * stroke1}
              textAnchor="end"
              fontFamily='"IBM Plex Mono", ui-monospace, monospace'
              fontSize={rulerFontMm}
              fontWeight="600"
              fill="#057A55"
            >
              L = {(markerLengthMm / 1000).toFixed(3)}m
            </text>
          </g>

          {/* Optional Table Length Limit Line (anchored safely inside sheet; 2nd tier if close to L) */}
          {showTableLimitLine && maxTableLength !== null && maxTableLength > 0 && (
            <g pointerEvents="none">
              <line
                x1={maxTableLength}
                y1={(maxLabelNearMarkerEnd ? -26 : -15) * stroke1}
                x2={maxTableLength}
                y2={W + 12 * stroke1}
                stroke="#C81E1E"
                strokeWidth={1.4 * stroke1}
                strokeDasharray={`${6 * stroke1} ${4 * stroke1}`}
              />
              <text
                x={maxLabelAnchorLeft ? maxTableLength - 4 * stroke1 : maxTableLength + 4 * stroke1}
                y={(maxLabelNearMarkerEnd ? -28 : -14) * stroke1}
                textAnchor={maxLabelAnchorLeft ? 'end' : 'start'}
                fontFamily='"IBM Plex Mono", ui-monospace, monospace'
                fontSize={rulerFontMm}
                fontWeight="600"
                fill="#C81E1E"
              >
                Max {Number((maxTableLength / 1000).toFixed(2))}m
              </text>
            </g>
          )}

          {/* Origin (0,0) dot at bottom-left */}
          <circle cx={0} cy={W} r={3 * stroke1} fill="#111827" pointerEvents="none" />

          {/* Bottom X-axis Ruler (0..L_max in m/mm) */}
          <g pointerEvents="none">
            {xTicks.map((x) => (
              <g key={`xt-${x}`}>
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

          {/* Left Y-axis Ruler (0 at BOTTOM, W at TOP!) */}
          <g pointerEvents="none">
            {yTicks.map((y) => (
              <g key={`yt-${y}`}>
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

          {/* Placed Polygons + Smart Non-Overlapping Labels */}
          {placements.map((pl, idx) => {
            const { st, pts } = pieceGeom[idx];
            const col = getSizeColor(pl.size, sizeIndexMap);
            const isSelected = selectedIdx === idx;
            const isOverlap = overlapIndices.has(idx);
            const isClearance = clearanceIndices.has(idx);
            const isIncompleteSet = incompleteSetIds.has(pl.set_id);

            const screenW = st.bw * pxPerMm;
            const screenH = st.bh * pxPerMm;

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

            const fillColor = isOverlap ? '#FEE2E2' : isClearance ? '#FFEDD5' : col.fill;
            const strokeColor = isOverlap
              ? '#DC2626'
              : isClearance
              ? '#EA580C'
              : isSelected
              ? '#0F172A'
              : isIncompleteSet
              ? '#DC2626'
              : col.stroke;
            const strokeDash =
              isClearance || (isIncompleteSet && !isSelected)
                ? `${5 * stroke1} ${2.5 * stroke1}`
                : pl.locked && !isSelected
                ? `${4 * stroke1} ${2 * stroke1}`
                : undefined;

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
                    minX: st.minX,
                    minY: st.minY,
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
                    minX: st.minX,
                    minY: st.minY,
                  });
                }}
                onPointerLeave={() => setHoverTip(null)}
                className={pl.locked ? 'cursor-pointer' : 'cursor-move'}
              >
                <polygon
                  points={pts}
                  fill={fillColor}
                  stroke={strokeColor}
                  strokeWidth={
                    (isSelected || isOverlap || isClearance ? 2.2 : pl.locked || isIncompleteSet ? 1.8 : 1.2) *
                    stroke1
                  }
                  strokeLinejoin="round"
                  strokeDasharray={strokeDash}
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
                    fontFamily='"IBM Plex Mono", ui-monospace, monospace'
                    fontSize={fontMm}
                    fontWeight="600"
                    fill={isOverlap ? '#991B1B' : isClearance ? '#9A3412' : '#111827'}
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
                    fontFamily='"IBM Plex Mono", ui-monospace, monospace'
                    fontSize={9 / Math.max(pxPerMm, 0.01)}
                    fill={col.stroke}
                    opacity={0.85}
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
          <div className="absolute left-1/2 top-2.5 z-20 -translate-x-1/2 flex items-center gap-1 rounded-md border border-(--border-default) bg-(--bg-surface)/96 px-2 py-1 shadow-md backdrop-blur-xs">
            <span className="px-1.5 num-tech text-[11px] font-semibold text-(--text-primary) whitespace-nowrap">
              {selectedPiece.size}-{selectedPiece.set_id}-{selectedPiece.piece_id} · {selectedPiece.angle_deg}°
              {selectedStats && (
                <span className="ml-1.5 font-normal text-(--text-muted)">
                  ({selectedStats.minX.toFixed(0)}, {selectedStats.minY.toFixed(0)})
                </span>
              )}
            </span>
            <div className="h-4 w-px bg-(--border-subtle)" />

            <button
              type="button"
              disabled={!canRotateSelected}
              title={
                directionMode === 'all_one_way'
                  ? 'Chế độ Tất cả 1 chiều chỉ cho phép góc 0°'
                  : selectedPiece.locked
                  ? 'Chi tiết đang bị khóa vị trí — mở khóa (phím L) trước khi xoay'
                  : selectedSetHasLocked
                  ? 'Bộ này có chi tiết đang bị khóa vị trí — mở khóa trước khi xoay cả bộ'
                  : selectedPieceAngleLock !== null
                  ? `Chi tiết đang bị khóa cố định góc ${selectedPieceAngleLock}° ở bảng Góc từng chi tiết`
                  : directionMode === 'per_set_one_way'
                  ? 'Xoay cả bộ 180° (phím R)'
                  : 'Xoay chi tiết 0° / 180° (phím R)'
              }
              onClick={rotateSelected180}
              className="inline-flex h-6 items-center gap-1 rounded px-2 text-[11px] font-medium text-(--text-primary) hover:bg-(--bg-hover) disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer whitespace-nowrap"
            >
              <RotateCw className="h-3 w-3" />
              <span>{directionMode === 'per_set_one_way' ? 'Xoay bộ 180°' : 'Xoay 180°'}</span>
            </button>

            <button
              type="button"
              onClick={toggleLockSelected}
              title="Khóa / Mở khóa vị trí (phím L)"
              className={`inline-flex h-6 items-center gap-1 rounded border px-2 text-[11px] font-medium cursor-pointer whitespace-nowrap transition-colors ${
                selectedPiece.locked
                  ? 'border-(--selected-chip-bd) bg-(--selected-chip-bg) text-(--text-primary) font-semibold'
                  : 'border-transparent text-(--text-primary) hover:bg-(--bg-hover)'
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
              title="Xóa thử chi tiết để kiểm chứng cảnh báo thiếu bộ"
              className="inline-flex h-6 items-center gap-1 rounded px-2 text-[11px] font-medium text-(--status-err) hover:bg-(--status-err-bg) cursor-pointer whitespace-nowrap"
            >
              <Trash2 className="h-3 w-3" />
              <span>Xóa thử</span>
            </button>

            <button
              type="button"
              onClick={() => setSelectedIdx(null)}
              aria-label="Bỏ chọn"
              className="flex h-6 w-6 items-center justify-center rounded text-(--text-muted) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* Crisp Hover Tooltip */}
        {hoverTip && !dragRef.current && (
          <div
            className="pointer-events-none absolute z-30 rounded-md border border-(--border-default) bg-(--bg-surface)/96 px-2.5 py-1.5 text-[11px] shadow-md backdrop-blur-xs"
            style={{
              left: Math.min(hoverTip.screenX + 14, vp.width - 220),
              top: Math.max(8, hoverTip.screenY - 68),
            }}
          >
            <div className="flex items-center justify-between gap-3 num-tech font-semibold text-(--text-primary)">
              <span>
                {hoverTip.piece.size} · Bộ #{hoverTip.piece.set_id} · {hoverTip.piece.piece_id}
              </span>
              {hoverTip.piece.locked && (
                <span className="rounded border border-(--selected-chip-bd) bg-(--selected-chip-bg) px-1 text-[9.5px] font-semibold text-(--text-primary)">
                  Khóa
                </span>
              )}
            </div>
            <div className="mt-0.5 flex items-center gap-2.5 num-tech text-[10.5px] text-(--text-muted)">
              <span>Góc: {hoverTip.piece.angle_deg}°</span>
              <span>DT: {(hoverTip.areaMm2 / 100).toFixed(1)} cm²</span>
              <span>
                ({hoverTip.minX.toFixed(0)}, {hoverTip.minY.toFixed(0)})
              </span>
            </div>
          </div>
        )}
      </div>

      {/* Docked Bottom CAD Status Bar (28px — zero overlap with X-axis ruler) */}
      <div className="flex h-7 shrink-0 items-center justify-between gap-2 border-t border-(--border-subtle) bg-(--bg-surface) px-3 select-none">
        <div className="min-w-0 truncate text-[11px]">
          {cursorMm ? (
            <span className="num-tech font-medium text-(--text-primary)">
              X {cursorMm.x.toFixed(0)} · Y {cursorMm.y.toFixed(0)} mm
            </span>
          ) : (
            <span className="text-(--text-muted)">
              Kéo / Mũi tên di chuyển · Cuộn zoom · Click chọn (R xoay · L khóa)
            </span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-0.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.5, z / 1.25))}
            aria-label="Thu nhỏ"
            className="flex h-5 w-5 items-center justify-center rounded text-(--text-secondary) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer"
          >
            <Minus className="h-3 w-3" />
          </button>
          <button
            type="button"
            onClick={fitToView}
            title="Đặt lại tỷ lệ 100%"
            className="h-5 rounded px-1.5 num-tech text-[11px] font-medium text-(--text-primary) hover:bg-(--bg-hover) cursor-pointer"
          >
            {Math.round(zoom * 100)}%
          </button>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(18, z * 1.25))}
            aria-label="Phóng to"
            className="flex h-5 w-5 items-center justify-center rounded text-(--text-secondary) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer"
          >
            <Plus className="h-3 w-3" />
          </button>

          <div className="mx-1 h-3 w-px bg-(--border-subtle)" />

          <button
            type="button"
            onClick={fitToView}
            className="inline-flex h-5 items-center gap-1 rounded px-1.5 text-[11px] font-medium text-(--text-secondary) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer whitespace-nowrap"
          >
            <Maximize2 className="h-3 w-3" />
            <span>Vừa khung</span>
          </button>

          <div className="mx-1 h-3 w-px bg-(--border-subtle)" />

          <button
            type="button"
            onClick={cycleLabelMode}
            title="Chuyển chế độ nhãn: Tự động (ẩn nhãn nhỏ) → Bật hết → Tắt"
            className={`inline-flex h-5 items-center gap-1 rounded px-1.5 text-[11px] font-medium cursor-pointer whitespace-nowrap ${
              labelMode === 'off'
                ? 'text-(--text-muted) hover:bg-(--bg-hover) hover:text-(--text-primary)'
                : 'bg-(--bg-subtle) text-(--text-primary) hover:bg-(--bg-hover)'
            }`}
          >
            <Tag className="h-3 w-3" />
            <span>
              Nhãn: {labelMode === 'auto' ? 'Tự động' : labelMode === 'on' ? 'Bật' : 'Tắt'}
            </span>
          </button>

          <div className="mx-1 h-3 w-px bg-(--border-subtle)" />

          <button
            type="button"
            disabled={placements.length === 0}
            onClick={handleDownloadSvg}
            title="Tải hình vẽ vector SVG của sơ đồ đang xem"
            className="inline-flex h-5 items-center gap-1 rounded px-1.5 text-[11px] font-medium text-(--text-secondary) hover:bg-(--bg-hover) hover:text-(--text-primary) disabled:opacity-40 cursor-pointer whitespace-nowrap"
          >
            <Download className="h-3 w-3" />
            <span>SVG</span>
          </button>
        </div>
      </div>
    </div>
  );
}
