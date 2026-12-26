import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Download,
  Layers,
  Loader2,
  Play,
  RotateCw,
  Ruler,
  Square,
  TrendingUp,
  Upload,
  X,
  XCircle,
} from 'lucide-react';
import {
  downloadCustomReport,
  fetchDatasetDetail,
  fetchDatasets,
  fetchHealth,
  fetchPlanStatus,
  renestMarkerApi,
  runSingleMarkerApi,
  startPlanRun,
  stopPlanRun,
  triggerFileDownload,
  updateTeamConfig,
  uploadDatasetFile,
  validateCuttingPlanLive,
  validateMarkerLive,
} from './api';
import {
  BottomPlanPanel,
  HeroMetricsBar,
  PlanActionBar,
} from './components/BottomPlanPanel';
import { Header } from './components/Header';
import { MarkerSvgViewport } from './components/MarkerSvgViewport';
import type {
  CuttingPlanOption,
  DatasetMeta,
  DirectionMode,
  FinalInput,
  InputSummary,
  LiveBestSnapshot,
  MainTab,
  MarkerValidationResult,
  PieceCatalogItem,
  PlanRunResult,
  SingleMarkerResult,
  TeamConfig,
  UIPlacement,
} from './types';

const DIRECTION_TILES: { value: DirectionMode; label: string; desc: string }[] = [
  {
    value: 'all_one_way',
    label: '1 chiều',
    desc: 'Tất cả 1 chiều: mọi chi tiết cố định góc 0°',
  },
  {
    value: 'per_set_one_way',
    label: 'Theo bộ',
    desc: 'Mỗi bộ 1 chiều: mọi chi tiết trong cùng 1 bộ đồng bộ 0° hoặc 180°',
  },
  {
    value: 'free_180',
    label: 'Tự do',
    desc: 'Tự do (xoay 180°): từng chi tiết xoay tự do hoặc khóa góc 0° / 180° riêng',
  },
];

const GAP_PRESETS = [0, 1, 2, 5];
const TIME_PRESETS = [30, 60, 120, 300];

function formatDurationBadge(sec: number): string {
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  const r = Math.round(sec % 60);
  return r === 0 ? `${m} phút` : `${m}p ${r}s`;
}

function LiveSparkline({ history }: { history: { t: number; eff: number }[] }) {
  if (history.length < 2) return null;
  const w = 260;
  const h = 44;
  const pad = 4;
  const minT = history[0].t;
  const maxT = Math.max(minT + 1, history[history.length - 1].t);
  const effs = history.map((p) => p.eff);
  const minE = Math.min(...effs);
  const maxE = Math.max(minE + 0.25, Math.max(...effs));
  const pts = history
    .map((p) => {
      const x = pad + ((p.t - minT) / (maxT - minT)) * (w - pad * 2);
      const y = h - pad - ((p.eff - minE) / (maxE - minE)) * (h - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
  const delta = history[history.length - 1].eff - history[0].eff;
  return (
    <div className="flex items-center gap-3 rounded-md border border-[#E4E4E7] bg-[#F8FAFC] px-2.5 py-1.5">
      <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} className="shrink-0 overflow-visible">
        <polyline
          fill="none"
          stroke="#059669"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={pts}
        />
      </svg>
      <div className="text-right font-mono text-[11px] tabular-nums leading-tight">
        <div className="font-bold text-[#059669]">+{delta.toFixed(2)}%</div>
        <div className="text-[#64748B]">{minE.toFixed(2)}% → {history[history.length - 1].eff.toFixed(2)}%</div>
      </div>
    </div>
  );
}

export default function App() {
  const [activeTab, setActiveTab] = useState<MainTab>('cutting_plan');
  const [serverOnline, setServerOnline] = useState(true);
  const [team, setTeam] = useState<TeamConfig>({
    team_name: 'UIT.BTTN.SPaDe',
    competition: 'IT Hackathon 2026 — Vòng Chung kết',
    members: [],
  });

  // Dataset & Input state
  const [datasets, setDatasets] = useState<DatasetMeta[]>([]);
  const [dsDropdownOpen, setDsDropdownOpen] = useState(false);
  const dsDropdownRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [datasetName, setDatasetName] = useState<string>('');
  const [inputData, setInputData] = useState<FinalInput | null>(null);
  const [inputSummary, setInputSummary] = useState<InputSummary | null>(null);
  const [isCustomUpload, setIsCustomUpload] = useState(false);

  // Common config
  const [directionMode, setDirectionMode] = useState<DirectionMode>('free_180');
  const [pieceAngles, setPieceAngles] = useState<Record<string, number>>({});
  const [pieceAnglesOpen, setPieceAnglesOpen] = useState(false);
  const [maxPliesStr, setMaxPliesStr] = useState('80');
  const [maxSetsStr, setMaxSetsStr] = useState('');
  const [maxTableStr, setMaxTableStr] = useState('8');
  const [tableLenUnit, setTableLenUnit] = useState<'m' | 'mm'>('m');
  const [minGapStr, setMinGapStr] = useState('0');
  const [maxTimeStr, setMaxTimeStr] = useState('60');

  // Tab 1: Cutting Plan state
  const [planRunning, setPlanRunning] = useState(false);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [stoppingPlan, setStoppingPlan] = useState(false);
  const [planProgress, setPlanProgress] = useState({ percent: 0, message: '', elapsed: 0 });
  const [liveBest, setLiveBest] = useState<LiveBestSnapshot | null>(null);
  const [planResult, setPlanResult] = useState<PlanRunResult | null>(null);
  const [selectedPlanId, setSelectedPlanId] = useState<string | null>(null);
  const [selectedMarkerId, setSelectedMarkerId] = useState<number>(1);
  const [planError, setPlanError] = useState<string | null>(null);

  // Live Manual Editing state for Tab 1
  const [deletedByMarker, setDeletedByMarker] = useState<Record<number, UIPlacement[]>>({});
  const [liveValidation, setLiveValidation] = useState<MarkerValidationResult | null>(null);
  const [liveValidating, setLiveValidating] = useState(false);
  const [renesting, setRenesting] = useState(false);

  // Tab 2: Single Marker (Yêu cầu phụ 1.3) state
  const [singleMode, setSingleMode] = useState<'auto_suggest' | 'user_input'>('auto_suggest');
  const [singleRatio, setSingleRatio] = useState<Record<string, number>>({});
  const [singleRunning, setSingleRunning] = useState(false);
  const [singleResult, setSingleResult] = useState<SingleMarkerResult | null>(null);
  const [singleDeleted, setSingleDeleted] = useState<UIPlacement[]>([]);
  const [singleError, setSingleError] = useState<string | null>(null);
  const [singleValidating, setSingleValidating] = useState(false);
  const [singleRenesting, setSingleRenesting] = useState(false);

  // Global drag-and-drop JSON upload
  const [dragOver, setDragOver] = useState(false);
  const dragDepth = useRef(0);

  // Derive piece catalog cleanly (uses backend summary or computes locally from inputData)
  const pieceCatalog: PieceCatalogItem[] = useMemo(() => {
    if (inputSummary?.piece_catalog && inputSummary.piece_catalog.length > 0) {
      return inputSummary.piece_catalog;
    }
    if (!inputData) return [];
    const map = new Map<string, PieceCatalogItem>();
    for (const p of inputData.pieces) {
      let item = map.get(p.id);
      if (!item) {
        item = { id: p.id, sizes: [], qty_by_size: {}, max_qty: 0, avg_area_mm2: 0 };
        map.set(p.id, item);
      }
      if (!item.sizes.includes(p.size)) item.sizes.push(p.size);
      item.qty_by_size[p.size] = p.quantity;
      item.max_qty = Math.max(item.max_qty, p.quantity);
    }
    return Array.from(map.values()).sort((a, b) =>
      a.id.localeCompare(b.id, undefined, { numeric: true, sensitivity: 'base' })
    );
  }, [inputSummary, inputData]);

  // All pattern sizes available for Single Marker Tab 2 (preserve exact backend array order, avoiding JS integer-key hoisting!)
  const availableSingleSizes: string[] = useMemo(() => {
    if (!inputSummary) return [];
    const ordered = [...inputSummary.active_sizes];
    for (const s of Object.keys(inputSummary.sizes ?? {})) {
      if (!ordered.includes(s)) ordered.push(s);
    }
    return ordered;
  }, [inputSummary]);

  const activePieceAngles = useMemo(() => {
    if (directionMode !== 'free_180') return null;
    const cleaned: Record<string, number> = {};
    for (const [k, v] of Object.entries(pieceAngles)) {
      if (v === 0 || v === 180) cleaned[k] = v;
    }
    return Object.keys(cleaned).length > 0 ? cleaned : null;
  }, [directionMode, pieceAngles]);

  const lockedAngleCount = useMemo(() => Object.keys(pieceAngles).length, [pieceAngles]);

  const parseOptInt = (s: string) => {
    if (!s.trim()) return null;
    const n = Number.parseInt(s, 10);
    return Number.isFinite(n) && n >= 1 ? n : null;
  };
  const parseTableLengthMm = (s: string, unit: 'm' | 'mm') => {
    if (!s.trim()) return null;
    const n = Number.parseFloat(s);
    if (!Number.isFinite(n) || n <= 0) return null;
    return unit === 'm' ? Math.round(n * 1000) : n;
  };
  const switchTableLenUnit = (nextUnit: 'm' | 'mm') => {
    if (nextUnit === tableLenUnit) return;
    const raw = maxTableStr.trim();
    if (raw) {
      const n = Number.parseFloat(raw);
      if (Number.isFinite(n) && n > 0) {
        setMaxTableStr(
          nextUnit === 'mm' ? String(Math.round(n * 1000)) : String(Number((n / 1000).toFixed(3)))
        );
      }
    }
    setTableLenUnit(nextUnit);
  };
  const parseMinGap = (s: string) => {
    if (!s.trim()) return 0;
    const n = Number.parseFloat(s);
    if (!Number.isFinite(n) || n < 0) return 0;
    return Math.min(50, n);
  };
  const parseMaxTimeSec = (s: string) => {
    if (!s.trim()) return 60;
    const n = Number.parseFloat(s);
    if (!Number.isFinite(n)) return 60;
    return Math.max(10, Math.min(3600, Math.round(n)));
  };

  const currentMinGapMm = parseMinGap(minGapStr);
  const currentMaxTimeSec = parseMaxTimeSec(maxTimeStr);
  const currentMaxTableMm = parseTableLengthMm(maxTableStr, tableLenUnit);
  const isDefaultLimits =
    maxPliesStr.trim() === '80' &&
    maxSetsStr.trim() === '' &&
    currentMaxTableMm === 8000;

  useEffect(() => {
    if (!dsDropdownOpen) return;
    const onDoc = (e: MouseEvent) => {
      if (dsDropdownRef.current && !dsDropdownRef.current.contains(e.target as Node)) {
        setDsDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [dsDropdownOpen]);

  const initForDataset = useCallback((summary: InputSummary) => {
    setPlanResult(null);
    setSingleResult(null);
    setDeletedByMarker({});
    setSingleDeleted([]);
    setLiveValidation(null);
    setPieceAngles({});
    const initR: Record<string, number> = {};
    const allSz = Object.keys(summary.sizes ?? {});
    (allSz.length > 0 ? allSz : summary.active_sizes).forEach((s) => {
      initR[s] = summary.active_sizes.includes(s) ? 1 : 0;
    });
    setSingleRatio(initR);
  }, []);

  useEffect(() => {
    fetchHealth()
      .then((h) => {
        setServerOnline(h.status === 'ok');
        if (h.team) setTeam(h.team);
      })
      .catch(() => setServerOnline(false));

    fetchDatasets()
      .then(async (res) => {
        setDatasets(res.datasets);
        if (res.datasets.length > 0) {
          const def = res.datasets.find((d) => d.name === '228.json') ?? res.datasets[0];
          const detail = await fetchDatasetDetail(def.name);
          setDatasetName(detail.name);
          setInputData(detail.input);
          setInputSummary(detail.summary);
          setIsCustomUpload(false);
          initForDataset(detail.summary);
        }
      })
      .catch(() => {});
  }, [initForDataset]);

  const loadDatasetByName = async (name: string) => {
    setDsDropdownOpen(false);
    setPlanError(null);
    setSingleError(null);
    try {
      const detail = await fetchDatasetDetail(name);
      setDatasetName(detail.name);
      setInputData(detail.input);
      setInputSummary(detail.summary);
      setIsCustomUpload(false);
      initForDataset(detail.summary);
    } catch (err) {
      setPlanError(err instanceof Error ? err.message : 'Không tải được dữ liệu.');
    }
  };

  const handleUploadFile = useCallback(
    async (file: File) => {
      setPlanError(null);
      setSingleError(null);
      try {
        const res = await uploadDatasetFile(file);
        setDatasetName(res.name);
        setInputData(res.input);
        setInputSummary(res.summary);
        setIsCustomUpload(true);
        initForDataset(res.summary);
      } catch (err) {
        setPlanError(err instanceof Error ? err.message : 'File JSON không hợp lệ.');
      }
    },
    [initForDataset]
  );

  useEffect(() => {
    const onEnter = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes('Files')) return;
      e.preventDefault();
      dragDepth.current += 1;
      setDragOver(true);
    };
    const onOver = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes('Files')) return;
      e.preventDefault();
    };
    const onLeave = (e: DragEvent) => {
      e.preventDefault();
      dragDepth.current = Math.max(0, dragDepth.current - 1);
      if (dragDepth.current === 0) setDragOver(false);
    };
    const onDrop = (e: DragEvent) => {
      e.preventDefault();
      dragDepth.current = 0;
      setDragOver(false);
      const f = e.dataTransfer?.files?.[0];
      if (f) handleUploadFile(f);
    };
    window.addEventListener('dragenter', onEnter);
    window.addEventListener('dragover', onOver);
    window.addEventListener('dragleave', onLeave);
    window.addEventListener('drop', onDrop);
    return () => {
      window.removeEventListener('dragenter', onEnter);
      window.removeEventListener('dragover', onOver);
      window.removeEventListener('dragleave', onLeave);
      window.removeEventListener('drop', onDrop);
    };
  }, [handleUploadFile]);

  const setAngleForPiece = (pid: string, val: 'free' | 0 | 180) => {
    setPieceAngles((prev) => {
      const next = { ...prev };
      if (val === 'free') {
        delete next[pid];
      } else {
        next[pid] = val;
      }
      return next;
    });
  };

  const setAllPieceAngles = (val: 'free' | 0 | 180) => {
    if (val === 'free') {
      setPieceAngles({});
      return;
    }
    const next: Record<string, number> = {};
    for (const item of pieceCatalog) {
      next[item.id] = val;
    }
    setPieceAngles(next);
  };

  // Tab 1: Run Cutting Plan Optimization
  const handleRunCuttingPlan = async () => {
    if (!inputData) return;
    setPlanError(null);
    setPlanRunning(true);
    setStoppingPlan(false);
    setLiveBest(null);
    setPlanProgress({ percent: 5, message: 'Đang khởi tạo lập kế hoạch cắt (manh_nhat)...', elapsed: 0 });
    setDeletedByMarker({});
    setLiveValidation(null);

    try {
      const { job_id } = await startPlanRun({
        dataset_name: datasetName,
        input: isCustomUpload ? inputData : null,
        direction_mode: directionMode,
        max_plies_per_spread: parseOptInt(maxPliesStr),
        max_sets_per_marker: parseOptInt(maxSetsStr),
        max_table_length: currentMaxTableMm,
        min_gap_mm: currentMinGapMm,
        max_time_sec: currentMaxTimeSec,
        piece_angles: activePieceAngles,
      });
      setActiveJobId(job_id);

      while (true) {
        const st = await fetchPlanStatus(job_id);
        setPlanProgress({ percent: st.percent, message: st.message, elapsed: st.elapsed_sec });
        if (st.live_best) {
          setLiveBest(st.live_best);
        }
        if (st.status === 'completed' && st.result) {
          setPlanResult(st.result);
          setSelectedPlanId(st.result.recommended_plan_id);
          const recPlan =
            st.result.plans.find((p) => p.plan_id === st.result!.recommended_plan_id) ??
            st.result.plans[0];
          setSelectedMarkerId(recPlan?.marker_details[0]?.marker_id ?? 1);
          break;
        }
        if (st.status === 'failed') {
          throw new Error(st.error || 'Tối ưu kế hoạch cắt thất bại.');
        }
        await new Promise((r) => setTimeout(r, 500));
      }
    } catch (err) {
      setPlanError(err instanceof Error ? err.message : 'Lỗi chạy tối ưu.');
    } finally {
      setPlanRunning(false);
      setStoppingPlan(false);
      setActiveJobId(null);
    }
  };

  const handleStopCuttingPlan = async () => {
    if (!activeJobId || stoppingPlan) return;
    setStoppingPlan(true);
    try {
      await stopPlanRun(activeJobId);
    } catch {
      setStoppingPlan(false);
    }
  };

  const selectedPlan: CuttingPlanOption | null = useMemo(() => {
    if (!planResult) return null;
    return (
      planResult.plans.find((p) => p.plan_id === selectedPlanId) ??
      planResult.plans.find((p) => p.recommended) ??
      planResult.plans[0] ??
      null
    );
  }, [planResult, selectedPlanId]);

  const currentMarkerPlacements: UIPlacement[] = useMemo(() => {
    if (!selectedPlan) return [];
    return selectedPlan.ui_placements.filter((p) => p.marker_id === selectedMarkerId);
  }, [selectedPlan, selectedMarkerId]);

  const appliedPlanMinGap = planResult?.applied_constraints.min_gap_mm ?? 0;
  const appliedPlanPieceAngles = planResult?.applied_constraints.piece_angles;

  useEffect(() => {
    if (!inputData || !selectedPlan || currentMarkerPlacements.length === 0) {
      setLiveValidation(null);
      return;
    }
    let cancelled = false;
    setLiveValidating(true);
    validateMarkerLive({
      input: inputData,
      placements: currentMarkerPlacements,
      direction_mode: planResult?.direction_mode ?? directionMode,
      max_table_length: planResult?.applied_constraints.max_table_length ?? null,
      max_sets_per_marker: planResult?.applied_constraints.max_sets_per_marker ?? null,
      min_gap_mm: appliedPlanMinGap,
      piece_angles: appliedPlanPieceAngles ?? null,
    })
      .then((res) => {
        if (!cancelled) setLiveValidation(res);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLiveValidating(false);
      });
    return () => {
      cancelled = true;
    };
  }, [
    selectedPlanId,
    selectedMarkerId,
    planResult?.direction_mode,
    appliedPlanMinGap,
    appliedPlanPieceAngles,
  ]);

  const updateCurrentMarkerPlacements = async (nextMarkerPls: UIPlacement[], runValidate = false) => {
    if (!planResult || !selectedPlan || !inputData) return;

    const updatedAllUi = [
      ...selectedPlan.ui_placements.filter((p) => p.marker_id !== selectedMarkerId),
      ...nextMarkerPls,
    ];
    const updatedOfficialPls = updatedAllUi.map((p) => ({
      marker_id: p.marker_id,
      set_id: p.set_id,
      size: p.size,
      piece_id: p.piece_id,
      vertices: p.vertices,
    }));
    const updatedOutput = {
      markers: selectedPlan.official_output.markers,
      placements: updatedOfficialPls,
    };

    setPlanResult((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        plans: prev.plans.map((pl) =>
          pl.plan_id === selectedPlan.plan_id
            ? {
                ...pl,
                ui_placements: updatedAllUi,
                official_output: updatedOutput,
              }
            : pl
        ),
      };
    });

    if (runValidate) {
      setLiveValidating(true);
      try {
        const [val, planVal] = await Promise.all([
          validateMarkerLive({
            input: inputData,
            placements: nextMarkerPls,
            direction_mode: planResult.direction_mode,
            max_table_length: planResult.applied_constraints.max_table_length,
            max_sets_per_marker: planResult.applied_constraints.max_sets_per_marker,
            min_gap_mm: appliedPlanMinGap,
            piece_angles: appliedPlanPieceAngles ?? null,
          }),
          validateCuttingPlanLive({
            input: inputData,
            output: updatedOutput,
            direction_mode: planResult.direction_mode,
            max_plies_per_spread: planResult.applied_constraints.max_plies_per_spread,
            max_sets_per_marker: planResult.applied_constraints.max_sets_per_marker,
            max_table_length: planResult.applied_constraints.max_table_length,
            runtime_seconds: planResult.runtime_seconds,
            min_gap_mm: appliedPlanMinGap,
            piece_angles: appliedPlanPieceAngles ?? null,
          }),
        ]);
        setLiveValidation(val);
        setPlanResult((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            plans: prev.plans.map((pl) => {
              if (pl.plan_id !== selectedPlan.plan_id) return pl;
              return {
                ...pl,
                valid: planVal.valid,
                error_count: planVal.error_count,
                errors: planVal.errors,
                metrics: planVal.metrics ?? pl.metrics,
                marker_details: planVal.marker_details.length > 0 ? planVal.marker_details : pl.marker_details,
                order_check: Object.keys(planVal.order_check).length > 0 ? planVal.order_check : pl.order_check,
              };
            }),
          };
        });
      } finally {
        setLiveValidating(false);
      }
    }
  };

  const handleDeletePlanPiece = (idx: number) => {
    const target = currentMarkerPlacements[idx];
    if (!target) return;
    setDeletedByMarker((prev) => ({
      ...prev,
      [selectedMarkerId]: [...(prev[selectedMarkerId] ?? []), target],
    }));
    updateCurrentMarkerPlacements(
      currentMarkerPlacements.filter((_, i) => i !== idx),
      true
    );
  };

  const handleRestorePlanPieces = () => {
    const restored = deletedByMarker[selectedMarkerId] ?? [];
    if (restored.length === 0) return;
    setDeletedByMarker((prev) => ({ ...prev, [selectedMarkerId]: [] }));
    updateCurrentMarkerPlacements([...currentMarkerPlacements, ...restored], true);
  };

  const handleRenestPlanMarker = async () => {
    if (!inputData || !planResult || !selectedPlan) return;
    setRenesting(true);
    setPlanError(null);
    try {
      const res = await renestMarkerApi({
        input: inputData,
        placements: currentMarkerPlacements,
        locked_flags: currentMarkerPlacements.map((p) => p.locked),
        direction_mode: planResult.direction_mode,
        max_table_length: planResult.applied_constraints.max_table_length,
        min_gap_mm: appliedPlanMinGap,
        piece_angles: appliedPlanPieceAngles ?? null,
        time_limit_sec: 2.0,
        plan_context: {
          marker_id: selectedMarkerId,
          markers: selectedPlan.official_output.markers,
          all_placements: selectedPlan.ui_placements,
          max_plies_per_spread: planResult.applied_constraints.max_plies_per_spread,
          max_sets_per_marker: planResult.applied_constraints.max_sets_per_marker,
          runtime_seconds: planResult.runtime_seconds,
        },
      });
      setLiveValidation(res.validation);
      setDeletedByMarker((prev) => ({ ...prev, [selectedMarkerId]: [] }));
      const updatedAllUi = [
        ...selectedPlan.ui_placements.filter((p) => p.marker_id !== selectedMarkerId),
        ...res.placements,
      ];
      const updatedOfficialPls = updatedAllUi.map((p) => ({
        marker_id: p.marker_id,
        set_id: p.set_id,
        size: p.size,
        piece_id: p.piece_id,
        vertices: p.vertices,
      }));
      setPlanResult((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          plans: prev.plans.map((pl) =>
            pl.plan_id === selectedPlan.plan_id
              ? {
                  ...pl,
                  valid: res.plan_validation ? res.plan_validation.valid : res.validation.valid,
                  errors: res.plan_validation ? res.plan_validation.errors : res.validation.errors,
                  error_count: res.plan_validation
                    ? res.plan_validation.error_count
                    : res.validation.errors.length,
                  metrics: res.plan_validation?.metrics ?? pl.metrics,
                  marker_details: res.plan_validation?.marker_details ?? pl.marker_details,
                  order_check: res.plan_validation?.order_check ?? pl.order_check,
                  ui_placements: updatedAllUi,
                  official_output: { ...pl.official_output, placements: updatedOfficialPls },
                }
              : pl
          ),
        };
      });
    } catch (err) {
      setPlanError(err instanceof Error ? err.message : 'Lỗi giác lại phần còn lại.');
    } finally {
      setRenesting(false);
    }
  };

  const handleExportPlanJson = () => {
    if (!selectedPlan) return;
    const stem = datasetName.replace(/\.json$/i, '') || 'cutting_plan';
    const strict = {
      markers: selectedPlan.official_output.markers,
      placements: selectedPlan.official_output.placements.map((p) => ({
        marker_id: p.marker_id,
        set_id: p.set_id,
        size: p.size,
        piece_id: p.piece_id,
        vertices: p.vertices,
      })),
    };
    triggerFileDownload(
      JSON.stringify(strict, null, 2),
      `cutting_plan_${stem}_${selectedPlan.plan_id}.json`,
      'application/json'
    );
  };

  const handleExportReport = async (format: 'html' | 'csv') => {
    if (!inputData || !planResult || !selectedPlan) return;
    const stem = datasetName.replace(/\.json$/i, '') || 'cutting_plan';
    try {
      const text = await downloadCustomReport({
        format,
        dataset_name: datasetName,
        input: inputData,
        plan_result: planResult,
        selected_plan: selectedPlan,
      });
      if (format === 'html') {
        triggerFileDownload(text, `bao_cao_cutting_plan_${stem}.html`, 'text/html;charset=utf-8');
      } else {
        triggerFileDownload(text, `cutting_plan_${stem}.csv`, 'text/csv;charset=utf-8');
      }
    } catch (err) {
      setPlanError(err instanceof Error ? err.message : 'Lỗi xuất báo cáo.');
    }
  };

  // Tab 2: Single Marker Nesting
  const handleRunSingleMarker = async () => {
    if (!inputData) return;
    setSingleRunning(true);
    setSingleError(null);
    setSingleDeleted([]);
    try {
      const res = await runSingleMarkerApi({
        dataset_name: datasetName,
        input: isCustomUpload ? inputData : null,
        mode: singleMode,
        ratio: singleMode === 'user_input' ? singleRatio : undefined,
        direction_mode: directionMode,
        max_sets_per_marker: parseOptInt(maxSetsStr),
        max_table_length: currentMaxTableMm,
        min_gap_mm: currentMinGapMm,
        piece_angles: activePieceAngles,
        time_limit_sec: 2.0,
      });
      setSingleResult(res);
    } catch (err) {
      setSingleError(err instanceof Error ? err.message : 'Lỗi giác sơ đồ đơn.');
    } finally {
      setSingleRunning(false);
    }
  };

  const updateSinglePlacements = async (nextPls: UIPlacement[], runValidate = false) => {
    if (!singleResult || !inputData) return;
    setSingleResult((prev) =>
      prev
        ? {
            ...prev,
            ui_placements: nextPls,
            official_output: {
              ...prev.official_output,
              placements: nextPls.map((p) => ({
                marker_id: p.marker_id,
                set_id: p.set_id,
                size: p.size,
                piece_id: p.piece_id,
                vertices: p.vertices,
              })),
            },
          }
        : prev
    );
    if (runValidate) {
      setSingleValidating(true);
      try {
        const val = await validateMarkerLive({
          input: inputData,
          placements: nextPls,
          direction_mode: singleResult.direction_mode,
          max_table_length: currentMaxTableMm,
          max_sets_per_marker: parseOptInt(maxSetsStr),
          min_gap_mm: singleResult.min_gap_mm ?? 0,
          piece_angles: singleResult.piece_angles ?? null,
        });
        setSingleResult((prev) =>
          prev
            ? {
                ...prev,
                length_mm: val.marker_length_mm,
                length_m: val.marker_length_m,
                efficiency_pct: Number(val.efficiency_pct.toFixed(2)),
                validation: val,
              }
            : prev
        );
      } finally {
        setSingleValidating(false);
      }
    }
  };

  const handleRenestSingle = async () => {
    if (!inputData || !singleResult) return;
    setSingleRenesting(true);
    setSingleError(null);
    try {
      const res = await renestMarkerApi({
        input: inputData,
        placements: singleResult.ui_placements,
        locked_flags: singleResult.ui_placements.map((p) => p.locked),
        direction_mode: singleResult.direction_mode,
        max_table_length: currentMaxTableMm,
        min_gap_mm: singleResult.min_gap_mm ?? 0,
        piece_angles: singleResult.piece_angles ?? null,
        time_limit_sec: 2.0,
      });
      setSingleDeleted([]);
      setSingleResult((prev) =>
        prev
          ? {
              ...prev,
              ui_placements: res.placements,
              length_mm: res.length_mm,
              length_m: res.length_m,
              efficiency_pct: res.efficiency_pct,
              validation: res.validation,
              official_output: {
                ...prev.official_output,
                placements: res.placements.map((p) => ({
                  marker_id: p.marker_id,
                  set_id: p.set_id,
                  size: p.size,
                  piece_id: p.piece_id,
                  vertices: p.vertices,
                })),
              },
            }
          : prev
      );
    } catch (err) {
      setSingleError(err instanceof Error ? err.message : 'Lỗi giác lại phần còn lại.');
    } finally {
      setSingleRenesting(false);
    }
  };

  const stemName = datasetName.replace(/\.json$/i, '') || 'marker';
  const activeSizesList = inputSummary?.active_sizes ?? [];
  const maxActiveSizeLen = activeSizesList.reduce((acc, s) => Math.max(acc, s.length), 0);
  const useCompactOrderTable = activeSizesList.length <= 5 && maxActiveSizeLen <= 5;
  const maxSingleSizeLen = availableSingleSizes.reduce((acc, s) => Math.max(acc, s.length), 0);
  const singleRatioGridCols =
    availableSingleSizes.length <= 2 || maxSingleSizeLen > 5
      ? 'grid-cols-2'
      : availableSingleSizes.length === 3
      ? 'grid-cols-3'
      : 'grid-cols-4';

  return (
    <div className="h-screen overflow-hidden flex flex-col bg-[#F4F5F7] text-[#0F172A]">
      <Header
        activeTab={activeTab}
        onTabChange={setActiveTab}
        team={team}
        onSaveTeam={async (cfg) => {
          const saved = await updateTeamConfig(cfg);
          setTeam(saved);
        }}
        serverOnline={serverOnline}
      />

      {/* 100vh Split-Pane CAD Layout */}
      <main className="flex-1 flex flex-col lg:flex-row min-h-0 overflow-hidden">
        {/* LEFT CONTROL SIDEBAR (fixed 336px desktop, sticky CTA footer) */}
        <aside className="flex w-full lg:w-[336px] shrink-0 flex-col border-b lg:border-b-0 lg:border-r border-[#E4E4E7] bg-white min-h-0">
          <div className="flex-1 overflow-y-auto divide-y divide-[#E4E4E7]">
            {/* Section 1: Dữ liệu đơn hàng */}
            <section className="p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="border-l-[3px] border-[#2563EB] pl-2 text-[13.5px] font-bold tracking-tight text-[#0F172A]">
                  Dữ liệu đơn hàng
                </span>
                {inputSummary && (
                  <span
                    title="Khổ vải cố định theo file dữ liệu JSON"
                    className="rounded border border-[#BFDBFE] bg-[#EFF6FF] px-2 py-0.5 font-mono text-[11px] font-bold text-[#1D4ED8] tabular-nums"
                  >
                    W = {inputSummary.W} mm
                  </span>
                )}
              </div>

              {/* Compact Dataset Dropdown + Upload */}
              <div className="flex items-center gap-1.5">
                <div ref={dsDropdownRef} className="relative flex-1 min-w-0">
                  <button
                    type="button"
                    onClick={() => setDsDropdownOpen((v) => !v)}
                    className="flex h-9 w-full items-center justify-between gap-2 rounded-md border border-[#E4E4E7] bg-[#FAFAFA] px-2.5 text-left hover:border-[#94A3B8] hover:bg-[#F4F5F7] cursor-pointer"
                  >
                    <span className="truncate font-mono text-xs font-bold text-[#0F172A]">
                      {datasetName || 'Chọn bộ dữ liệu...'}
                    </span>
                    <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[#64748B]" />
                  </button>

                  {dsDropdownOpen && (
                    <div className="absolute left-0 top-full z-40 mt-1 max-h-64 w-72 overflow-y-auto rounded-lg border border-[#E4E4E7] bg-white py-1 shadow-xl">
                      {datasets.map((d) => {
                        const sel = d.name === datasetName && !isCustomUpload;
                        return (
                          <button
                            key={d.name}
                            type="button"
                            onClick={() => loadDatasetByName(d.name)}
                            className={`flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-xs cursor-pointer ${
                              sel
                                ? 'bg-[#F1F5F9] font-semibold text-[#0F172A]'
                                : 'text-[#334155] hover:bg-[#F8FAFC]'
                            }`}
                          >
                            <div className="flex items-center gap-1.5 min-w-0">
                              <Check className={`h-3 w-3 shrink-0 ${sel ? 'opacity-100' : 'opacity-0'}`} />
                              <span className="truncate font-mono">{d.name}</span>
                            </div>
                            <span className="shrink-0 font-mono text-[10px] text-[#64748B] tabular-nums">
                              W={d.W} · {d.total_order} SP
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>

                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".json,application/json"
                  aria-label="Tải lên file JSON đơn hàng"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUploadFile(f);
                    e.target.value = '';
                  }}
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  title="Tải file JSON mới từ máy (hoặc kéo-thả vào cửa sổ)"
                  aria-label="Tải file JSON từ máy"
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-[#E4E4E7] bg-white text-[#475569] hover:border-[#94A3B8] hover:bg-[#F4F5F7] hover:text-[#0F172A] cursor-pointer"
                >
                  <Upload className="h-3.5 w-3.5" />
                </button>
              </div>

              {/* Adaptive Order Display: horizontal table for <=5 short sizes, adaptive grid for many or long/special-char sizes */}
              {inputSummary &&
                (useCompactOrderTable ? (
                  <div className="overflow-hidden rounded-md border border-[#E4E4E7]">
                    <table className="w-full text-center font-mono text-xs tabular-nums">
                      <thead>
                        <tr className="border-b border-[#E4E4E7] bg-[#F8FAFC] text-[11px] text-[#475569]">
                          {inputSummary.active_sizes.map((s) => (
                            <th key={s} className="py-1 font-bold">
                              {s}
                            </th>
                          ))}
                          <th className="border-l border-[#E4E4E7] py-1 font-bold text-[#0F172A]">
                            Tổng
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr className="bg-white font-bold text-[#0F172A]">
                          {inputSummary.active_sizes.map((s) => (
                            <td key={s} className="py-1.5">
                              {inputSummary.order[s]}
                            </td>
                          ))}
                          <td className="border-l border-[#E4E4E7] py-1.5 text-[#1D4ED8]">
                            {inputSummary.total_order}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="rounded-md border border-[#E4E4E7] bg-[#FAFAFA] p-2 space-y-1.5">
                    <div className="flex items-center justify-between text-[11px] font-semibold text-[#475569]">
                      <span>{inputSummary.active_sizes.length} cỡ đặt cắt</span>
                      <span className="font-mono font-bold text-[#1D4ED8] tabular-nums">
                        Tổng: {inputSummary.total_order} SP
                      </span>
                    </div>
                    <div
                      className={`max-h-36 overflow-y-auto grid gap-1 font-mono text-xs tabular-nums ${
                        maxActiveSizeLen > 7 ? 'grid-cols-2' : 'grid-cols-3'
                      }`}
                    >
                      {inputSummary.active_sizes.map((s) => (
                        <div
                          key={s}
                          title={`${s}: ${inputSummary.order[s]} sản phẩm`}
                          className="flex items-center justify-between gap-1.5 rounded border border-[#E4E4E7] bg-white px-2 py-1"
                        >
                          <span className="truncate font-bold text-[#475569]">{s}</span>
                          <span className="shrink-0 font-bold text-[#0F172A]">
                            {inputSummary.order[s]}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
            </section>

            {/* Section 2: Chiều hướng giác & Góc xoay từng chi tiết */}
            <section className="p-3.5 space-y-2.5">
              <span className="block border-l-[3px] border-[#2563EB] pl-2 text-[13.5px] font-bold tracking-tight text-[#0F172A]">
                Chiều hướng giác
              </span>
              <div className="grid grid-cols-3 gap-1 rounded-md border border-[#E4E4E7] bg-[#F4F5F7] p-0.5">
                {DIRECTION_TILES.map((opt) => {
                  const active = directionMode === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      title={opt.desc}
                      onClick={() => setDirectionMode(opt.value)}
                      className={`h-8 rounded-[4px] px-1.5 text-center text-xs font-semibold transition-colors cursor-pointer ${
                        active
                          ? 'bg-[#0F172A] text-white'
                          : 'text-[#475569] hover:text-[#0F172A]'
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>

              {/* Per-Piece Rotation Angle Configurator (ONLY in 'free_180' mode) */}
              {directionMode === 'free_180' && (
                <div className="rounded-md border border-[#E4E4E7] bg-[#FAFAFA]">
                  <button
                    type="button"
                    onClick={() => setPieceAnglesOpen((v) => !v)}
                    className="flex h-9 w-full items-center justify-between px-2.5 text-left hover:bg-[#F1F5F9] cursor-pointer"
                  >
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#0F172A]">
                      {pieceAnglesOpen ? (
                        <ChevronDown className="h-4 w-4 text-[#64748B]" />
                      ) : (
                        <ChevronRight className="h-4 w-4 text-[#64748B]" />
                      )}
                      <RotateCw className="h-3.5 w-3.5 text-[#64748B]" />
                      <span>Góc từng chi tiết</span>
                    </span>
                    <span
                      className={`rounded px-2 py-0.5 font-mono text-[11px] font-bold ${
                        lockedAngleCount > 0
                          ? 'bg-[#2563EB] text-white'
                          : 'bg-white border border-[#E4E4E7] text-[#64748B]'
                      }`}
                    >
                      {lockedAngleCount > 0 ? `Khóa ${lockedAngleCount}` : 'Tự do'}
                    </span>
                  </button>

                  {pieceAnglesOpen && (
                    <div className="border-t border-[#E4E4E7] bg-white p-2 space-y-2">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={() => setAllPieceAngles('free')}
                          className="h-6 rounded border border-[#E4E4E7] px-2 text-[11px] font-semibold text-[#475569] hover:bg-[#F4F5F7] hover:text-[#0F172A] cursor-pointer"
                        >
                          Đặt lại
                        </button>
                        <button
                          type="button"
                          onClick={() => setAllPieceAngles(0)}
                          className="h-6 rounded border border-[#E4E4E7] px-2 font-mono text-[11px] font-bold text-[#0F172A] hover:bg-[#F4F5F7] cursor-pointer"
                        >
                          Hết 0°
                        </button>
                        <button
                          type="button"
                          onClick={() => setAllPieceAngles(180)}
                          className="h-6 rounded border border-[#E4E4E7] px-2 font-mono text-[11px] font-bold text-[#0F172A] hover:bg-[#F4F5F7] cursor-pointer"
                        >
                          Hết 180°
                        </button>
                      </div>

                      <div className="max-h-44 overflow-y-auto divide-y divide-[#F1F5F9] rounded border border-[#E4E4E7]">
                        {pieceCatalog.map((item) => {
                          const cur = pieceAngles[item.id];
                          const modeVal: 'free' | 0 | 180 = cur === 0 ? 0 : cur === 180 ? 180 : 'free';
                          const isLocked = modeVal !== 'free';
                          return (
                            <div
                              key={item.id}
                              className={`flex items-center justify-between gap-2 px-2.5 py-1.5 ${
                                isLocked ? 'bg-[#EFF6FF]/60' : 'bg-white'
                              }`}
                            >
                              <span
                                className={`truncate font-mono text-xs font-bold ${
                                  isLocked ? 'text-[#1D4ED8]' : 'text-[#0F172A]'
                                }`}
                              >
                                {item.id}
                              </span>
                              <div className="inline-flex shrink-0 rounded border border-[#E4E4E7] bg-[#F4F5F7] p-0.5 font-mono text-[11px]">
                                {(['free', 0, 180] as const).map((opt) => {
                                  const active = modeVal === opt;
                                  return (
                                    <button
                                      key={String(opt)}
                                      type="button"
                                      onClick={() => setAngleForPiece(item.id, opt)}
                                      className={`rounded-[3px] px-2 py-0.5 font-bold cursor-pointer ${
                                        active
                                          ? opt === 'free'
                                            ? 'bg-[#0F172A] text-white'
                                            : 'bg-[#2563EB] text-white'
                                          : 'text-[#64748B] hover:text-[#0F172A]'
                                      }`}
                                    >
                                      {opt === 'free' ? 'Tự do' : `${opt}°`}
                                    </button>
                                  );
                                })}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </section>

            {/* Section 3: Tham số & Giới hạn */}
            {activeTab === 'cutting_plan' ? (
              <section className="p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="block border-l-[3px] border-[#2563EB] pl-2 text-[13.5px] font-bold tracking-tight text-[#0F172A]">
                    Giới hạn cắt
                  </span>
                  {!isDefaultLimits && (
                    <button
                      type="button"
                      onClick={() => {
                        setMaxPliesStr('80');
                        setMaxSetsStr('');
                        setTableLenUnit('m');
                        setMaxTableStr('8');
                      }}
                      className="text-[11px] font-semibold text-[#2563EB] hover:underline cursor-pointer"
                    >
                      Mặc định
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#475569]">Lớp tối đa / bàn</label>
                    <div className="relative">
                      <input
                        type="number"
                        min={1}
                        aria-label="Lớp tối đa trên một bàn trải"
                        value={maxPliesStr}
                        onChange={(e) => setMaxPliesStr(e.target.value)}
                        placeholder="Không giới hạn"
                        className={`h-9 w-full rounded-md border border-[#E4E4E7] bg-white pl-2.5 font-mono text-sm font-semibold text-[#0F172A] placeholder:font-sans placeholder:text-xs placeholder:font-normal placeholder:text-[#94A3B8] focus:border-[#0F172A] focus:outline-none tabular-nums ${
                          maxPliesStr.trim() ? 'pr-7' : 'pr-2.5'
                        }`}
                      />
                      {maxPliesStr.trim() && (
                        <button
                          type="button"
                          onClick={() => setMaxPliesStr('')}
                          title="Bỏ giới hạn số lớp"
                          aria-label="Bỏ giới hạn số lớp"
                          className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-[#94A3B8] hover:bg-[#F1F5F9] hover:text-[#0F172A] cursor-pointer"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#475569]">Bộ / sơ đồ</label>
                    <div className="relative">
                      <input
                        type="number"
                        min={1}
                        aria-label="Số bộ tối đa trên một sơ đồ"
                        value={maxSetsStr}
                        onChange={(e) => setMaxSetsStr(e.target.value)}
                        placeholder="Tự động"
                        className={`h-9 w-full rounded-md border border-[#E4E4E7] bg-white pl-2.5 font-mono text-sm font-semibold text-[#0F172A] placeholder:font-sans placeholder:text-xs placeholder:font-normal placeholder:text-[#94A3B8] focus:border-[#0F172A] focus:outline-none tabular-nums ${
                          maxSetsStr.trim() ? 'pr-7' : 'pr-2.5'
                        }`}
                      />
                      {maxSetsStr.trim() && (
                        <button
                          type="button"
                          onClick={() => setMaxSetsStr('')}
                          title="Bỏ giới hạn số bộ"
                          aria-label="Bỏ giới hạn số bộ"
                          className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-[#94A3B8] hover:bg-[#F1F5F9] hover:text-[#0F172A] cursor-pointer"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="col-span-2">
                    <div className="mb-1 flex items-center justify-between gap-2">
                      <label className="text-xs font-medium text-[#475569]">
                        Dài bàn tối đa ({tableLenUnit})
                      </label>
                      <div className="inline-flex rounded border border-[#E4E4E7] bg-[#F4F5F7] p-0.5">
                        {(['m', 'mm'] as const).map((u) => (
                          <button
                            key={u}
                            type="button"
                            onClick={() => switchTableLenUnit(u)}
                            className={`rounded-[3px] px-1.5 py-0.5 font-mono text-[10px] font-bold leading-none transition-colors cursor-pointer ${
                              tableLenUnit === u
                                ? 'bg-[#0F172A] text-white'
                                : 'text-[#64748B] hover:text-[#0F172A]'
                            }`}
                          >
                            {u}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="relative">
                      <input
                        type="number"
                        min={tableLenUnit === 'm' ? 0.5 : 500}
                        step={tableLenUnit === 'm' ? 0.5 : 100}
                        aria-label={`Chiều dài bàn cắt tối đa (${tableLenUnit})`}
                        value={maxTableStr}
                        onChange={(e) => setMaxTableStr(e.target.value)}
                        placeholder="Không giới hạn"
                        className={`h-9 w-full rounded-md border border-[#E4E4E7] bg-white pl-2.5 font-mono text-sm font-semibold text-[#0F172A] placeholder:font-sans placeholder:text-xs placeholder:font-normal placeholder:text-[#94A3B8] focus:border-[#0F172A] focus:outline-none tabular-nums ${
                          maxTableStr.trim() ? 'pr-7' : 'pr-2.5'
                        }`}
                      />
                      {maxTableStr.trim() && (
                        <button
                          type="button"
                          onClick={() => setMaxTableStr('')}
                          title="Bỏ giới hạn chiều dài bàn"
                          aria-label="Bỏ giới hạn chiều dài bàn"
                          className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-[#94A3B8] hover:bg-[#F1F5F9] hover:text-[#0F172A] cursor-pointer"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                </div>

                {/* Single dedicated display of Auto-Proposed / Applied Limits (Spec 3.2) */}
                {planResult && (
                  <div className="rounded-md border border-[#E4E4E7] bg-[#F8FAFC] p-2.5 space-y-1.5">
                    <div className="text-[11px] font-semibold text-[#475569]">
                      Giới hạn áp dụng
                    </div>
                    <div className="space-y-1 font-mono text-xs tabular-nums">
                      {[
                        {
                          label: 'Lớp / bàn',
                          item: planResult.proposed_limits.max_plies_per_spread,
                          val: `${planResult.proposed_limits.max_plies_per_spread.value}`,
                          tip: undefined,
                        },
                        {
                          label: 'Bộ / sơ đồ',
                          item: planResult.proposed_limits.max_sets_per_marker,
                          val: `${planResult.proposed_limits.max_sets_per_marker.value}`,
                          tip: undefined,
                        },
                        {
                          label: 'Dài bàn cắt',
                          item: planResult.proposed_limits.max_table_length,
                          val: `${Number((planResult.proposed_limits.max_table_length.value / 1000).toFixed(2))} m`,
                          tip: `${Math.round(planResult.proposed_limits.max_table_length.value).toLocaleString('en-US')} mm`,
                        },
                      ].map((row) => (
                        <div key={row.label} title={row.tip} className="flex items-center justify-between gap-2">
                          <span className="font-sans text-[#475569]">{row.label}</span>
                          <span className="inline-flex items-center gap-1.5">
                            <strong className="text-[#0F172A]">{row.val}</strong>
                            <span
                              className={`rounded px-1.5 py-px font-sans text-[10px] font-semibold ${
                                row.item.user_specified
                                  ? 'bg-[#E2E8F0] text-[#334155]'
                                  : 'bg-[#ECFDF5] text-[#059669]'
                              }`}
                            >
                              {row.item.user_specified ? 'Đã nhập' : 'Đề xuất'}
                            </span>
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {planError && (
                  <div className="rounded-md border border-[#DC2626]/30 bg-[#FEF2F2] px-2.5 py-2 text-xs text-[#DC2626]">
                    {planError}
                  </div>
                )}
              </section>
            ) : (
              /* Tab 2 Sidebar Section: Single-Marker Ratio */
              <section className="p-3.5 space-y-2.5">
                <span className="block border-l-[3px] border-[#2563EB] pl-2 text-[13.5px] font-bold tracking-tight text-[#0F172A]">
                  Số bộ từng cỡ
                </span>

                <div className="grid grid-cols-2 rounded-md border border-[#E4E4E7] bg-[#F4F5F7] p-0.5">
                  <button
                    type="button"
                    onClick={() => setSingleMode('auto_suggest')}
                    className={`h-7 rounded-[4px] text-xs font-semibold cursor-pointer ${
                      singleMode === 'auto_suggest'
                        ? 'bg-[#0F172A] text-white'
                        : 'text-[#475569] hover:text-[#0F172A]'
                    }`}
                  >
                    Tự gợi ý
                  </button>
                  <button
                    type="button"
                    onClick={() => setSingleMode('user_input')}
                    className={`h-7 rounded-[4px] text-xs font-semibold cursor-pointer ${
                      singleMode === 'user_input'
                        ? 'bg-[#0F172A] text-white'
                        : 'text-[#475569] hover:text-[#0F172A]'
                    }`}
                  >
                    Tự nhập
                  </button>
                </div>

                {singleMode === 'user_input' && availableSingleSizes.length > 0 && (
                  <div className={`max-h-48 overflow-y-auto grid ${singleRatioGridCols} gap-1.5 pr-0.5`}>
                    {availableSingleSizes.map((sz) => (
                      <div key={sz} className="space-y-1 min-w-0">
                        <label
                          title={sz}
                          className="block truncate text-center font-mono text-xs font-bold text-[#334155]"
                        >
                          {sz}
                        </label>
                        <input
                          type="number"
                          min={0}
                          max={20}
                          value={singleRatio[sz] ?? 0}
                          onChange={(e) =>
                            setSingleRatio((prev) => ({
                              ...prev,
                              [sz]: Math.max(0, Number.parseInt(e.target.value, 10) || 0),
                            }))
                          }
                          className="h-9 w-full rounded-md border border-[#E4E4E7] bg-white px-1.5 text-center font-mono text-sm font-bold text-[#0F172A] focus:border-[#0F172A] focus:outline-none tabular-nums"
                        />
                      </div>
                    ))}
                  </div>
                )}

                {singleMode === 'auto_suggest' && singleResult && (
                  <div className="flex items-center justify-between rounded-md border border-[#E4E4E7] bg-[#F8FAFC] px-2.5 py-1.5 text-xs">
                    <span className="font-mono text-[#0F172A]">
                      Gợi ý:{' '}
                      <strong>
                        {Object.entries(singleResult.ratio)
                          .map(([k, v]) => `${k}:${v}`)
                          .join(' ')}
                      </strong>
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        const nextR: Record<string, number> = {};
                        availableSingleSizes.forEach((sz) => {
                          nextR[sz] = singleResult.ratio[sz] ?? 0;
                        });
                        setSingleRatio(nextR);
                        setSingleMode('user_input');
                      }}
                      className="font-semibold text-[#2563EB] hover:underline cursor-pointer"
                    >
                      Sửa
                    </button>
                  </div>
                )}

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#475569]">Bộ tối đa</label>
                    <div className="relative">
                      <input
                        type="number"
                        min={1}
                        value={maxSetsStr}
                        onChange={(e) => setMaxSetsStr(e.target.value)}
                        placeholder="Tự động"
                        className={`h-9 w-full rounded-md border border-[#E4E4E7] pl-2.5 font-mono text-sm font-semibold focus:border-[#0F172A] focus:outline-none tabular-nums ${
                          maxSetsStr.trim() ? 'pr-7' : 'pr-2.5'
                        }`}
                      />
                      {maxSetsStr.trim() && (
                        <button
                          type="button"
                          onClick={() => setMaxSetsStr('')}
                          title="Bỏ giới hạn số bộ"
                          className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-[#94A3B8] hover:bg-[#F1F5F9] hover:text-[#0F172A] cursor-pointer"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                  <div>
                    <div className="mb-1 flex items-center justify-between gap-1">
                      <label className="text-xs font-medium text-[#475569]">
                        Dài bàn ({tableLenUnit})
                      </label>
                      <button
                        type="button"
                        onClick={() => switchTableLenUnit(tableLenUnit === 'm' ? 'mm' : 'm')}
                        className="rounded border border-[#E4E4E7] bg-[#F8FAFC] px-1 py-px font-mono text-[10px] font-bold text-[#475569] hover:text-[#0F172A] cursor-pointer"
                      >
                        →{tableLenUnit === 'm' ? 'mm' : 'm'}
                      </button>
                    </div>
                    <div className="relative">
                      <input
                        type="number"
                        min={tableLenUnit === 'm' ? 0.5 : 500}
                        step={tableLenUnit === 'm' ? 0.5 : 100}
                        value={maxTableStr}
                        onChange={(e) => setMaxTableStr(e.target.value)}
                        placeholder="Không giới hạn"
                        className={`h-9 w-full rounded-md border border-[#E4E4E7] pl-2.5 font-mono text-sm font-semibold focus:border-[#0F172A] focus:outline-none tabular-nums ${
                          maxTableStr.trim() ? 'pr-7' : 'pr-2.5'
                        }`}
                      />
                      {maxTableStr.trim() && (
                        <button
                          type="button"
                          onClick={() => setMaxTableStr('')}
                          title="Bỏ giới hạn chiều dài bàn"
                          className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-[#94A3B8] hover:bg-[#F1F5F9] hover:text-[#0F172A] cursor-pointer"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                </div>

                {singleError && (
                  <div className="rounded-md border border-[#DC2626]/30 bg-[#FEF2F2] px-2.5 py-2 text-xs text-[#DC2626]">
                    {singleError}
                  </div>
                )}
              </section>
            )}

            {/* Section 4: Hyperparameters (Khoảng cách giác + Thời gian chạy tối đa) */}
            <section className="p-3.5 space-y-3">
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 border-l-[3px] border-[#2563EB] pl-2 text-[13.5px] font-bold tracking-tight text-[#0F172A]">
                    <Ruler className="h-3.5 w-3.5 shrink-0 text-[#2563EB]" />
                    <span>Khoảng cách giác</span>
                  </span>
                  <span className="shrink-0 rounded border border-[#E4E4E7] bg-[#F8FAFC] px-2 py-0.5 font-mono text-xs font-bold text-[#0F172A] tabular-nums">
                    {currentMinGapMm > 0 ? `≥ ${currentMinGapMm} mm` : '0 mm'}
                  </span>
                </div>

                <div className="flex items-center gap-1.5">
                  <div className="relative flex-1">
                    <input
                      type="number"
                      min={0}
                      max={50}
                      step={0.5}
                      aria-label="Ngưỡng khoảng cách tối thiểu giữa các chi tiết (mm)"
                      value={minGapStr}
                      onChange={(e) => setMinGapStr(e.target.value)}
                      placeholder="0"
                      className="h-9 w-full rounded-md border border-[#E4E4E7] bg-white pl-2.5 pr-9 font-mono text-sm font-bold text-[#0F172A] focus:border-[#0F172A] focus:outline-none tabular-nums"
                    />
                    <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 font-mono text-xs text-[#64748B]">
                      mm
                    </span>
                  </div>

                  <div className="flex shrink-0 items-center gap-1">
                    {GAP_PRESETS.map((g) => {
                      const active = Math.abs(currentMinGapMm - g) < 1e-6;
                      return (
                        <button
                          key={g}
                          type="button"
                          onClick={() => setMinGapStr(String(g))}
                          className={`h-9 min-w-[32px] rounded-md border px-2 font-mono text-xs font-bold tabular-nums transition-colors cursor-pointer ${
                            active
                              ? 'border-[#0F172A] bg-[#0F172A] text-white'
                              : 'border-[#E4E4E7] bg-[#FAFAFA] text-[#475569] hover:border-[#94A3B8] hover:text-[#0F172A]'
                          }`}
                        >
                          {g}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {activeTab === 'cutting_plan' && (
                <div className="space-y-2 border-t border-[#F1F5F9] pt-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 border-l-[3px] border-[#2563EB] pl-2 text-[13.5px] font-bold tracking-tight text-[#0F172A]">
                      <Clock className="h-3.5 w-3.5 shrink-0 text-[#2563EB]" />
                      <span>Thời gian tối đa</span>
                    </span>
                    <span className="shrink-0 rounded border border-[#E4E4E7] bg-[#F8FAFC] px-2 py-0.5 font-mono text-xs font-bold text-[#0F172A] tabular-nums">
                      {formatDurationBadge(currentMaxTimeSec)}
                    </span>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <div className="relative flex-1">
                      <input
                        type="number"
                        min={10}
                        max={3600}
                        step={10}
                        aria-label="Thời gian chạy tối ưu tối đa (giây)"
                        value={maxTimeStr}
                        onChange={(e) => setMaxTimeStr(e.target.value)}
                        placeholder="60"
                        className="h-9 w-full rounded-md border border-[#E4E4E7] bg-white pl-2.5 pr-7 font-mono text-sm font-bold text-[#0F172A] focus:border-[#0F172A] focus:outline-none tabular-nums"
                      />
                      <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 font-mono text-xs text-[#64748B]">
                        s
                      </span>
                    </div>

                    <div className="flex shrink-0 items-center gap-1">
                      {TIME_PRESETS.map((sec) => {
                        const active = currentMaxTimeSec === sec;
                        return (
                          <button
                            key={sec}
                            type="button"
                            onClick={() => setMaxTimeStr(String(sec))}
                            className={`h-9 rounded-md border px-2 font-mono text-[11px] font-bold tabular-nums transition-colors cursor-pointer ${
                              active
                                ? 'border-[#0F172A] bg-[#0F172A] text-white'
                                : 'border-[#E4E4E7] bg-[#FAFAFA] text-[#475569] hover:border-[#94A3B8] hover:text-[#0F172A]'
                            }`}
                          >
                            {sec < 60 ? `${sec}s` : `${sec / 60}p`}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              )}
            </section>
          </div>

          {/* Sticky Primary Action Footer at Bottom of Sidebar */}
          <div className="shrink-0 border-t border-[#E4E4E7] bg-white p-3 space-y-2">
            {activeTab === 'cutting_plan' && planRunning && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-1 text-[11px]">
                  <span className="truncate font-semibold text-[#0F172A]">
                    {liveBest?.phase_label || planProgress.message}
                  </span>
                  <span className="shrink-0 font-mono text-[#64748B] tabular-nums">
                    {planProgress.elapsed.toFixed(0)}s/{currentMaxTimeSec}s
                  </span>
                </div>
                {liveBest?.best_efficiency_pct != null && (
                  <div className="flex items-center justify-between rounded border border-[#059669]/25 bg-[#ECFDF5] px-2 py-1 font-mono text-[11px] tabular-nums">
                    <span className="font-bold text-[#059669]">
                      Tốt nhất: {liveBest.best_efficiency_pct.toFixed(2)}%
                    </span>
                    <span className="text-[#047857]">
                      {liveBest.best_fabric_m?.toFixed(2)} m · {liveBest.best_num_markers} SĐ
                    </span>
                  </div>
                )}
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#E4E4E7]">
                  <div
                    className="h-full rounded-full bg-[#0F172A] transition-all duration-300"
                    style={{ width: `${Math.max(5, planProgress.percent)}%` }}
                  />
                </div>
              </div>
            )}

            {activeTab === 'cutting_plan' ? (
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={!inputData || planRunning}
                  onClick={handleRunCuttingPlan}
                  className="flex h-9 flex-1 items-center justify-center gap-2 rounded-md bg-[#0F172A] px-3 text-xs font-semibold text-white hover:bg-[#1E293B] disabled:cursor-not-allowed disabled:opacity-40 transition-colors cursor-pointer"
                >
                  {planRunning ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Play className="h-3.5 w-3.5 fill-current" />
                  )}
                  <span>{planRunning ? 'Đang tối ưu...' : 'Chạy tối ưu kế hoạch cắt'}</span>
                </button>
                {planRunning && activeJobId && liveBest?.best_efficiency_pct != null && (
                  <button
                    type="button"
                    disabled={stoppingPlan}
                    onClick={handleStopCuttingPlan}
                    title="Dừng sớm và chốt ngay 3 phương án tốt nhất hiện có"
                    className="inline-flex h-9 shrink-0 items-center gap-1 rounded-md border border-[#DC2626]/35 bg-[#FEF2F2] px-2.5 text-xs font-semibold text-[#DC2626] hover:bg-[#FEE2E2] disabled:opacity-50 cursor-pointer"
                  >
                    <Square className="h-3 w-3 fill-current" />
                    <span>{stoppingPlan ? 'Chốt...' : 'Dừng'}</span>
                  </button>
                )}
              </div>
            ) : (
              <button
                type="button"
                disabled={!inputData || singleRunning}
                onClick={handleRunSingleMarker}
                className="flex h-9 w-full items-center justify-center gap-2 rounded-md bg-[#0F172A] px-3 text-xs font-semibold text-white hover:bg-[#1E293B] disabled:cursor-not-allowed disabled:opacity-40 transition-colors cursor-pointer"
              >
                {singleRunning ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Layers className="h-3.5 w-3.5" />
                )}
                <span>{singleRunning ? 'Đang giác sơ đồ...' : 'Giác sơ đồ đơn'}</span>
              </button>
            )}
          </div>
        </aside>

        {/* RIGHT MAIN CAD WORKSPACE */}
        <section className="flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden bg-[#F4F5F7]">
          {activeTab === 'cutting_plan' ? (
            planResult && selectedPlan && inputData ? (
              <>
                {planRunning && (
                  <div className="shrink-0 border-b border-[#059669]/25 bg-[#ECFDF5] px-4 py-2 flex flex-wrap items-center justify-between gap-3 text-xs">
                    <div className="flex flex-wrap items-center gap-3 min-w-0">
                      <span className="inline-flex items-center gap-1.5 font-semibold text-[#065F46]">
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-[#059669]" />
                        <span>{liveBest?.phase_label || planProgress.message}</span>
                      </span>
                      {liveBest?.best_efficiency_pct != null && (
                        <>
                          <span className="rounded bg-white px-2 py-0.5 font-mono font-extrabold text-[#059669] border border-[#059669]/25 tabular-nums">
                            {liveBest.best_efficiency_pct.toFixed(2)}%
                          </span>
                          <span className="font-mono font-semibold text-[#0F172A] tabular-nums">
                            {liveBest.best_fabric_m?.toFixed(2)} m · {liveBest.best_num_markers} sơ đồ
                          </span>
                          <span className="font-mono text-[#475569] tabular-nums">
                            {liveBest.mixes_tested} phối cỡ · {liveBest.jobs_completed} lượt
                          </span>
                        </>
                      )}
                    </div>
                    <div className="flex items-center gap-2 shrink-0 font-mono tabular-nums">
                      <span className="text-[#475569]">
                        {planProgress.elapsed.toFixed(1)}s / {currentMaxTimeSec}s
                      </span>
                      {activeJobId && liveBest?.best_efficiency_pct != null && (
                        <button
                          type="button"
                          disabled={stoppingPlan}
                          onClick={handleStopCuttingPlan}
                          className="inline-flex h-6 items-center gap-1 rounded border border-[#DC2626]/35 bg-white px-2 text-[11px] font-sans font-semibold text-[#DC2626] hover:bg-[#FEF2F2] cursor-pointer"
                        >
                          <Square className="h-2.5 w-2.5 fill-current" />
                          <span>{stoppingPlan ? 'Đang chốt...' : 'Dừng & chốt'}</span>
                        </button>
                      )}
                    </div>
                  </div>
                )}

                <PlanActionBar
                  planResult={planResult}
                  selectedPlan={selectedPlan}
                  onSelectPlan={(pid) => {
                    setSelectedPlanId(pid);
                    setDeletedByMarker({});
                    const nextP = planResult.plans.find((p) => p.plan_id === pid);
                    if (nextP?.marker_details[0]) {
                      setSelectedMarkerId(nextP.marker_details[0].marker_id);
                    }
                  }}
                  onExportJson={handleExportPlanJson}
                  onExportReportHtml={() => handleExportReport('html')}
                />

                <HeroMetricsBar planResult={planResult} selectedPlan={selectedPlan} />

                <MarkerSvgViewport
                  W={inputData.W}
                  maxTableLength={planResult.applied_constraints.max_table_length}
                  directionMode={planResult.direction_mode}
                  minGapMm={appliedPlanMinGap}
                  pieceAngles={appliedPlanPieceAngles}
                  allSizes={planResult.input_summary.active_sizes}
                  placements={currentMarkerPlacements}
                  deletedPieces={deletedByMarker[selectedMarkerId] ?? []}
                  validation={liveValidation}
                  validating={liveValidating}
                  renesting={renesting}
                  activeMarker={selectedPlan.marker_details.find((m) => m.marker_id === selectedMarkerId)}
                  exportLabel={stemName}
                  onChangePlacements={updateCurrentMarkerPlacements}
                  onDeletePiece={handleDeletePlanPiece}
                  onRestoreDeleted={handleRestorePlanPieces}
                  onRenestUnlocked={handleRenestPlanMarker}
                />

                <BottomPlanPanel
                  planResult={planResult}
                  selectedPlan={selectedPlan}
                  selectedMarkerId={selectedMarkerId}
                  onSelectMarker={setSelectedMarkerId}
                />
              </>
            ) : planRunning ? (
              /* Live Optimization Result Observer while running first optimization */
              <div className="cad-surround flex flex-1 flex-col items-center justify-center p-6">
                <div className="w-full max-w-xl rounded-lg border border-[#E4E4E7] bg-white p-5 shadow-xs space-y-4">
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-[#0F172A] text-white">
                        <TrendingUp className="h-4 w-4" />
                      </div>
                      <div className="min-w-0">
                        <div className="truncate text-sm font-bold text-[#0F172A]">
                          Đang tối ưu kế hoạch cắt · {datasetName}
                        </div>
                        <div className="truncate text-xs text-[#64748B]">
                          {liveBest?.phase_label || planProgress.message}
                        </div>
                      </div>
                    </div>
                    <div className="shrink-0 text-right font-mono tabular-nums">
                      <div className="text-sm font-extrabold text-[#0F172A]">
                        {planProgress.elapsed.toFixed(1)}s{' '}
                        <span className="text-xs font-normal text-[#64748B]">/ {currentMaxTimeSec}s</span>
                      </div>
                      <div className="text-[11px] text-[#64748B]">{planProgress.percent}%</div>
                    </div>
                  </div>

                  <div className="h-2 w-full overflow-hidden rounded-full bg-[#E4E4E7]">
                    <div
                      className="h-full rounded-full bg-[#0F172A] transition-all duration-300"
                      style={{ width: `${Math.max(5, planProgress.percent)}%` }}
                    />
                  </div>

                  <div className="grid grid-cols-4 gap-2.5">
                    <div className="rounded-md border border-[#059669]/25 bg-[#ECFDF5] p-2.5">
                      <div className="text-[10px] font-bold uppercase tracking-wide text-[#047857]">
                        Hiệu suất tốt nhất
                      </div>
                      <div className="mt-0.5 font-mono text-xl font-extrabold text-[#059669] tabular-nums">
                        {liveBest?.best_efficiency_pct != null
                          ? `${liveBest.best_efficiency_pct.toFixed(2)}%`
                          : '—'}
                      </div>
                    </div>
                    <div className="rounded-md border border-[#E4E4E7] bg-[#F8FAFC] p-2.5">
                      <div className="text-[10px] font-bold uppercase tracking-wide text-[#475569]">
                        Tổng lượng vải
                      </div>
                      <div className="mt-0.5 font-mono text-lg font-extrabold text-[#0F172A] tabular-nums">
                        {liveBest?.best_fabric_m != null ? `${liveBest.best_fabric_m.toFixed(2)} m` : '—'}
                      </div>
                    </div>
                    <div className="rounded-md border border-[#E4E4E7] bg-[#F8FAFC] p-2.5">
                      <div className="text-[10px] font-bold uppercase tracking-wide text-[#475569]">
                        Số sơ đồ
                      </div>
                      <div className="mt-0.5 font-mono text-lg font-extrabold text-[#0F172A] tabular-nums">
                        {liveBest?.best_num_markers != null ? liveBest.best_num_markers : '—'}
                      </div>
                    </div>
                    <div className="rounded-md border border-[#E4E4E7] bg-[#F8FAFC] p-2.5">
                      <div className="text-[10px] font-bold uppercase tracking-wide text-[#475569]">
                        Đã đánh giá
                      </div>
                      <div className="mt-0.5 font-mono text-sm font-extrabold text-[#0F172A] tabular-nums leading-tight">
                        {liveBest ? `${liveBest.mixes_tested} phối` : '—'}
                        <div className="text-[11px] font-medium text-[#64748B]">
                          {liveBest ? `${liveBest.jobs_completed} lượt` : ''}
                        </div>
                      </div>
                    </div>
                  </div>

                  {liveBest && liveBest.history.length >= 2 && (
                    <LiveSparkline history={liveBest.history} />
                  )}

                  {liveBest && liveBest.best_markers_preview.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[11px] font-semibold text-[#475569]">
                        Phương án tạm thời tốt nhất:
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {liveBest.best_markers_preview.map((item, i) => (
                          <span
                            key={i}
                            className="rounded border border-[#E4E4E7] bg-[#F8FAFC] px-2 py-0.5 font-mono text-xs font-semibold text-[#0F172A] tabular-nums"
                          >
                            {item}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {activeJobId && liveBest?.best_efficiency_pct != null && (
                    <div className="flex justify-end pt-1">
                      <button
                        type="button"
                        disabled={stoppingPlan}
                        onClick={handleStopCuttingPlan}
                        className="inline-flex h-8 items-center gap-1.5 rounded-md border border-[#DC2626]/35 bg-[#FEF2F2] px-3 text-xs font-semibold text-[#DC2626] hover:bg-[#FEE2E2] disabled:opacity-50 cursor-pointer"
                      >
                        <Square className="h-3 w-3 fill-current" />
                        <span>{stoppingPlan ? 'Đang chốt 3 phương án...' : 'Dừng sớm & chốt 3 phương án'}</span>
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ) : (
              /* Clean CAD Blueprint Empty State */
              <div className="cad-surround flex flex-1 flex-col items-center justify-center p-6 text-center">
                <div className="max-w-md rounded-lg border border-[#E4E4E7] bg-white px-6 py-5 shadow-xs">
                  <div className="mx-auto flex h-9 w-9 items-center justify-center rounded-md border border-[#E4E4E7] bg-[#F8FAFC] text-[#0F172A]">
                    <Layers className="h-4 w-4" />
                  </div>
                  <div className="mt-3 text-sm font-semibold text-[#0F172A]">
                    Khu vực bản vẽ sơ đồ cắt (CAD)
                  </div>
                  <p className="mt-1 text-xs text-[#64748B] leading-relaxed">
                    Mã hàng <span className="font-mono font-semibold text-[#0F172A]">{datasetName || '...'}</span>
                    {inputSummary ? ` · W = ${inputSummary.W} mm · ${inputSummary.total_order} SP` : ''}
                    {currentMinGapMm > 0 ? ` · KC ≥ ${currentMinGapMm} mm` : ''}. Bấm{' '}
                    <strong className="text-[#0F172A]">Chạy tối ưu kế hoạch cắt</strong> để sinh 3 phương án và
                    hiển thị sơ đồ tại đây.
                  </p>
                  <button
                    type="button"
                    disabled={!inputData || planRunning}
                    onClick={handleRunCuttingPlan}
                    className="mt-4 inline-flex h-8 items-center gap-1.5 rounded-md bg-[#0F172A] px-4 text-xs font-semibold text-white hover:bg-[#1E293B] disabled:opacity-40 cursor-pointer"
                  >
                    {planRunning ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Play className="h-3.5 w-3.5 fill-current" />
                    )}
                    <span>Chạy tối ưu kế hoạch cắt</span>
                  </button>
                </div>
              </div>
            )
          ) : /* TAB 2: Single Marker Hero Workspace */
          singleResult && inputData ? (
            <>
              {/* Hero KPI Ribbon for Single Marker (zero duplicate badges) */}
              <div className="shrink-0 border-b border-[#E4E4E7] bg-white px-4 py-2 flex flex-wrap items-center justify-between gap-3">
                <div className="flex min-w-0 flex-wrap items-center gap-5">
                  <div className="flex flex-col shrink-0">
                    <span className="text-[11px] font-bold uppercase tracking-wide text-[#047857]">
                      Hiệu suất giác
                    </span>
                    <span className="font-mono text-2xl font-extrabold leading-tight text-[#059669] tabular-nums">
                      {singleResult.efficiency_pct.toFixed(2)}%
                    </span>
                  </div>
                  <div className="h-9 w-px shrink-0 bg-[#E4E4E7]" />
                  <div className="flex flex-col shrink-0">
                    <span className="text-[11px] font-bold uppercase tracking-wide text-[#334155]">
                      Chiều dài sơ đồ
                    </span>
                    <span className="font-mono text-lg font-extrabold leading-tight text-[#0F172A] tabular-nums">
                      {singleResult.length_m.toFixed(3)}{' '}
                      <span className="text-xs font-semibold text-[#64748B]">m</span>
                    </span>
                  </div>
                  <div className="h-9 w-px shrink-0 bg-[#E4E4E7]" />
                  <div className="flex flex-col min-w-0 max-w-[300px]">
                    <span className="text-[11px] font-bold uppercase tracking-wide text-[#334155]">
                      Số bộ trên sơ đồ
                    </span>
                    <span
                      title={Object.entries(singleResult.ratio)
                        .map(([k, v]) => `${k}:${v}`)
                        .join(' · ')}
                      className="truncate font-mono text-sm font-bold text-[#0F172A] tabular-nums"
                    >
                      {Object.entries(singleResult.ratio)
                        .map(([k, v]) => `${k}:${v}`)
                        .join(' · ')}{' '}
                      <span className="text-xs font-normal text-[#64748B]">({singleResult.total_sets} bộ)</span>
                    </span>
                  </div>
                  <div className="h-9 w-px shrink-0 bg-[#E4E4E7]" />
                  <div className="flex flex-col shrink-0">
                    <span className="text-[11px] font-bold uppercase tracking-wide text-[#334155]">
                      Thời gian xử lý
                    </span>
                    <span className="font-mono text-sm font-extrabold text-[#0F172A] tabular-nums">
                      {(singleResult.elapsed_sec / 60).toFixed(3)}{' '}
                      <span className="text-xs font-medium text-[#64748B]">phút</span>
                    </span>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  <span
                    className={`inline-flex shrink-0 items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-semibold ${
                      singleResult.validation.valid
                        ? 'border-[#059669]/25 bg-[#ECFDF5] text-[#059669]'
                        : 'border-[#DC2626]/30 bg-[#FEF2F2] text-[#DC2626]'
                    }`}
                  >
                    {singleResult.validation.valid ? (
                      <>
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Hợp lệ 100%
                      </>
                    ) : (
                      <>
                        <XCircle className="h-3.5 w-3.5" />
                        Vi phạm ({singleResult.validation.errors.length})
                      </>
                    )}
                  </span>

                  <button
                    type="button"
                    onClick={() => {
                      triggerFileDownload(
                        JSON.stringify(singleResult.official_output, null, 2),
                        `single_marker_${stemName}.json`,
                        'application/json'
                      );
                    }}
                    className="inline-flex h-7 shrink-0 items-center gap-1 rounded-md bg-[#0F172A] px-2.5 text-[11px] font-semibold text-white hover:bg-[#1E293B] cursor-pointer"
                  >
                    <Download className="h-3 w-3" />
                    <span>Xuất JSON</span>
                  </button>
                </div>
              </div>

              <MarkerSvgViewport
                W={inputData.W}
                maxTableLength={currentMaxTableMm}
                directionMode={singleResult.direction_mode}
                minGapMm={singleResult.min_gap_mm ?? 0}
                pieceAngles={singleResult.piece_angles}
                allSizes={availableSingleSizes}
                placements={singleResult.ui_placements}
                deletedPieces={singleDeleted}
                validation={singleResult.validation}
                validating={singleValidating}
                renesting={singleRenesting}
                exportLabel={`single_${stemName}`}
                onChangePlacements={updateSinglePlacements}
                onDeletePiece={(idx) => {
                  const target = singleResult.ui_placements[idx];
                  if (!target) return;
                  setSingleDeleted((prev) => [...prev, target]);
                  updateSinglePlacements(
                    singleResult.ui_placements.filter((_, i) => i !== idx),
                    true
                  );
                }}
                onRestoreDeleted={() => {
                  if (singleDeleted.length === 0) return;
                  const rest = singleDeleted;
                  setSingleDeleted([]);
                  updateSinglePlacements([...singleResult.ui_placements, ...rest], true);
                }}
                onRenestUnlocked={handleRenestSingle}
              />
            </>
          ) : (
            <div className="cad-surround flex flex-1 flex-col items-center justify-center p-6 text-center">
              <div className="max-w-md rounded-lg border border-[#E4E4E7] bg-white px-6 py-5 shadow-xs">
                <div className="mx-auto flex h-9 w-9 items-center justify-center rounded-md border border-[#E4E4E7] bg-[#F8FAFC] text-[#0F172A]">
                  <Layers className="h-4 w-4" />
                </div>
                <div className="mt-3 text-sm font-semibold text-[#0F172A]">
                  Giác 1 Sơ đồ theo số bộ từng cỡ (Yêu cầu phụ 1.3)
                </div>
                <p className="mt-1 text-xs text-[#64748B] leading-relaxed">
                  Thay vì lập kế hoạch cả đơn hàng, chế độ này giác riêng <strong className="text-[#0F172A]">1 sơ đồ</strong>{' '}
                  khi bạn tự nhập số bộ của từng cỡ (hoặc để phần mềm tự gợi ý) ở cột trái.
                </p>
                <button
                  type="button"
                  disabled={!inputData || singleRunning}
                  onClick={handleRunSingleMarker}
                  className="mt-4 inline-flex h-8 items-center gap-1.5 rounded-md bg-[#0F172A] px-4 text-xs font-semibold text-white hover:bg-[#1E293B] disabled:opacity-40 cursor-pointer"
                >
                  {singleRunning ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Layers className="h-3.5 w-3.5" />
                  )}
                  <span>Giác sơ đồ đơn</span>
                </button>
              </div>
            </div>
          )}
        </section>
      </main>

      {/* Global Drag-and-Drop Overlay */}
      {dragOver && (
        <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-white/80 backdrop-blur-xs">
          <div className="flex flex-col items-center gap-2 rounded-lg border-2 border-dashed border-[#0F172A] bg-white px-8 py-6 shadow-lg">
            <Upload className="h-6 w-6 text-[#0F172A]" />
            <div className="text-sm font-semibold text-[#0F172A]">Thả file JSON đơn hàng vào đây</div>
            <div className="text-xs text-[#64748B]">Tự động kiểm tra schema Vòng Chung kết</div>
          </div>
        </div>
      )}
    </div>
  );
}
