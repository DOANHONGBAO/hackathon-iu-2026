import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  CheckCircle2,
  ChevronDown,
  Download,
  Layers,
  Loader2,
  Play,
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
  triggerFileDownload,
  updateTeamConfig,
  uploadDatasetFile,
  validateMarkerLive,
} from './api';
import {
  BottomPlanPanel,
  StrategySwitcherBar,
  TopKpiRibbon,
} from './components/BottomPlanPanel';
import { Header } from './components/Header';
import { MarkerSvgViewport } from './components/MarkerSvgViewport';
import type {
  CuttingPlanOption,
  DatasetMeta,
  DirectionMode,
  FinalInput,
  InputSummary,
  MainTab,
  MarkerValidationResult,
  PlanRunResult,
  SingleMarkerResult,
  TeamConfig,
  UIPlacement,
} from './types';

const DIRECTION_TILES: { value: DirectionMode; label: string; sub: string }[] = [
  { value: 'all_one_way', label: '1 chiều 0°', sub: 'Cố định' },
  { value: 'per_set_one_way', label: 'Theo bộ', sub: 'Bộ 0°/180°' },
  { value: 'free_180', label: 'Tự do 180°', sub: 'Linh hoạt' },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<MainTab>('cutting_plan');
  const [serverOnline, setServerOnline] = useState(true);
  const [cpuCount, setCpuCount] = useState(16);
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
  const [maxPliesStr, setMaxPliesStr] = useState('');
  const [maxSetsStr, setMaxSetsStr] = useState('');
  const [maxTableStr, setMaxTableStr] = useState('');

  // Tab 1: Cutting Plan state
  const [planRunning, setPlanRunning] = useState(false);
  const [planProgress, setPlanProgress] = useState({ percent: 0, message: '', elapsed: 0 });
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
  const [singleRatio, setSingleRatio] = useState<Record<string, number>>({ S: 1, M: 1, L: 1, XL: 1 });
  const [singleRunning, setSingleRunning] = useState(false);
  const [singleResult, setSingleResult] = useState<SingleMarkerResult | null>(null);
  const [singleDeleted, setSingleDeleted] = useState<UIPlacement[]>([]);
  const [singleError, setSingleError] = useState<string | null>(null);
  const [singleValidating, setSingleValidating] = useState(false);
  const [singleRenesting, setSingleRenesting] = useState(false);

  // Global drag-and-drop JSON upload
  const [dragOver, setDragOver] = useState(false);
  const dragDepth = useRef(0);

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

  useEffect(() => {
    fetchHealth()
      .then((h) => {
        setServerOnline(h.status === 'ok');
        setCpuCount(h.cpu_count);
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
          const initR: Record<string, number> = {};
          detail.summary.active_sizes.forEach((s) => (initR[s] = 1));
          setSingleRatio(initR);
        }
      })
      .catch(() => {});
  }, []);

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
      setPlanResult(null);
      setSingleResult(null);
      setDeletedByMarker({});
      setLiveValidation(null);
      const initR: Record<string, number> = {};
      detail.summary.active_sizes.forEach((s) => (initR[s] = 1));
      setSingleRatio(initR);
    } catch (err) {
      setPlanError(err instanceof Error ? err.message : 'Không tải được dữ liệu.');
    }
  };

  const handleUploadFile = useCallback(async (file: File) => {
    setPlanError(null);
    setSingleError(null);
    try {
      const res = await uploadDatasetFile(file);
      setDatasetName(res.name);
      setInputData(res.input);
      setInputSummary(res.summary);
      setIsCustomUpload(true);
      setPlanResult(null);
      setSingleResult(null);
      setDeletedByMarker({});
      setLiveValidation(null);
      const initR: Record<string, number> = {};
      res.summary.active_sizes.forEach((s) => (initR[s] = 1));
      setSingleRatio(initR);
    } catch (err) {
      setPlanError(err instanceof Error ? err.message : 'File JSON không hợp lệ.');
    }
  }, []);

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

  const parseOptInt = (s: string) => (s.trim() ? Number.parseInt(s, 10) : null);
  const parseOptFloat = (s: string) => (s.trim() ? Number.parseFloat(s) : null);

  // Tab 1: Run Cutting Plan Optimization
  const handleRunCuttingPlan = async () => {
    if (!inputData) return;
    setPlanError(null);
    setPlanRunning(true);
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
        max_table_length: parseOptFloat(maxTableStr),
      });

      while (true) {
        const st = await fetchPlanStatus(job_id);
        setPlanProgress({ percent: st.percent, message: st.message, elapsed: st.elapsed_sec });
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
        await new Promise((r) => setTimeout(r, 350));
      }
    } catch (err) {
      setPlanError(err instanceof Error ? err.message : 'Lỗi chạy tối ưu.');
    } finally {
      setPlanRunning(false);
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
  }, [selectedPlanId, selectedMarkerId, planResult?.direction_mode]);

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

    setPlanResult((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        plans: prev.plans.map((pl) =>
          pl.plan_id === selectedPlan.plan_id
            ? {
                ...pl,
                ui_placements: updatedAllUi,
                official_output: { ...pl.official_output, placements: updatedOfficialPls },
              }
            : pl
        ),
      };
    });

    if (runValidate) {
      setLiveValidating(true);
      try {
        const val = await validateMarkerLive({
          input: inputData,
          placements: nextMarkerPls,
          direction_mode: planResult.direction_mode,
          max_table_length: planResult.applied_constraints.max_table_length,
          max_sets_per_marker: planResult.applied_constraints.max_sets_per_marker,
        });
        setLiveValidation(val);
        setPlanResult((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            plans: prev.plans.map((pl) => {
              if (pl.plan_id !== selectedPlan.plan_id) return pl;
              const nextDetails = pl.marker_details.map((md) =>
                md.marker_id === selectedMarkerId
                  ? {
                      ...md,
                      length_mm: val.marker_length_mm,
                      length_m: val.marker_length_m,
                      efficiency_pct: Number(val.efficiency_pct.toFixed(2)),
                      valid: val.valid,
                      overlaps: val.overlaps,
                      incomplete_sets: val.incomplete_sets,
                    }
                  : md
              );
              const allValid = nextDetails.every((md) => md.valid);
              return {
                ...pl,
                valid: allValid,
                error_count: val.valid ? 0 : val.errors.length,
                errors: val.errors,
                marker_details: nextDetails,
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
        const blob = new Blob([text], { type: 'text/html;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        window.open(url, '_blank', 'noopener,noreferrer');
        setTimeout(() => URL.revokeObjectURL(url), 10000);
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
        max_table_length: parseOptFloat(maxTableStr),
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
          max_table_length: parseOptFloat(maxTableStr),
          max_sets_per_marker: parseOptInt(maxSetsStr),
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
    try {
      const res = await renestMarkerApi({
        input: inputData,
        placements: singleResult.ui_placements,
        locked_flags: singleResult.ui_placements.map((p) => p.locked),
        direction_mode: singleResult.direction_mode,
        max_table_length: parseOptFloat(maxTableStr),
        time_limit_sec: 2.0,
      });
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
    } finally {
      setSingleRenesting(false);
    }
  };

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
        cpuCount={cpuCount}
      />

      {/* 100vh Split-Pane CAD Layout (2-pane on desktop >=1024px, stacks below) */}
      <main className="flex-1 flex flex-col lg:flex-row min-h-0 overflow-hidden">
        {/* LEFT CONTROL SIDEBAR (fixed 328px desktop, sticky CTA footer) */}
        <aside className="flex w-full lg:w-[328px] shrink-0 flex-col border-b lg:border-b-0 lg:border-r border-[#E4E4E7] bg-white min-h-0">
          <div className="flex-1 overflow-y-auto divide-y divide-[#E4E4E7]">
            {/* Section 1: Dữ liệu đơn hàng */}
            <section className="p-3.5 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                  Dữ liệu đơn hàng
                </span>
                {inputSummary && (
                  <span className="rounded border border-[#E4E4E7] bg-[#F8FAFC] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#0F172A] tabular-nums">
                    W = {inputSummary.W} mm
                  </span>
                )}
              </div>

              {/* Compact Dataset Dropdown + Icon-only Upload on the same line */}
              <div className="flex items-center gap-1.5">
                <div ref={dsDropdownRef} className="relative flex-1 min-w-0">
                  <button
                    type="button"
                    onClick={() => setDsDropdownOpen((v) => !v)}
                    className="flex h-8 w-full items-center justify-between gap-2 rounded-md border border-[#E4E4E7] bg-[#FAFAFA] px-2.5 text-left hover:border-[#94A3B8] hover:bg-[#F4F5F7] cursor-pointer"
                  >
                    <span className="truncate font-mono text-xs font-semibold text-[#0F172A]">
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
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[#E4E4E7] bg-white text-[#475569] hover:border-[#94A3B8] hover:bg-[#F4F5F7] hover:text-[#0F172A] cursor-pointer"
                >
                  <Upload className="h-3.5 w-3.5" />
                </button>
              </div>

              {/* Ultra-compact 5-column Order Numeric Strip */}
              {inputSummary && (
                <div className="overflow-hidden rounded-md border border-[#E4E4E7]">
                  <table className="w-full text-center font-mono text-[11px] tabular-nums">
                    <thead>
                      <tr className="border-b border-[#E4E4E7] bg-[#F8FAFC] text-[10px] text-[#64748B]">
                        {inputSummary.active_sizes.map((s) => (
                          <th key={s} className="py-1 font-medium">
                            {s}
                          </th>
                        ))}
                        <th className="border-l border-[#E4E4E7] py-1 font-semibold text-[#0F172A]">
                          Tổng
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr className="bg-white font-semibold text-[#0F172A]">
                        {inputSummary.active_sizes.map((s) => (
                          <td key={s} className="py-1">
                            {inputSummary.order[s]}
                          </td>
                        ))}
                        <td className="border-l border-[#E4E4E7] py-1">
                          {inputSummary.total_order}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            {/* Section 2: Chiều hướng giác (Compact 3-column mini-tile grid) */}
            <section className="p-3.5 space-y-2">
              <span className="block text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                Chiều hướng giác
              </span>
              <div className="grid grid-cols-3 gap-1 rounded-md border border-[#E4E4E7] bg-[#F4F5F7] p-0.5">
                {DIRECTION_TILES.map((opt) => {
                  const active = directionMode === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      title={`${opt.label} (${opt.sub})`}
                      onClick={() => setDirectionMode(opt.value)}
                      className={`rounded-[4px] px-1.5 py-1.5 text-center transition-colors cursor-pointer ${
                        active
                          ? 'bg-[#0F172A] text-white'
                          : 'text-[#475569] hover:text-[#0F172A]'
                      }`}
                    >
                      <div className="text-[11px] font-semibold leading-tight">{opt.label}</div>
                      <div
                        className={`mt-0.5 font-mono text-[9px] leading-tight ${
                          active ? 'text-[#CBD5E1]' : 'text-[#94A3B8]'
                        }`}
                      >
                        {opt.sub}
                      </div>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Section 3: Tham số & Giới hạn (2-column compact grid) */}
            {activeTab === 'cutting_plan' ? (
              <section className="p-3.5 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                    Giới hạn cắt
                  </span>
                  <span className="text-[10px] text-[#94A3B8]">Trống = Tự động</span>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="mb-1 block text-[11px] text-[#475569]">Lớp tối đa / bàn</label>
                    <input
                      type="number"
                      min={1}
                      value={maxPliesStr}
                      onChange={(e) => setMaxPliesStr(e.target.value)}
                      placeholder="Tự động"
                      className="h-8 w-full rounded-md border border-[#E4E4E7] bg-white px-2.5 font-mono text-xs text-[#0F172A] placeholder:font-sans placeholder:text-[#94A3B8] focus:border-[#0F172A] focus:outline-none tabular-nums"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-[11px] text-[#475569]">Bộ tối đa / sơ đồ</label>
                    <input
                      type="number"
                      min={1}
                      value={maxSetsStr}
                      onChange={(e) => setMaxSetsStr(e.target.value)}
                      placeholder="Tự động"
                      className="h-8 w-full rounded-md border border-[#E4E4E7] bg-white px-2.5 font-mono text-xs text-[#0F172A] placeholder:font-sans placeholder:text-[#94A3B8] focus:border-[#0F172A] focus:outline-none tabular-nums"
                    />
                  </div>

                  <div className="col-span-2">
                    <label className="mb-1 block text-[11px] text-[#475569]">
                      Chiều dài bàn cắt tối đa (mm)
                    </label>
                    <input
                      type="number"
                      min={500}
                      step={100}
                      value={maxTableStr}
                      onChange={(e) => setMaxTableStr(e.target.value)}
                      placeholder="Để trống để phần mềm tự đề xuất"
                      className="h-8 w-full rounded-md border border-[#E4E4E7] bg-white px-2.5 font-mono text-xs text-[#0F172A] placeholder:font-sans placeholder:text-[#94A3B8] focus:border-[#0F172A] focus:outline-none tabular-nums"
                    />
                  </div>
                </div>

                {planError && (
                  <div className="rounded-md border border-[#DC2626]/30 bg-[#FEF2F2] px-2.5 py-2 text-xs text-[#DC2626]">
                    {planError}
                  </div>
                )}
              </section>
            ) : (
              /* Tab 2 Sidebar Section: Single-Marker Ratio */
              <section className="p-3.5 space-y-2.5">
                <span className="block text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                  Tỷ lệ cỡ sơ đồ đơn
                </span>

                <div className="grid grid-cols-2 rounded-md border border-[#E4E4E7] bg-[#F4F5F7] p-0.5">
                  <button
                    type="button"
                    onClick={() => setSingleMode('auto_suggest')}
                    className={`rounded-[4px] py-1 text-[11px] font-semibold cursor-pointer ${
                      singleMode === 'auto_suggest'
                        ? 'bg-[#0F172A] text-white'
                        : 'text-[#475569] hover:text-[#0F172A]'
                    }`}
                  >
                    Phần mềm gợi ý
                  </button>
                  <button
                    type="button"
                    onClick={() => setSingleMode('user_input')}
                    className={`rounded-[4px] py-1 text-[11px] font-semibold cursor-pointer ${
                      singleMode === 'user_input'
                        ? 'bg-[#0F172A] text-white'
                        : 'text-[#475569] hover:text-[#0F172A]'
                    }`}
                  >
                    Người dùng nhập
                  </button>
                </div>

                {singleMode === 'user_input' && inputSummary && (
                  <div className="grid grid-cols-4 gap-1.5">
                    {inputSummary.active_sizes.map((sz) => (
                      <div key={sz} className="space-y-1">
                        <label className="block text-center font-mono text-[10px] font-semibold text-[#64748B]">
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
                          className="h-8 w-full rounded-md border border-[#E4E4E7] bg-white px-1.5 text-center font-mono text-xs font-semibold text-[#0F172A] focus:border-[#0F172A] focus:outline-none tabular-nums"
                        />
                      </div>
                    ))}
                  </div>
                )}

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="mb-1 block text-[11px] text-[#475569]">Bộ tối đa</label>
                    <input
                      type="number"
                      min={1}
                      value={maxSetsStr}
                      onChange={(e) => setMaxSetsStr(e.target.value)}
                      placeholder="Tự động"
                      className="h-8 w-full rounded-md border border-[#E4E4E7] px-2 font-mono text-xs focus:border-[#0F172A] focus:outline-none tabular-nums"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-[#475569]">Dài bàn (mm)</label>
                    <input
                      type="number"
                      min={500}
                      step={100}
                      value={maxTableStr}
                      onChange={(e) => setMaxTableStr(e.target.value)}
                      placeholder="Tự động"
                      className="h-8 w-full rounded-md border border-[#E4E4E7] px-2 font-mono text-xs focus:border-[#0F172A] focus:outline-none tabular-nums"
                    />
                  </div>
                </div>

                {singleError && (
                  <div className="rounded-md border border-[#DC2626]/30 bg-[#FEF2F2] px-2.5 py-2 text-xs text-[#DC2626]">
                    {singleError}
                  </div>
                )}
              </section>
            )}
          </div>

          {/* Sticky Primary Action Footer at Bottom of Sidebar */}
          <div className="shrink-0 border-t border-[#E4E4E7] bg-white p-3 space-y-2">
            {activeTab === 'cutting_plan' && planRunning && (
              <div className="space-y-1">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="truncate font-medium text-[#334155]">{planProgress.message}</span>
                  <span className="ml-2 shrink-0 font-mono text-[#64748B] tabular-nums">
                    {planProgress.percent}% · {planProgress.elapsed.toFixed(1)}s
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#E4E4E7]">
                  <div
                    className="h-full rounded-full bg-[#0F172A] transition-all duration-300"
                    style={{ width: `${Math.max(5, planProgress.percent)}%` }}
                  />
                </div>
              </div>
            )}

            {activeTab === 'cutting_plan' ? (
              <button
                type="button"
                disabled={!inputData || planRunning}
                onClick={handleRunCuttingPlan}
                className="flex h-9 w-full items-center justify-center gap-2 rounded-md bg-[#0F172A] px-3 text-xs font-semibold text-white hover:bg-[#1E293B] disabled:cursor-not-allowed disabled:opacity-40 transition-colors cursor-pointer"
              >
                {planRunning ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Play className="h-3.5 w-3.5 fill-current" />
                )}
                <span>{planRunning ? 'Đang tối ưu kế hoạch cắt...' : 'Chạy tối ưu kế hoạch cắt'}</span>
              </button>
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

        {/* RIGHT MAIN CAD WORKSPACE (Canvas Hero ALWAYS above the fold!) */}
        <section className="flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden bg-[#F4F5F7]">
          {activeTab === 'cutting_plan' ? (
            planResult && selectedPlan && inputData ? (
              <>
                <TopKpiRibbon
                  selectedPlan={selectedPlan}
                  onExportJson={handleExportPlanJson}
                  onExportReportHtml={() => handleExportReport('html')}
                  onExportReportCsv={() => handleExportReport('csv')}
                />

                <StrategySwitcherBar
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
                />

                <MarkerSvgViewport
                  W={inputData.W}
                  maxTableLength={planResult.applied_constraints.max_table_length}
                  directionMode={planResult.direction_mode}
                  placements={currentMarkerPlacements}
                  deletedPieces={deletedByMarker[selectedMarkerId] ?? []}
                  validation={liveValidation}
                  validating={liveValidating}
                  renesting={renesting}
                  activeMarker={selectedPlan.marker_details.find((m) => m.marker_id === selectedMarkerId)}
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
              /* Clean CAD Blueprint Empty State (zero fluff) */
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
                    {inputSummary ? ` · W = ${inputSummary.W} mm · ${inputSummary.total_order} SP` : ''}. Bấm{' '}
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
              {/* Compact Top KPI Ribbon for Single Marker */}
              <div className="h-11 shrink-0 border-b border-[#E4E4E7] bg-white px-4 flex items-center justify-between gap-3">
                <div className="flex min-w-0 items-center gap-4 overflow-x-auto">
                  <div className="flex items-baseline gap-1.5 shrink-0">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
                      Tỷ lệ
                    </span>
                    <span className="font-mono text-xs font-bold text-[#0F172A] tabular-nums">
                      {Object.entries(singleResult.ratio)
                        .map(([k, v]) => `${k}:${v}`)
                        .join(' · ')}{' '}
                      <span className="font-normal text-[#64748B]">({singleResult.total_sets} bộ)</span>
                    </span>
                  </div>
                  <div className="h-4 w-px shrink-0 bg-[#E4E4E7]" />
                  <div className="flex items-baseline gap-1.5 shrink-0">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
                      Chiều dài
                    </span>
                    <span className="font-mono text-xs font-bold text-[#0F172A] tabular-nums">
                      {singleResult.length_m.toFixed(3)} m
                    </span>
                  </div>
                  <div className="h-4 w-px shrink-0 bg-[#E4E4E7]" />
                  <div className="flex items-baseline gap-1.5 shrink-0">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
                      Hiệu suất
                    </span>
                    <span className="font-mono text-sm font-bold text-[#059669] tabular-nums">
                      {singleResult.efficiency_pct.toFixed(2)}%
                    </span>
                  </div>
                  <div className="h-4 w-px shrink-0 bg-[#E4E4E7]" />
                  <span
                    className={`inline-flex shrink-0 items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-semibold ${
                      singleResult.validation.valid
                        ? 'border-[#059669]/25 bg-[#ECFDF5] text-[#059669]'
                        : 'border-[#DC2626]/30 bg-[#FEF2F2] text-[#DC2626]'
                    }`}
                  >
                    {singleResult.validation.valid ? (
                      <>
                        <CheckCircle2 className="h-3 w-3" />
                        Hợp lệ 100%
                      </>
                    ) : (
                      <>
                        <XCircle className="h-3 w-3" />
                        Vi phạm ({singleResult.validation.errors.length})
                      </>
                    )}
                  </span>
                </div>

                <button
                  type="button"
                  onClick={() => {
                    const stem = datasetName.replace(/\.json$/i, '') || 'marker';
                    triggerFileDownload(
                      JSON.stringify(singleResult.official_output, null, 2),
                      `single_marker_${stem}.json`,
                      'application/json'
                    );
                  }}
                  className="inline-flex h-7 shrink-0 items-center gap-1 rounded-md bg-[#0F172A] px-2.5 text-[11px] font-semibold text-white hover:bg-[#1E293B] cursor-pointer"
                >
                  <Download className="h-3 w-3" />
                  <span>JSON sơ đồ</span>
                </button>
              </div>

              <MarkerSvgViewport
                W={inputData.W}
                maxTableLength={parseOptFloat(maxTableStr)}
                directionMode={singleResult.direction_mode}
                placements={singleResult.ui_placements}
                deletedPieces={singleDeleted}
                validation={singleResult.validation}
                validating={singleValidating}
                renesting={singleRenesting}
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
                  Giác sơ đồ đơn theo Tỷ lệ Cỡ (Yêu cầu phụ 1.3)
                </div>
                <p className="mt-1 text-xs text-[#64748B] leading-relaxed">
                  Chọn <strong className="text-[#0F172A]">Phần mềm gợi ý</strong> hoặc{' '}
                  <strong className="text-[#0F172A]">Người dùng nhập</strong> tỷ lệ S/M/L/XL ở cột trái,
                  rồi bấm <strong className="text-[#0F172A]">Giác sơ đồ đơn</strong>.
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
