/**
 * API Type Definitions matching Backend Schemas
 */

export interface User {
  id: string;
  email: string;
  is_active: boolean;
  created_at: string;
  updated_at?: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface ApiErrorResponse {
  detail?: string | Array<{ loc: (string | number)[]; msg: string; type: string }>;
  message?: string;
  status_code?: number;
}

export interface MaskedPostgresConfig {
  host: string;
  port: number;
  database: string;
  user: string;
  ssl_mode?: string | null;
}

export interface Project {
  id: string;
  name: string;
  description?: string | null;
  target_db_type: string;
  api_key_preview?: string | null;
  api_key?: string | null;
  postgres_connection_config?: MaskedPostgresConfig | null;
  created_at: string;
  updated_at?: string;
}

export type AnalysisStatus = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';

export interface AnalysisRun {
  id: string;
  project_id: string;
  status: AnalysisStatus;
  total_queries?: number;
  total_queries_analyzed?: number;
  findings_count?: number;
  health_score?: number | null;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  report_url?: string | null;
  dashboard_url?: string | null;
  created_at: string;
}

export interface QueryItem {
  id: string;
  project_id: string;
  query_hash?: string;
  normalized_pattern?: string;
  normalized_sql?: string;
  raw_example?: string | null;
  first_seen?: string;
  last_seen?: string;
  execution_count: number;
  calls_count?: number;
  total_execution_time_ms: number;
  total_exec_time_ms?: number;
  avg_execution_time_ms: number;
  mean_exec_time_ms?: number;
  min_execution_time_ms?: number;
  min_exec_time_ms?: number;
  max_execution_time_ms?: number;
  max_exec_time_ms?: number;
  rows_affected?: number;
  created_at?: string;
}

export interface AnalysisThresholds {
  slow_query_threshold_ms: number;
  n_plus_one_threshold: number;
  table_scan_row_threshold: number;
  transaction_timeout_ms: number;
  ai_provider: string;
  ai_model: string;
}

export interface BeforeAfterMetric {
  label: string;
  before: number;
  after: number;
  unit?: string;
  improvementPercent: number;
  isImprovement: boolean;
}

export type SeverityLevel = 'HIGH' | 'MEDIUM' | 'LOW';

export type FindingType =
  | 'N_PLUS_ONE'
  | 'MISSING_INDEX'
  | 'SEQUENTIAL_SCAN'
  | 'EXPENSIVE_JOIN'
  | 'REPEATED_QUERY'
  | 'LONG_TRANSACTION'
  | 'DEADLOCK_RISK'
  | 'EXCESSIVE_FETCH'
  | 'SLOW_QUERY'
  | 'HIGH_LOAD'
  | 'TABLE_SCAN'
  | 'UNINDEXED_FOREIGN_KEY'
  | 'INEFFICIENT_JOIN'
  | 'ANOMALOUS_EXEC_SPIKE';

export type FindingStatus = 'OPEN' | 'RESOLVED' | 'IGNORED';

export interface RecommendationItem {
  id: string;
  finding_id: string;
  recommendation_text: string;
  suggested_code?: string | null;
}

export interface AIExplanationItem {
  id: string;
  finding_id: string;
  explanation_text: string;
  impact_text?: string | null;
  generated_at: string;
  model_used?: string | null;
}

export interface Finding {
  id: string;
  analysis_run_id: string;
  rule_id?: string;
  type?: FindingType;
  finding_type?: FindingType;
  severity: SeverityLevel;
  title?: string;
  description?: string;
  file_path?: string | null;
  line_number?: number | null;
  details_json?: Record<string, unknown> | null;
  status?: FindingStatus;
  code_snippet?: string | null;
  recommendations?: string[] | null;
  ai_explanation?: string | null;
  metadata?: Record<string, unknown>;
  created_at: string;
}

export interface FindingDetail {
  id: string;
  analysis_run_id: string;
  type: FindingType;
  severity: SeverityLevel;
  file_path?: string | null;
  line_number?: number | null;
  details_json?: {
    status?: FindingStatus;
    query_count?: number;
    occurrence_count?: number;
    projected_scale?: string;
    table?: string;
    column?: string;
    parent_pattern?: string;
    child_pattern?: string;
    execution_plan?: Record<string, unknown> | string;
    raw_plan?: string;
    impact?: string;
    [key: string]: unknown;
  } | null;
  created_at: string;
  recommendations: RecommendationItem[];
  ai_explanations: AIExplanationItem[];
  explanation?: string | null;
  recommendation?: string | null;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface DashboardSummaryData {
  health_score: number;
  total_queries: number;
  high_risk_count: number;
  medium_risk_count: number;
  low_risk_count: number;
  healthy_count: number;
  latest_run: AnalysisRun | null;
  recent_high_findings: Finding[];
  project: Project | null;
  is_demo_fallback?: boolean;
}

export interface PublicReportData {
  run_id: string;
  project_id: string;
  status: AnalysisStatus;
  health_score: number | null;
  total_queries_analyzed: number;
  started_at: string;
  completed_at?: string | null;
  findings_count: number;
  findings_summary: {
    HIGH?: number;
    MEDIUM?: number;
    LOW?: number;
    HEALTHY?: number;
    [key: string]: number | undefined;
  };
  findings: FindingDetail[];
}

