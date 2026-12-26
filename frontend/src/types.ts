export type DirectionMode = 'all_one_way' | 'per_set_one_way' | 'free_180';
export type MainTab = 'cutting_plan' | 'single_marker';

export interface PieceDef {
  id: string;
  size: string;
  quantity: number;
  vertices: [number, number][];
}

export interface FinalInput {
  W: number;
  order: Record<string, number>;
  pieces: PieceDef[];
}

export interface InputSummary {
  W: number;
  order: Record<string, number>;
  active_sizes: string[];
  total_order: number;
  total_piece_definitions: number;
  sizes: Record<
    string,
    {
      size: string;
      piece_types: number;
      total_pieces: number;
      area_mm2: number;
      order_qty: number;
    }
  >;
}

export interface DatasetMeta {
  name: string;
  W: number;
  order: Record<string, number>;
  active_sizes: string[];
  total_order: number;
  total_piece_definitions: number;
}

export interface TeamMember {
  full_name: string;
  student_id: string;
  role: string;
}

export interface TeamConfig {
  team_name: string;
  competition: string;
  members: TeamMember[];
}

export interface UIPlacement {
  marker_id: number;
  set_id: number;
  size: string;
  piece_id: string;
  angle_deg: number;
  locked: boolean;
  vertices: [number, number][];
}

export interface OfficialMarker {
  marker_id: number;
  spreads: number[];
}

export interface OfficialOutput {
  markers: OfficialMarker[];
  placements: {
    marker_id: number;
    set_id: number;
    size: string;
    piece_id: string;
    vertices: [number, number][];
  }[];
}

export interface MarkerDetail {
  marker_id: number;
  ratio: Record<string, number>;
  total_sets: number;
  spreads: number[];
  num_spreads: number;
  total_plies: number;
  length_mm: number;
  length_m: number;
  fabric_m: number;
  efficiency_pct: number;
  pieces_area_mm2: number;
  valid: boolean;
  overlaps: {
    idx_1: number;
    idx_2: number;
    piece_1: string;
    piece_2: string;
    overlap_area_mm2: number;
  }[];
  incomplete_sets: {
    set_id: number;
    size?: string;
    missing?: string[];
    extra?: string[];
    reason: string;
  }[];
}

export interface PlanMetrics {
  num_markers: number;
  num_spreads: number;
  marker_lengths_m: Record<string, number>;
  max_marker_length_mm: number;
  max_marker_length_m: number;
  overall_efficiency_pct: number;
  total_fabric_m: number;
  avg_norm_m_per_unit: number;
  per_size_norm_m_per_unit: Record<string, number>;
  waste_fabric_m: number;
  runtime_seconds: number;
  runtime_minutes: number;
}

export interface CuttingPlanOption {
  plan_id: string;
  title: string;
  subtitle: string;
  recommended: boolean;
  valid: boolean;
  errors: string[];
  error_count: number;
  metrics: PlanMetrics;
  marker_details: MarkerDetail[];
  order_check: Record<string, { required: number; cut: number; diff: number }>;
  official_output: OfficialOutput;
  ui_placements: UIPlacement[];
}

export interface ProposedLimitItem {
  user_specified: boolean;
  value: number;
  proposed_value: number;
}

export interface PlanRunResult {
  direction_mode: DirectionMode;
  input_summary: InputSummary;
  applied_constraints: {
    max_plies_per_spread: number | null;
    max_sets_per_marker: number | null;
    max_table_length: number | null;
  };
  proposed_limits: {
    max_plies_per_spread: ProposedLimitItem;
    max_sets_per_marker: ProposedLimitItem;
    max_table_length: ProposedLimitItem;
  };
  candidates_evaluated: number;
  candidates_valid: number;
  recommended_plan_id: string;
  runtime_seconds: number;
  runtime_minutes: number;
  plans: CuttingPlanOption[];
}

export interface PlanStatusResponse {
  job_id: string;
  status: 'running' | 'completed' | 'failed';
  phase: string;
  percent: number;
  message: string;
  dataset_name: string;
  elapsed_sec: number;
  error: string | null;
  result: PlanRunResult | null;
}

export interface MarkerValidationResult {
  valid: boolean;
  marker_length_mm: number;
  marker_length_m: number;
  efficiency_pct: number;
  pieces_area_mm2: number;
  total_sets: number;
  ratio: Record<string, number>;
  max_fit_error_mm: number;
  errors: string[];
  warnings: string[];
  overlaps: MarkerDetail['overlaps'];
  incomplete_sets: MarkerDetail['incomplete_sets'];
  placement_angles: (number | null)[];
}

export interface SingleMarkerResult {
  mode: 'user_input' | 'auto_suggest';
  direction_mode: DirectionMode;
  dataset_name: string;
  ratio: Record<string, number>;
  total_sets: number;
  length_mm: number;
  length_m: number;
  efficiency_pct: number;
  pieces_area_mm2: number;
  elapsed_sec: number;
  validation: MarkerValidationResult;
  official_output: OfficialOutput;
  ui_placements: UIPlacement[];
}
