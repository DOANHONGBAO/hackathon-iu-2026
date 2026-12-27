import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  Layers,
  Loader2,
  Play,
  Square,
  TrendingUp,
  Upload,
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
import { EmptyCadBlueprint } from './components/EmptyCadBlueprint';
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
const SINGLE_TIME_PRESETS = [5, 15, 30, 60];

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
    <div className="flex items-center justify-between gap-3 px-4 py-2.5 bg-(--bg-subtle)">
      <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} className="shrink-0 overflow-visible">
        <polyline
          fill="none"
          stroke="var(--status-ok)"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={pts}
        />
      </svg>
      <div className="text-right num-tech text-[11px] leading-tight">
        <div className="font-bold text-(--status-ok)">+{delta.toFixed(2)}%</div>
        <div className="text-(--text-muted)">
          {minE.toFixed(2)}% → {history[history.length - 1].eff.toFixed(2)}%
        </div>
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
  const [maxSetsStr, setMaxSetsStr] = useState('6');
  const [maxTableStr, setMaxTableStr] = useState('8');
  const [tableLenUnit, setTableLenUnit] = useState<'m' | 'mm'>('m');
  const [minGapStr, setMinGapStr] = useState('0');
  const [maxTimeStr, setMaxTimeStr] = useState('60');
  const [singleMaxTimeStr, setSingleMaxTimeStr] = useState('15');

  // Tab 1: Cutting Plan state
  const [planRunning, setPlanRunning] = useState(false);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [stoppingPlan, setStoppingPlan] = useState(false);
  const [planProgress, setPlanProgress] = useState({ percent: 0, message: '', elapsed: 0 });
  const [liveBest, setLiveBest] = useState<LiveBestSnapshot | null>(null);
  const [planResult, setPlanResult] = useState<PlanRunResult | null>(null);
  const [planRunVersion, setPlanRunVersion] = useState(0);
  const [selectedPlanId, setSelectedPlanId] = useState<string | null>(null);
  const [selectedMarkerId, setSelectedMarkerId] = useState<number>(1);
  const [planError, setPlanError] = useState<string | null>(null);

  const runTokenRef = useRef(0);
  const activeJobIdRef = useRef<string | null>(null);
  const liveBestRef = useRef<LiveBestSnapshot | null>(null);
  const backupPlanRef = useRef<{
    result: PlanRunResult;
    planId: string | null;
    markerId: number;
  } | null>(null);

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
  const [singleRunVersion, setSingleRunVersion] = useState(0);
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
  const parseSingleMaxTimeSec = (s: string) => {
    if (!s.trim()) return 15;
    const n = Number.parseFloat(s);
    if (!Number.isFinite(n)) return 15;
    return Math.max(1, Math.min(300, Math.round(n)));
  };

  const currentMinGapMm = parseMinGap(minGapStr);
  const currentMaxTimeSec = parseMaxTimeSec(maxTimeStr);
  const currentSingleMaxTimeSec = parseSingleMaxTimeSec(singleMaxTimeStr);
  const currentMaxTableMm = parseTableLengthMm(maxTableStr, tableLenUnit);
  const isDefaultLimits =
    maxPliesStr.trim() === '80' &&
    maxSetsStr.trim() === '6' &&
    currentMaxTableMm === 8000;
  const isDefaultSingleLimits =
    maxSetsStr.trim() === '6' &&
    currentMaxTableMm === 8000;

  const normalizeOptIntOnBlur = (raw: string, setter: (v: string) => void) => {
    const trimmed = raw.trim();
    if (!trimmed) {
      setter('');
      return;
    }
    const n = Number.parseInt(trimmed, 10);
    setter(Number.isFinite(n) && n >= 1 ? String(n) : '');
  };

  const normalizeTableLenOnBlur = (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) {
      setMaxTableStr('');
      return;
    }
    const n = Number.parseFloat(trimmed);
    setMaxTableStr(Number.isFinite(n) && n > 0 ? String(n) : '');
  };

  const normalizeMinGapOnBlur = (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) {
      setMinGapStr('0');
      return;
    }
    setMinGapStr(String(parseMinGap(trimmed)));
  };

  const normalizeMaxTimeOnBlur = (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) {
      setMaxTimeStr('60');
      return;
    }
    setMaxTimeStr(String(parseMaxTimeSec(trimmed)));
  };

  const normalizeSingleMaxTimeOnBlur = (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) {
      setSingleMaxTimeStr('15');
      return;
    }
    setSingleMaxTimeStr(String(parseSingleMaxTimeSec(trimmed)));
  };

  useEffect(() => {
    if (!dsDropdownOpen) return;
    const onDoc = (e: MouseEvent) => {
      if (dsDropdownRef.current && !dsDropdownRef.current.contains(e.target as Node)) {
        setDsDropdownOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setDsDropdownOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDoc);
      document.removeEventListener('keydown', onKey);
    };
  }, [dsDropdownOpen]);

  const initForDataset = useCallback((summary: InputSummary) => {
    runTokenRef.current += 1;
    const prevJob = activeJobIdRef.current;
    activeJobIdRef.current = null;
    if (prevJob) {
      stopPlanRun(prevJob).catch(() => {});
    }
    backupPlanRef.current = null;
    liveBestRef.current = null;
    setPlanRunning(false);
    setStoppingPlan(false);
    setActiveJobId(null);
    setLiveBest(null);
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
    const myToken = ++runTokenRef.current;
    if (planResult) {
      backupPlanRef.current = {
        result: planResult,
        planId: selectedPlanId,
        markerId: selectedMarkerId,
      };
    }

    setPlanError(null);
    setPlanRunning(true);
    setStoppingPlan(false);
    setActiveJobId(null);
    activeJobIdRef.current = null;
    setLiveBest(null);
    liveBestRef.current = null;
    setPlanProgress({ percent: 5, message: 'Đang khởi tạo lập kế hoạch cắt...', elapsed: 0 });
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
      if (runTokenRef.current !== myToken) {
        stopPlanRun(job_id).catch(() => {});
        return;
      }
      activeJobIdRef.current = job_id;
      setActiveJobId(job_id);

      while (true) {
        const st = await fetchPlanStatus(job_id);
        if (runTokenRef.current !== myToken) return;
        setPlanProgress({ percent: st.percent, message: st.message, elapsed: st.elapsed_sec });
        if (st.live_best) {
          liveBestRef.current = st.live_best;
          setLiveBest(st.live_best);
        }
        if (st.status === 'completed' && st.result) {
          backupPlanRef.current = null;
          setPlanRunVersion((v) => v + 1);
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
        await new Promise((r) => setTimeout(r, 400));
        if (runTokenRef.current !== myToken) return;
      }
    } catch (err) {
      if (runTokenRef.current !== myToken) return;
      setPlanError(err instanceof Error ? err.message : 'Lỗi chạy tối ưu.');
      if (backupPlanRef.current) {
        const prev = backupPlanRef.current;
        setPlanResult(prev.result);
        setSelectedPlanId(prev.planId);
        setSelectedMarkerId(prev.markerId);
        backupPlanRef.current = null;
      }
    } finally {
      if (runTokenRef.current === myToken) {
        setPlanRunning(false);
        setStoppingPlan(false);
        setActiveJobId(null);
        activeJobIdRef.current = null;
      }
    }
  };

  const handleStopCuttingPlan = async () => {
    if (!planRunning || stoppingPlan) return;
    const hasLiveBest = liveBestRef.current?.best_efficiency_pct != null;

    if (!hasLiveBest) {
      // Abort early before any live solution arrived -> cancel backend job & immediately restore previous result
      runTokenRef.current += 1;
      const jid = activeJobIdRef.current;
      activeJobIdRef.current = null;
      if (jid) {
        stopPlanRun(jid).catch(() => {});
      }
      if (backupPlanRef.current) {
        const prev = backupPlanRef.current;
        backupPlanRef.current = null;
        setPlanResult(prev.result);
        setSelectedPlanId(prev.planId);
        setSelectedMarkerId(prev.markerId);
      }
      setPlanRunning(false);
      setStoppingPlan(false);
      setActiveJobId(null);
      setLiveBest(null);
      liveBestRef.current = null;
      setPlanError(null);
      return;
    }

    const jid = activeJobIdRef.current;
    if (!jid) return;
    setStoppingPlan(true);
    try {
      await stopPlanRun(jid);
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
        max_time_sec: currentSingleMaxTimeSec,
        time_limit_sec: currentSingleMaxTimeSec,
      });
      setSingleRunVersion((v) => v + 1);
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
      const frozenMaxTable = singleResult.applied_constraints
        ? singleResult.applied_constraints.max_table_length
        : currentMaxTableMm;
      const frozenMaxSets = singleResult.applied_constraints
        ? singleResult.applied_constraints.max_sets_per_marker
        : parseOptInt(maxSetsStr);
      try {
        const val = await validateMarkerLive({
          input: inputData,
          placements: nextPls,
          direction_mode: singleResult.direction_mode,
          max_table_length: frozenMaxTable,
          max_sets_per_marker: frozenMaxSets,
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
    const frozenMaxTable = singleResult.applied_constraints
      ? singleResult.applied_constraints.max_table_length
      : currentMaxTableMm;
    try {
      const res = await renestMarkerApi({
        input: inputData,
        placements: singleResult.ui_placements,
        locked_flags: singleResult.ui_placements.map((p) => p.locked),
        direction_mode: singleResult.direction_mode,
        max_table_length: frozenMaxTable,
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

  const singleAppliedMaxTable = singleResult
    ? singleResult.applied_constraints
      ? singleResult.applied_constraints.max_table_length
      : currentMaxTableMm
    : currentMaxTableMm;

  return (
    <div className="h-screen overflow-hidden flex flex-col bg-(--bg-canvas) text-(--text-primary)">
      <Header
        activeTab={activeTab}
        onTabChange={setActiveTab}
        team={team}
        onSaveTeam={async (cfg) => {
          const saved = await updateTeamConfig(cfg);
          setTeam(saved);
        }}
        serverOnline={serverOnline}
        datasetName={datasetName}
        fabricWidth={inputSummary?.W ?? null}
      />

      {/* 100vh Split-Pane CAD Layout */}
      <main className="flex-1 flex flex-col lg:flex-row min-h-0 overflow-hidden">
        {/* LEFT PARAMETER INSPECTOR (fixed 312px desktop, sticky CTA footer) */}
        <aside className="flex w-full lg:w-[312px] shrink-0 flex-col border-b lg:border-b-0 lg:border-r border-(--border-subtle) bg-(--bg-surface) min-h-0">
          <div className="flex-1 overflow-y-auto divide-y divide-(--border-subtle)">
            {/* Section 1: Dữ liệu đơn hàng */}
            <section className="px-3 py-2 space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[12px] font-semibold text-(--text-primary)">
                  Dữ liệu đơn hàng
                </span>
                {inputSummary && (
                  <span
                    title="Khổ vải cố định theo file dữ liệu JSON"
                    className="num-tech text-[11.5px] font-medium text-(--text-muted)"
                  >
                    W {inputSummary.W} mm
                  </span>
                )}
              </div>

              {/* Compact Dataset Dropdown + Upload */}
              <div className="flex items-center gap-1.5">
                <div ref={dsDropdownRef} className="relative flex-1 min-w-0">
                  <button
                    type="button"
                    aria-expanded={dsDropdownOpen}
                    onClick={() => setDsDropdownOpen((v) => !v)}
                    className="flex h-8 w-full items-center justify-between gap-2 rounded-md border border-(--border-default) bg-(--bg-subtle) px-2.5 text-left hover:border-(--border-strong) hover:bg-(--bg-hover) transition-colors cursor-pointer"
                  >
                    <span className="truncate num-tech text-xs font-semibold text-(--text-primary)">
                      {datasetName || 'Chọn bộ dữ liệu...'}
                    </span>
                    <ChevronDown className="h-3.5 w-3.5 shrink-0 text-(--text-muted)" />
                  </button>

                  {dsDropdownOpen && (
                    <div className="absolute left-0 top-full z-40 mt-1 max-h-64 w-72 overflow-y-auto rounded-md border border-(--border-default) bg-(--bg-surface) py-1 shadow-lg">
                      {datasets.map((d) => {
                        const sel = d.name === datasetName && !isCustomUpload;
                        return (
                          <button
                            key={d.name}
                            type="button"
                            onClick={() => loadDatasetByName(d.name)}
                            className={`flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left text-xs transition-colors cursor-pointer ${
                              sel
                                ? 'bg-(--selected-row-bg) font-semibold text-(--text-primary)'
                                : 'text-(--text-secondary) hover:bg-(--bg-hover) hover:text-(--text-primary)'
                            }`}
                          >
                            <div className="flex items-center gap-1.5 min-w-0">
                              <Check className={`h-3 w-3 shrink-0 text-(--accent) ${sel ? 'opacity-100' : 'opacity-0'}`} />
                              <span className="truncate num-tech">{d.name}</span>
                            </div>
                            <span className="shrink-0 num-tech text-[10.5px] text-(--text-muted)">
                              W {d.W} · {d.total_order} SP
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
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-(--border-default) bg-(--bg-surface) text-(--text-secondary) hover:border-(--border-strong) hover:bg-(--bg-hover) hover:text-(--text-primary) transition-colors cursor-pointer"
                >
                  <Upload className="h-3.5 w-3.5" />
                </button>
              </div>

              {/* Adaptive Order Display: horizontal table for <=5 short sizes, adaptive grid for many or long/special-char sizes */}
              {inputSummary &&
                (useCompactOrderTable ? (
                  <div className="overflow-hidden rounded-md border border-(--border-subtle)">
                    <table className="w-full text-center num-tech text-xs">
                      <thead>
                        <tr className="border-b border-(--border-subtle) bg-(--bg-subtle) text-[11px] text-(--text-secondary)">
                          {inputSummary.active_sizes.map((s) => (
                            <th key={s} className="py-1 font-medium">
                              {s}
                            </th>
                          ))}
                          <th className="border-l border-(--border-subtle) py-1 font-semibold text-(--text-primary)">
                            Tổng
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr className="bg-(--bg-surface) font-semibold text-(--text-primary)">
                          {inputSummary.active_sizes.map((s) => (
                            <td key={s} className="py-1">
                              {inputSummary.order[s]}
                            </td>
                          ))}
                          <td className="border-l border-(--border-subtle) py-1 font-bold text-(--text-primary)">
                            {inputSummary.total_order}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="rounded-md border border-(--border-subtle) bg-(--bg-subtle) p-2 space-y-1.5">
                    <div className="flex items-center justify-between text-[11px] font-medium text-(--text-secondary)">
                      <span>{inputSummary.active_sizes.length} cỡ đặt cắt</span>
                      <span className="num-tech font-semibold text-(--text-primary)">
                        Tổng: {inputSummary.total_order} SP
                      </span>
                    </div>
                    <div
                      className={`max-h-36 overflow-y-auto grid gap-1 num-tech text-xs ${
                        maxActiveSizeLen > 7 ? 'grid-cols-2' : 'grid-cols-3'
                      }`}
                    >
                      {inputSummary.active_sizes.map((s) => (
                        <div
                          key={s}
                          title={`${s}: ${inputSummary.order[s]} sản phẩm`}
                          className="flex items-center justify-between gap-1.5 rounded border border-(--border-subtle) bg-(--bg-surface) px-2 py-1"
                        >
                          <span className="truncate font-medium text-(--text-secondary)">{s}</span>
                          <span className="shrink-0 font-semibold text-(--text-primary)">
                            {inputSummary.order[s]}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
            </section>

            {/* Section 2: Chiều hướng giác & Góc xoay từng chi tiết */}
            <section className="px-3 py-2 space-y-1.5">
              <span className="block text-[12px] font-semibold text-(--text-primary)">
                Chiều hướng giác
              </span>
              <div className="grid grid-cols-3 gap-0.5 rounded-md border border-(--border-default) bg-(--selected-track-bg) p-0.5">
                {DIRECTION_TILES.map((opt) => {
                  const active = directionMode === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      title={opt.desc}
                      onClick={() => setDirectionMode(opt.value)}
                      className={`h-7 rounded-[4px] px-1.5 text-center text-xs transition-colors cursor-pointer ${
                        active
                          ? 'border border-(--border-default) bg-(--selected-tab-bg) font-semibold text-(--text-primary) shadow-[0_1px_1px_rgba(17,24,39,0.05)]'
                          : 'border border-transparent font-medium text-(--text-secondary) hover:text-(--text-primary)'
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>

              {/* Per-Piece Rotation Angle Configurator (ONLY in 'free_180' mode — flat disclosure, no card-in-card) */}
              {directionMode === 'free_180' && (
                <div className="border-t border-(--border-subtle) pt-1.5">
                  <button
                    type="button"
                    aria-expanded={pieceAnglesOpen}
                    onClick={() => setPieceAnglesOpen((v) => !v)}
                    className="-mx-1 flex h-7 w-[calc(100%+8px)] items-center justify-between rounded px-1 text-left hover:bg-(--bg-subtle) transition-colors cursor-pointer"
                  >
                    <span className="inline-flex items-center gap-1 text-[11.5px] font-medium text-(--text-secondary)">
                      {pieceAnglesOpen ? (
                        <ChevronDown className="h-3.5 w-3.5 text-(--text-muted)" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 text-(--text-muted)" />
                      )}
                      <span>Góc từng chi tiết</span>
                    </span>
                    <span
                      className={
                        lockedAngleCount > 0
                          ? 'rounded border border-(--selected-chip-bd) bg-(--selected-chip-bg) px-1.5 py-px num-tech text-[10.5px] font-semibold text-(--text-primary)'
                          : 'text-[11px] font-medium text-(--text-muted)'
                      }
                    >
                      {lockedAngleCount > 0 ? `Khóa ${lockedAngleCount}` : 'Tự do'}
                    </span>
                  </button>

                  {pieceAnglesOpen && (
                    <div className="mt-1.5 space-y-1.5">
                      <div className="flex items-center justify-end gap-1">
                        <button
                          type="button"
                          onClick={() => setAllPieceAngles('free')}
                          className="h-6 rounded border border-(--border-default) bg-(--bg-surface) px-2 text-[11px] font-medium text-(--text-secondary) hover:border-(--border-strong) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer"
                        >
                          Đặt lại
                        </button>
                        <button
                          type="button"
                          onClick={() => setAllPieceAngles(0)}
                          className="h-6 rounded border border-(--border-default) bg-(--bg-surface) px-2 num-tech text-[11px] font-semibold text-(--text-primary) hover:border-(--border-strong) hover:bg-(--bg-hover) cursor-pointer"
                        >
                          Hết 0°
                        </button>
                        <button
                          type="button"
                          onClick={() => setAllPieceAngles(180)}
                          className="h-6 rounded border border-(--border-default) bg-(--bg-surface) px-2 num-tech text-[11px] font-semibold text-(--text-primary) hover:border-(--border-strong) hover:bg-(--bg-hover) cursor-pointer"
                        >
                          Hết 180°
                        </button>
                      </div>

                      <div className="max-h-44 overflow-y-auto divide-y divide-(--border-subtle) border-t border-b border-(--border-subtle)">
                        {pieceCatalog.map((item) => {
                          const cur = pieceAngles[item.id];
                          const modeVal: 'free' | 0 | 180 = cur === 0 ? 0 : cur === 180 ? 180 : 'free';
                          const isLocked = modeVal !== 'free';
                          return (
                            <div
                              key={item.id}
                              className={`flex items-center justify-between gap-2 px-1.5 py-1 ${
                                isLocked ? 'bg-(--selected-row-bg)' : 'bg-(--bg-surface)'
                              }`}
                            >
                              <span className="truncate num-tech text-xs font-semibold text-(--text-primary)">
                                {item.id}
                              </span>
                              <div className="inline-flex shrink-0 rounded border border-(--border-default) bg-(--selected-track-bg) p-0.5 num-tech text-[10.5px]">
                                {(['free', 0, 180] as const).map((opt) => {
                                  const active = modeVal === opt;
                                  return (
                                    <button
                                      key={String(opt)}
                                      type="button"
                                      onClick={() => setAngleForPiece(item.id, opt)}
                                      className={`rounded-[3px] px-1.5 py-0.5 font-semibold transition-colors cursor-pointer ${
                                        active
                                          ? opt === 'free'
                                            ? 'bg-(--selected-tab-bg) text-(--text-primary) shadow-[0_1px_1px_rgba(17,24,39,0.05)]'
                                            : 'bg-(--selected-chip-bg) text-(--text-primary) ring-1 ring-inset ring-(--selected-chip-bd)'
                                          : 'text-(--text-muted) hover:text-(--text-primary)'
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
              <section className="px-3 py-2 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12px] font-semibold text-(--text-primary)">
                    Giới hạn cắt
                  </span>
                  {!isDefaultLimits && (
                    <button
                      type="button"
                      onClick={() => {
                        setMaxPliesStr('80');
                        setMaxSetsStr('6');
                        setTableLenUnit('m');
                        setMaxTableStr('8');
                      }}
                      className="text-[11px] font-medium text-(--accent) hover:underline cursor-pointer"
                    >
                      Đặt lại
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="mb-1 block text-[11.5px] font-medium text-(--text-secondary)">
                      Lớp tối đa / bàn
                    </label>
                    <input
                      type="number"
                      min={1}
                      aria-label="Lớp tối đa trên một bàn trải"
                      value={maxPliesStr}
                      onChange={(e) => setMaxPliesStr(e.target.value)}
                      onBlur={(e) => normalizeOptIntOnBlur(e.target.value, setMaxPliesStr)}
                      placeholder="Không giới hạn"
                      className="h-8 w-full rounded-md border border-(--border-default) bg-(--bg-surface) px-2.5 num-tech text-[13px] font-semibold text-(--text-primary) placeholder:font-sans placeholder:text-[11.5px] placeholder:font-normal placeholder:text-(--text-muted) hover:border-(--border-strong) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-[11.5px] font-medium text-(--text-secondary)">
                      Bộ / sơ đồ
                    </label>
                    <input
                      type="number"
                      min={1}
                      aria-label="Số bộ tối đa trên một sơ đồ"
                      value={maxSetsStr}
                      onChange={(e) => setMaxSetsStr(e.target.value)}
                      onBlur={(e) => normalizeOptIntOnBlur(e.target.value, setMaxSetsStr)}
                      placeholder="Tự động"
                      className="h-8 w-full rounded-md border border-(--border-default) bg-(--bg-surface) px-2.5 num-tech text-[13px] font-semibold text-(--text-primary) placeholder:font-sans placeholder:text-[11.5px] placeholder:font-normal placeholder:text-(--text-muted) hover:border-(--border-strong) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                    />
                  </div>

                  <div className="col-span-2">
                    <label className="mb-1 block text-[11.5px] font-medium text-(--text-secondary)">
                      Dài bàn tối đa
                    </label>
                    <div className="flex h-8 w-full overflow-hidden rounded-md border border-(--border-default) bg-(--bg-surface) hover:border-(--border-strong) focus-within:border-(--accent) focus-within:ring-2 focus-within:ring-(--accent-ring)">
                      <input
                        type="number"
                        min={tableLenUnit === 'm' ? 0.5 : 500}
                        step={tableLenUnit === 'm' ? 0.5 : 100}
                        aria-label={`Chiều dài bàn cắt tối đa (${tableLenUnit})`}
                        value={maxTableStr}
                        onChange={(e) => setMaxTableStr(e.target.value)}
                        onBlur={(e) => normalizeTableLenOnBlur(e.target.value)}
                        placeholder="Không giới hạn"
                        className="min-w-0 flex-1 bg-transparent px-2.5 num-tech text-[13px] font-semibold text-(--text-primary) placeholder:font-sans placeholder:text-[11.5px] placeholder:font-normal placeholder:text-(--text-muted) focus:outline-none"
                      />
                      <div className="flex shrink-0 items-center gap-0.5 border-l border-(--border-subtle) bg-(--selected-track-bg) p-0.5">
                        {(['m', 'mm'] as const).map((u) => (
                          <button
                            key={u}
                            type="button"
                            onClick={() => switchTableLenUnit(u)}
                            className={`h-full rounded-[3px] px-2 num-tech text-[11px] font-semibold leading-none transition-colors cursor-pointer ${
                              tableLenUnit === u
                                ? 'border border-(--border-default) bg-(--selected-tab-bg) text-(--text-primary) shadow-[0_1px_1px_rgba(17,24,39,0.05)]'
                                : 'border border-transparent text-(--text-muted) hover:text-(--text-primary)'
                            }`}
                          >
                            {u}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>

                {/* Compact 3-column hairline strip of Auto-Proposed / Applied Limits (Spec 3.1 & 3.2) */}
                {planResult && (
                  <div className="grid grid-cols-3 divide-x divide-(--border-subtle) rounded-md border border-(--border-subtle) bg-(--bg-subtle)">
                    {[
                      {
                        label: 'Lớp',
                        item: planResult.proposed_limits.max_plies_per_spread,
                        val: `${planResult.proposed_limits.max_plies_per_spread.value} lớp`,
                        tip: `Lớp tối đa / bàn: ${planResult.proposed_limits.max_plies_per_spread.value} (${
                          planResult.proposed_limits.max_plies_per_spread.user_specified ? 'Đã nhập' : 'Đề xuất'
                        })`,
                      },
                      {
                        label: 'Bộ',
                        item: planResult.proposed_limits.max_sets_per_marker,
                        val: `${planResult.proposed_limits.max_sets_per_marker.value} bộ`,
                        tip: `Bộ tối đa / sơ đồ: ${planResult.proposed_limits.max_sets_per_marker.value} (${
                          planResult.proposed_limits.max_sets_per_marker.user_specified ? 'Đã nhập' : 'Đề xuất'
                        })`,
                      },
                      {
                        label: 'Bàn',
                        item: planResult.proposed_limits.max_table_length,
                        val: `${Number((planResult.proposed_limits.max_table_length.value / 1000).toFixed(2))} m`,
                        tip: `Chiều dài bàn cắt: ${Math.round(
                          planResult.proposed_limits.max_table_length.value
                        ).toLocaleString('en-US')} mm (${
                          planResult.proposed_limits.max_table_length.user_specified ? 'Đã nhập' : 'Đề xuất'
                        })`,
                      },
                    ].map((col) => (
                      <div key={col.label} title={col.tip} className="min-w-0 px-2 py-1">
                        <div className="flex items-center justify-between gap-1 text-[10px] leading-tight">
                          <span className="truncate font-medium text-(--text-muted)">{col.label}</span>
                          <span
                            className={`shrink-0 font-medium ${
                              col.item.user_specified ? 'text-(--text-muted)' : 'text-(--status-ok)'
                            }`}
                          >
                            {col.item.user_specified ? 'Nhập' : 'Đề xuất'}
                          </span>
                        </div>
                        <div className="mt-0.5 truncate num-tech text-[12px] font-semibold leading-tight text-(--text-primary)">
                          {col.val}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {planError && (
                  <div className="rounded-md border border-(--status-err-bd) bg-(--status-err-bg) px-2.5 py-2 text-xs text-(--status-err)">
                    {planError}
                  </div>
                )}
              </section>
            ) : (
              /* Tab 2 Sidebar Section: Single-Marker Ratio */
              <section className="px-3 py-2 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12px] font-semibold text-(--text-primary)">
                    Số bộ từng cỡ
                  </span>
                  {!isDefaultSingleLimits && (
                    <button
                      type="button"
                      onClick={() => {
                        setMaxSetsStr('6');
                        setTableLenUnit('m');
                        setMaxTableStr('8');
                      }}
                      className="text-[11px] font-medium text-(--accent) hover:underline cursor-pointer"
                    >
                      Đặt lại
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-0.5 rounded-md border border-(--border-default) bg-(--selected-track-bg) p-0.5">
                  <button
                    type="button"
                    onClick={() => setSingleMode('auto_suggest')}
                    className={`h-7 rounded-[4px] text-xs transition-colors cursor-pointer ${
                      singleMode === 'auto_suggest'
                        ? 'border border-(--border-default) bg-(--selected-tab-bg) font-semibold text-(--text-primary) shadow-[0_1px_1px_rgba(17,24,39,0.05)]'
                        : 'border border-transparent font-medium text-(--text-secondary) hover:text-(--text-primary)'
                    }`}
                  >
                    Tự gợi ý
                  </button>
                  <button
                    type="button"
                    onClick={() => setSingleMode('user_input')}
                    className={`h-7 rounded-[4px] text-xs transition-colors cursor-pointer ${
                      singleMode === 'user_input'
                        ? 'border border-(--border-default) bg-(--selected-tab-bg) font-semibold text-(--text-primary) shadow-[0_1px_1px_rgba(17,24,39,0.05)]'
                        : 'border border-transparent font-medium text-(--text-secondary) hover:text-(--text-primary)'
                    }`}
                  >
                    Tự nhập
                  </button>
                </div>

                {singleMode === 'user_input' && availableSingleSizes.length > 0 && (
                  <div className={`max-h-44 overflow-y-auto grid ${singleRatioGridCols} gap-1.5 pr-0.5`}>
                    {availableSingleSizes.map((sz) => (
                      <div key={sz} className="space-y-1 min-w-0">
                        <label
                          title={sz}
                          className="block truncate text-center num-tech text-[11.5px] font-semibold text-(--text-secondary)"
                        >
                          {sz}
                        </label>
                        <input
                          type="number"
                          min={0}
                          value={singleRatio[sz] ?? 0}
                          onChange={(e) =>
                            setSingleRatio((prev) => ({
                              ...prev,
                              [sz]: Math.max(0, Number.parseInt(e.target.value, 10) || 0),
                            }))
                          }
                          className="h-8 w-full rounded-md border border-(--border-default) bg-(--bg-surface) px-1.5 text-center num-tech text-[13px] font-semibold text-(--text-primary) hover:border-(--border-strong) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                        />
                      </div>
                    ))}
                  </div>
                )}

                {singleMode === 'auto_suggest' && singleResult && (
                  <div className="flex items-center justify-between rounded-md border border-(--border-subtle) bg-(--bg-subtle) px-2.5 py-1.5 text-xs">
                    <span className="truncate num-tech text-(--text-primary)">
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
                      className="shrink-0 pl-2 font-medium text-(--accent) hover:underline cursor-pointer"
                    >
                      Sửa
                    </button>
                  </div>
                )}

                <div className="grid grid-cols-2 gap-2">
                  <div className="col-span-2">
                    <label className="mb-1 block text-[11.5px] font-medium text-(--text-secondary)">
                      Bộ tối đa
                    </label>
                    <input
                      type="number"
                      min={1}
                      aria-label="Số bộ tối đa trên một sơ đồ"
                      value={maxSetsStr}
                      onChange={(e) => setMaxSetsStr(e.target.value)}
                      onBlur={(e) => normalizeOptIntOnBlur(e.target.value, setMaxSetsStr)}
                      placeholder="Tự động"
                      className="h-8 w-full rounded-md border border-(--border-default) bg-(--bg-surface) px-2.5 num-tech text-[13px] font-semibold text-(--text-primary) placeholder:font-sans placeholder:text-[11.5px] placeholder:font-normal placeholder:text-(--text-muted) hover:border-(--border-strong) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                    />
                  </div>

                  <div className="col-span-2">
                    <label className="mb-1 block text-[11.5px] font-medium text-(--text-secondary)">
                      Dài bàn tối đa
                    </label>
                    <div className="flex h-8 w-full overflow-hidden rounded-md border border-(--border-default) bg-(--bg-surface) hover:border-(--border-strong) focus-within:border-(--accent) focus-within:ring-2 focus-within:ring-(--accent-ring)">
                      <input
                        type="number"
                        min={tableLenUnit === 'm' ? 0.5 : 500}
                        step={tableLenUnit === 'm' ? 0.5 : 100}
                        aria-label={`Chiều dài bàn cắt tối đa (${tableLenUnit})`}
                        value={maxTableStr}
                        onChange={(e) => setMaxTableStr(e.target.value)}
                        onBlur={(e) => normalizeTableLenOnBlur(e.target.value)}
                        placeholder="Không giới hạn"
                        className="min-w-0 flex-1 bg-transparent px-2.5 num-tech text-[13px] font-semibold text-(--text-primary) placeholder:font-sans placeholder:text-[11.5px] placeholder:font-normal placeholder:text-(--text-muted) focus:outline-none"
                      />
                      <div className="flex shrink-0 items-center gap-0.5 border-l border-(--border-subtle) bg-(--selected-track-bg) p-0.5">
                        {(['m', 'mm'] as const).map((u) => (
                          <button
                            key={u}
                            type="button"
                            onClick={() => switchTableLenUnit(u)}
                            className={`h-full rounded-[3px] px-2 num-tech text-[11px] font-semibold leading-none transition-colors cursor-pointer ${
                              tableLenUnit === u
                                ? 'border border-(--border-default) bg-(--selected-tab-bg) text-(--text-primary) shadow-[0_1px_1px_rgba(17,24,39,0.05)]'
                                : 'border border-transparent text-(--text-muted) hover:text-(--text-primary)'
                            }`}
                          >
                            {u}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>

                {singleError && (
                  <div className="rounded-md border border-(--status-err-bd) bg-(--status-err-bg) px-2.5 py-2 text-xs text-(--status-err)">
                    {singleError}
                  </div>
                )}
              </section>
            )}

            {/* Section 4: Hyperparameters (Khoảng cách giác + Thời gian chạy tối đa) */}
            <section className="px-3 py-2 space-y-2">
              <div className="space-y-1">
                <span className="block text-[12px] font-semibold text-(--text-primary)">
                  Khoảng cách giác
                </span>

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
                      onBlur={(e) => normalizeMinGapOnBlur(e.target.value)}
                      placeholder="0"
                      className="h-8 w-full rounded-md border border-(--border-default) bg-(--bg-surface) pl-2.5 pr-8 num-tech text-[13px] font-semibold text-(--text-primary) hover:border-(--border-strong) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                    />
                    <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 num-tech text-[11px] text-(--text-muted)">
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
                          className={`h-8 min-w-[30px] rounded-md border px-2 num-tech text-xs font-semibold transition-colors cursor-pointer ${
                            active
                              ? 'border-(--selected-chip-bd) bg-(--selected-chip-bg) text-(--text-primary)'
                              : 'border-(--border-default) bg-(--bg-surface) text-(--text-secondary) hover:border-(--border-strong) hover:bg-(--bg-hover) hover:text-(--text-primary)'
                          }`}
                        >
                          {g}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {activeTab === 'cutting_plan' ? (
                <div className="space-y-1 border-t border-(--border-subtle) pt-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[12px] font-semibold text-(--text-primary)">
                      Thời gian tối đa
                    </span>
                    {!TIME_PRESETS.includes(currentMaxTimeSec) && currentMaxTimeSec > 60 && (
                      <span className="num-tech text-[11px] text-(--text-muted)">
                        = {formatDurationBadge(currentMaxTimeSec)}
                      </span>
                    )}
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
                        onBlur={(e) => normalizeMaxTimeOnBlur(e.target.value)}
                        placeholder="60"
                        className="h-8 w-full rounded-md border border-(--border-default) bg-(--bg-surface) pl-2.5 pr-6 num-tech text-[13px] font-semibold text-(--text-primary) hover:border-(--border-strong) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                      />
                      <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 num-tech text-[11px] text-(--text-muted)">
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
                            className={`h-8 rounded-md border px-2 num-tech text-[11px] font-semibold transition-colors cursor-pointer ${
                              active
                                ? 'border-(--selected-chip-bd) bg-(--selected-chip-bg) text-(--text-primary)'
                                : 'border-(--border-default) bg-(--bg-surface) text-(--text-secondary) hover:border-(--border-strong) hover:bg-(--bg-hover) hover:text-(--text-primary)'
                            }`}
                          >
                            {sec < 60 ? `${sec}s` : `${sec / 60}p`}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              ) : (
                <div className="space-y-1 border-t border-(--border-subtle) pt-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[12px] font-semibold text-(--text-primary)">
                      Thời gian tối đa
                    </span>
                    {!SINGLE_TIME_PRESETS.includes(currentSingleMaxTimeSec) &&
                      currentSingleMaxTimeSec > 60 && (
                        <span className="num-tech text-[11px] text-(--text-muted)">
                          = {formatDurationBadge(currentSingleMaxTimeSec)}
                        </span>
                      )}
                  </div>

                  <div className="flex items-center gap-1.5">
                    <div className="relative flex-1">
                      <input
                        type="number"
                        min={1}
                        max={300}
                        step={5}
                        aria-label="Thời gian chạy giác sơ đồ đơn tối đa (giây)"
                        value={singleMaxTimeStr}
                        onChange={(e) => setSingleMaxTimeStr(e.target.value)}
                        onBlur={(e) => normalizeSingleMaxTimeOnBlur(e.target.value)}
                        placeholder="15"
                        className="h-8 w-full rounded-md border border-(--border-default) bg-(--bg-surface) pl-2.5 pr-6 num-tech text-[13px] font-semibold text-(--text-primary) hover:border-(--border-strong) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                      />
                      <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 num-tech text-[11px] text-(--text-muted)">
                        s
                      </span>
                    </div>

                    <div className="flex shrink-0 items-center gap-1">
                      {SINGLE_TIME_PRESETS.map((sec) => {
                        const active = currentSingleMaxTimeSec === sec;
                        return (
                          <button
                            key={sec}
                            type="button"
                            onClick={() => setSingleMaxTimeStr(String(sec))}
                            className={`h-8 rounded-md border px-2 num-tech text-[11px] font-semibold transition-colors cursor-pointer ${
                              active
                                ? 'border-(--selected-chip-bd) bg-(--selected-chip-bg) text-(--text-primary)'
                                : 'border-(--border-default) bg-(--bg-surface) text-(--text-secondary) hover:border-(--border-strong) hover:bg-(--bg-hover) hover:text-(--text-primary)'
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

          {/* Sticky Primary Action Footer at Bottom of Sidebar (SINGLE Accent CTA) */}
          <div className="relative shrink-0 border-t border-(--border-subtle) bg-(--bg-surface) px-3 py-2">
            {activeTab === 'cutting_plan' && planRunning && (
              <div className="pointer-events-none absolute inset-x-0 top-0 h-[2px] bg-(--border-subtle) overflow-hidden">
                <div
                  className="h-full bg-(--accent) transition-all duration-300"
                  style={{ width: `${Math.max(5, planProgress.percent)}%` }}
                />
              </div>
            )}

            {activeTab === 'cutting_plan' ? (
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={!inputData || planRunning}
                  onClick={handleRunCuttingPlan}
                  className="flex h-9 flex-1 items-center justify-center gap-2 rounded-md bg-(--accent) px-3 text-xs font-semibold text-white hover:bg-(--accent-hover) active:bg-(--accent-active) disabled:cursor-not-allowed disabled:opacity-45 transition-colors cursor-pointer"
                >
                  {planRunning ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Play className="h-3.5 w-3.5 fill-current" />
                  )}
                  <span>{planRunning ? 'Đang tối ưu...' : 'Chạy tối ưu kế hoạch cắt'}</span>
                </button>
                {planRunning && (
                  <button
                    type="button"
                    disabled={stoppingPlan}
                    onClick={handleStopCuttingPlan}
                    title={
                      liveBest?.best_efficiency_pct != null
                        ? 'Dừng sớm và chốt ngay 3 phương án tốt nhất hiện có'
                        : 'Hủy lượt chạy hiện tại và khôi phục kết quả trước đó'
                    }
                    className="inline-flex h-9 shrink-0 items-center gap-1 rounded-md border border-(--status-err-bd) bg-(--status-err-bg) px-2.5 text-xs font-semibold text-(--status-err) hover:bg-[#FEE2E2] disabled:opacity-50 transition-colors cursor-pointer"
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
                className="flex h-9 w-full items-center justify-center gap-2 rounded-md bg-(--accent) px-3 text-xs font-semibold text-white hover:bg-(--accent-hover) active:bg-(--accent-active) disabled:cursor-not-allowed disabled:opacity-45 transition-colors cursor-pointer"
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
        <section className="flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden bg-(--bg-canvas)">
          {activeTab === 'cutting_plan' ? (
            planRunning ? (
              /* Flat Hairline Live Telemetry Observer (always shown on run 1, 2, ..., N) */
              <div className="cad-surround flex flex-1 flex-col items-center justify-center p-6">
                <div className="w-full max-w-xl rounded-md border border-(--border-default) bg-(--bg-surface) overflow-hidden divide-y divide-(--border-subtle)">
                  {/* Header + Thin Progress Strip */}
                  <div className="px-4 py-3 space-y-2.5">
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded border border-(--border-default) bg-(--bg-subtle) text-(--accent)">
                          <TrendingUp className="h-3.5 w-3.5" />
                        </div>
                        <div className="min-w-0">
                          <div className="truncate text-[13px] font-semibold text-(--text-primary)">
                            Đang tối ưu kế hoạch cắt · <span className="num-tech">{datasetName}</span>
                          </div>
                          <div className="truncate text-[11.5px] text-(--text-muted)">
                            {liveBest?.phase_code === 'finalizing' ||
                            liveBest?.phase_code === 'milp' ||
                            planProgress.percent >= 90
                              ? liveBest?.phase_label || 'Đang tổng hợp 3 phương án tối ưu...'
                              : liveBest?.phase_label || planProgress.message}
                          </div>
                        </div>
                      </div>
                      <div className="shrink-0 text-right num-tech">
                        <div className="text-[13px] font-semibold text-(--text-primary)">
                          {planProgress.elapsed.toFixed(1)}s{' '}
                          <span className="text-[11px] font-normal text-(--text-muted)">
                            / {currentMaxTimeSec}s
                          </span>
                        </div>
                        <div className="text-[11px] text-(--text-muted)">{planProgress.percent}%</div>
                      </div>
                    </div>

                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-(--border-subtle)">
                      <div
                        className="h-full rounded-full bg-(--accent) transition-all duration-300"
                        style={{ width: `${Math.max(5, planProgress.percent)}%` }}
                      />
                    </div>
                  </div>

                  {/* Flat Hairline-Divided 4 KPI Strip (no nested cards) */}
                  <div className="grid grid-cols-4 divide-x divide-(--border-subtle)">
                    <div className="px-3.5 py-2.5">
                      <div className="text-[11px] font-medium text-(--text-secondary)">
                        Hiệu suất tốt nhất
                      </div>
                      <div className="mt-1 num-tech text-[19px] font-bold leading-none text-(--status-ok)">
                        {liveBest?.best_efficiency_pct != null
                          ? `${liveBest.best_efficiency_pct.toFixed(2)}%`
                          : '—'}
                      </div>
                    </div>
                    <div className="px-3.5 py-2.5">
                      <div className="text-[11px] font-medium text-(--text-secondary)">
                        Tổng lượng vải
                      </div>
                      <div className="mt-1 num-tech text-[15px] font-bold leading-none text-(--text-primary)">
                        {liveBest?.best_fabric_m != null
                          ? `${liveBest.best_fabric_m.toFixed(2)} m`
                          : '—'}
                      </div>
                    </div>
                    <div className="px-3.5 py-2.5">
                      <div className="text-[11px] font-medium text-(--text-secondary)">Số sơ đồ</div>
                      <div className="mt-1 num-tech text-[15px] font-bold leading-none text-(--text-primary)">
                        {liveBest?.best_num_markers != null ? liveBest.best_num_markers : '—'}
                      </div>
                    </div>
                    <div className="px-3.5 py-2.5">
                      <div className="text-[11px] font-medium text-(--text-secondary)">Đã đánh giá</div>
                      <div className="mt-1 num-tech text-[13px] font-semibold leading-tight text-(--text-primary)">
                        {liveBest ? `${liveBest.mixes_tested} phối` : '—'}
                        {liveBest && (
                          <span className="block text-[10.5px] font-normal text-(--text-muted)">
                            {liveBest.jobs_completed} lượt
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  {liveBest && liveBest.history.length >= 2 && (
                    <LiveSparkline history={liveBest.history} />
                  )}

                  {liveBest && liveBest.best_markers_preview.length > 0 && (
                    <div className="px-4 py-2.5 space-y-1.5">
                      <div className="text-[11px] font-medium text-(--text-secondary)">
                        Phương án tạm thời tốt nhất
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {liveBest.best_markers_preview.map((item, i) => (
                          <span
                            key={i}
                            className="rounded border border-(--border-subtle) bg-(--bg-subtle) px-2 py-0.5 num-tech text-[11px] font-medium text-(--text-primary)"
                          >
                            {item}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ) : planResult && selectedPlan && inputData ? (
              <>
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
                  fitResetKey={planRunVersion}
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
            ) : (
              /* Real-scale CAD Blueprint Empty State (zero duplicate Primary CTA) */
              <EmptyCadBlueprint
                mode="cutting_plan"
                datasetName={datasetName}
                inputSummary={inputSummary}
                maxTableLengthMm={currentMaxTableMm}
                directionMode={directionMode}
                minGapMm={currentMinGapMm}
              />
            )
          ) : /* TAB 2: Single Marker Hero Workspace */
          singleResult && inputData ? (
            <>
              {/* Flat 46px Single-Row KPI Ribbon matching HeroMetricsBar */}
              <div className="h-[46px] shrink-0 border-b border-(--border-subtle) bg-(--bg-surface) px-3.5 flex items-center justify-between gap-3">
                <div className="flex min-w-0 items-center gap-3.5">
                  <div className="flex shrink-0 flex-col leading-none">
                    <span className="text-[11px] font-medium text-(--text-secondary)">
                      Hiệu suất giác
                    </span>
                    <span className="mt-0.5 num-tech text-[20px] font-bold leading-none text-(--status-ok)">
                      {singleResult.efficiency_pct.toFixed(2)}%
                    </span>
                  </div>
                  <div className="h-7 w-px shrink-0 bg-(--border-subtle)" />
                  <div className="flex shrink-0 flex-col leading-none">
                    <span className="text-[11px] font-medium text-(--text-secondary)">
                      Chiều dài sơ đồ
                    </span>
                    <span className="mt-1 num-tech text-[14px] font-bold leading-none text-(--text-primary)">
                      {singleResult.length_m.toFixed(3)}
                      <span className="ml-0.5 text-[11px] font-normal text-(--text-muted)">m</span>
                    </span>
                  </div>
                  <div className="h-7 w-px shrink-0 bg-(--border-subtle)" />
                  <div className="flex min-w-0 max-w-[300px] flex-col leading-none">
                    <span className="text-[11px] font-medium text-(--text-secondary)">
                      Số bộ trên sơ đồ
                    </span>
                    <span
                      title={Object.entries(singleResult.ratio)
                        .map(([k, v]) => `${k}:${v}`)
                        .join(' · ')}
                      className="mt-1 truncate num-tech text-[13px] font-semibold leading-none text-(--text-primary)"
                    >
                      {Object.entries(singleResult.ratio)
                        .map(([k, v]) => `${k}:${v}`)
                        .join(' · ')}{' '}
                      <span className="font-sans text-[11px] font-normal text-(--text-muted)">
                        ({singleResult.total_sets} bộ)
                      </span>
                    </span>
                  </div>
                  <div className="h-7 w-px shrink-0 bg-(--border-subtle)" />
                  <div
                    className="flex shrink-0 flex-col leading-none"
                    title={`Thời gian xử lý: ${singleResult.elapsed_sec.toFixed(2)} giây`}
                  >
                    <span className="text-[11px] font-medium text-(--text-secondary)">Thời gian</span>
                    <span className="mt-1 num-tech text-[14px] font-bold leading-none text-(--text-primary)">
                      {(singleResult.elapsed_sec / 60).toFixed(3)}
                      <span className="ml-1 font-sans text-[11px] font-normal text-(--text-muted)">
                        phút
                      </span>
                    </span>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-1.5">
                  <span
                    className={`inline-flex h-7 shrink-0 items-center gap-1 rounded-md border px-2 text-[11.5px] font-semibold whitespace-nowrap ${
                      singleResult.validation.valid
                        ? 'border-(--status-ok-bd) bg-(--status-ok-bg) text-(--status-ok)'
                        : 'border-(--status-err-bd) bg-(--status-err-bg) text-(--status-err)'
                    }`}
                  >
                    {singleResult.validation.valid ? (
                      <>
                        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                        <span>Hợp lệ 100%</span>
                      </>
                    ) : (
                      <>
                        <XCircle className="h-3.5 w-3.5 shrink-0" />
                        <span>Vi phạm ({singleResult.validation.errors.length})</span>
                      </>
                    )}
                  </span>

                  <div className="h-4 w-px bg-(--border-subtle)" />

                  <button
                    type="button"
                    onClick={() => {
                      triggerFileDownload(
                        JSON.stringify(singleResult.official_output, null, 2),
                        `single_marker_${stemName}.json`,
                        'application/json'
                      );
                    }}
                    className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md border border-(--border-default) bg-(--bg-surface) px-2.5 text-xs font-medium text-(--text-primary) hover:border-(--border-strong) hover:bg-(--bg-hover) transition-colors cursor-pointer whitespace-nowrap"
                  >
                    <Download className="h-3.5 w-3.5 text-(--text-secondary)" />
                    <span>Xuất JSON</span>
                  </button>
                </div>
              </div>

              <MarkerSvgViewport
                W={inputData.W}
                maxTableLength={singleAppliedMaxTable}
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
                fitResetKey={singleRunVersion}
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
            <EmptyCadBlueprint
              mode="single_marker"
              datasetName={datasetName}
              inputSummary={inputSummary}
              maxTableLengthMm={currentMaxTableMm}
              directionMode={directionMode}
              minGapMm={currentMinGapMm}
              singleModeLabel={singleMode === 'auto_suggest' ? 'Tự gợi ý' : 'Tự nhập'}
            />
          )}
        </section>
      </main>

      {/* Global Drag-and-Drop Overlay */}
      {dragOver && (
        <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-(--bg-surface)/85 backdrop-blur-xs">
          <div className="flex flex-col items-center gap-2 rounded-md border-2 border-dashed border-(--accent) bg-(--bg-surface) px-8 py-6 shadow-lg">
            <Upload className="h-6 w-6 text-(--accent)" />
            <div className="text-sm font-semibold text-(--text-primary)">
              Thả file JSON đơn hàng vào đây
            </div>
            <div className="text-xs text-(--text-muted)">
              Tự động kiểm tra schema Vòng Chung kết
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
