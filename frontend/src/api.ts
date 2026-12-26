import type {
  DatasetMeta,
  DirectionMode,
  FinalInput,
  InputSummary,
  MarkerValidationResult,
  OfficialMarker,
  PlanRunResult,
  PlanStatusResponse,
  SingleMarkerResult,
  TeamConfig,
  UIPlacement,
} from './types';

async function safeFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init);
  } catch {
    throw new Error('Không thể kết nối máy chủ FastAPI (port 8000). Hãy chạy ./start_server.sh.');
  }
}

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `Lỗi HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (typeof data.detail === 'string') {
        msg = data.detail;
      } else if (data.detail && typeof data.detail === 'object') {
        const errs = Array.isArray(data.detail.errors) ? data.detail.errors.join('; ') : '';
        msg = [data.detail.message, errs].filter(Boolean).join(': ') || msg;
      }
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export async function fetchHealth(): Promise<{
  status: string;
  cpu_count: number;
  spade_binary_ready: boolean;
  running_jobs: number;
  team: TeamConfig;
}> {
  return parseJson(await safeFetch('/api/health'));
}

export async function updateTeamConfig(cfg: TeamConfig): Promise<TeamConfig> {
  return parseJson(
    await safeFetch('/api/team-config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(cfg),
    })
  );
}

export async function fetchDatasets(): Promise<{ datasets: DatasetMeta[]; count: number }> {
  return parseJson(await safeFetch('/api/datasets'));
}

export async function fetchDatasetDetail(name: string): Promise<{
  name: string;
  input: FinalInput;
  summary: InputSummary;
}> {
  return parseJson(await safeFetch(`/api/datasets/${encodeURIComponent(name)}`));
}

export async function uploadDatasetFile(file: File): Promise<{
  name: string;
  input: FinalInput;
  summary: InputSummary;
}> {
  const fd = new FormData();
  fd.append('file', file);
  return parseJson(await safeFetch('/api/upload', { method: 'POST', body: fd }));
}

export async function startPlanRun(params: {
  dataset_name?: string | null;
  input?: FinalInput | null;
  direction_mode: DirectionMode;
  max_plies_per_spread?: number | null;
  max_sets_per_marker?: number | null;
  max_table_length?: number | null;
}): Promise<{ job_id: string; status: string }> {
  return parseJson(
    await safeFetch('/api/plan/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    })
  );
}

export async function fetchPlanStatus(jobId: string): Promise<PlanStatusResponse> {
  return parseJson(await safeFetch(`/api/plan/status/${encodeURIComponent(jobId)}`));
}

export async function runSingleMarkerApi(params: {
  dataset_name?: string | null;
  input?: FinalInput | null;
  mode: 'user_input' | 'auto_suggest';
  ratio?: Record<string, number>;
  direction_mode: DirectionMode;
  max_sets_per_marker?: number | null;
  max_table_length?: number | null;
  time_limit_sec?: number;
}): Promise<SingleMarkerResult> {
  return parseJson(
    await safeFetch('/api/marker/single', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    })
  );
}

export async function validateMarkerLive(params: {
  input: FinalInput;
  placements: UIPlacement[];
  direction_mode: DirectionMode;
  max_table_length?: number | null;
  max_sets_per_marker?: number | null;
}): Promise<MarkerValidationResult> {
  return parseJson(
    await safeFetch('/api/validate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        mode: 'single_marker',
        ...params,
      }),
    })
  );
}

export async function renestMarkerApi(params: {
  input: FinalInput;
  placements: UIPlacement[];
  locked_flags: boolean[];
  direction_mode: DirectionMode;
  max_table_length?: number | null;
  time_limit_sec?: number;
  plan_context?: {
    marker_id: number;
    markers: OfficialMarker[];
    all_placements: UIPlacement[];
    max_plies_per_spread: number | null;
    max_sets_per_marker: number | null;
    runtime_seconds: number;
  };
}): Promise<{
  placements: UIPlacement[];
  validation: MarkerValidationResult;
  length_mm: number;
  length_m: number;
  efficiency_pct: number;
  elapsed_sec: number;
  plan_validation: {
    valid: boolean;
    errors: string[];
    error_count: number;
    metrics: PlanRunResult['plans'][0]['metrics'];
    marker_details: PlanRunResult['plans'][0]['marker_details'];
  } | null;
}> {
  return parseJson(
    await safeFetch('/api/marker/renest', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    })
  );
}

export async function downloadCustomReport(params: {
  format: 'html' | 'csv';
  dataset_name: string;
  input: FinalInput;
  plan_result: PlanRunResult;
  selected_plan: PlanRunResult['plans'][0];
}): Promise<string> {
  const res = await safeFetch('/api/export/report', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    throw new Error(`Không xuất được báo cáo (HTTP ${res.status})`);
  }
  return res.text();
}

export function triggerFileDownload(content: string, filename: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
