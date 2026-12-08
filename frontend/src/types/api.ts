export type DependencyStatusValue = "connected" | "unavailable" | "degraded";
export type EvidenceLabel = "strong_evidence" | "partial_evidence" | "insufficient_evidence";

export interface DependencyStatus {
  name: string;
  status: DependencyStatusValue;
  detail: string;
  setup_hint?: string | null;
  metadata: Record<string, unknown>;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  app_name: string;
  version: string;
  database_status: "connected" | "unavailable";
  qdrant_status: "connected" | "unavailable";
  ollama_status: DependencyStatusValue;
}

export interface DependenciesHealthResponse {
  overall_status: "ok" | "degraded";
  qdrant: DependencyStatus;
  ollama: DependencyStatus;
  embeddings: DependencyStatus;
}

export interface RuntimeSettings {
  ollama_base_url: string;
  ollama_model: string;
  embedding_model: string;
  embedding_dimension: number;
  qdrant_url: string;
  qdrant_collection_name: string;
  retrieval_top_k: number;
  dense_top_k: number;
  bm25_top_k: number;
  rrf_k: number;
  max_repo_size_mb: number;
  max_files_per_repo: number;
  max_file_size_bytes: number;
  agent_max_retrieval_attempts: number;
}

export interface Repository {
  id: string;
  name: string;
  owner: string;
  url: string;
  commit_sha: string | null;
  default_branch: string | null;
  status: string;
  status_message: string | null;
  indexed_files_count: number;
  indexed_chunks_count: number;
  skipped_files_count: number;
  parse_warnings_count: number;
  total_indexed_bytes: number;
  last_indexed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SymbolInfo {
  name: string;
  symbol_type: "function" | "async_function" | "class" | "method" | "module";
  start_line: number;
  end_line: number;
  signature?: string | null;
  docstring?: string | null;
  parent?: string | null;
}

export interface CallReference {
  caller: string;
  callee: string;
  line: number;
  relationship_type: "statically_observed" | "inferred";
}

export interface FileReferenceInfo {
  source_file: string;
  target_symbol: string;
  line: number;
  caller: string;
  relationship_type: "statically_observed" | "inferred";
}

export interface IndexedFileSummary {
  file_path: string;
  language: string;
  line_count: number;
  size_bytes: number;
  symbol_count: number;
  symbols: SymbolInfo[];
  imports: string[];
  parse_warning?: string | null;
}

export interface IndexedFileDetail {
  repository_id: string;
  commit_sha: string;
  file_path: string;
  language: string;
  line_count: number;
  size_bytes: number;
  content: string;
  symbols: SymbolInfo[];
  imports: string[];
  calls: CallReference[];
  related_references: FileReferenceInfo[];
  parse_warning?: string | null;
}

export interface RetrievedEvidence {
  chunk_id: string;
  file_path: string;
  symbol_name: string;
  symbol_type: string;
  start_line: number;
  end_line: number;
  source_text: string;
  dense_score: number | null;
  bm25_score: number | null;
  rrf_score: number;
  retrieval_source: "dense" | "bm25" | "hybrid";
}

export interface Citation {
  file_path: string;
  start_line: number;
  end_line: number;
  snippet: string;
  claim: string;
  verified: boolean;
  verification_note?: string | null;
}

export interface InvestigationStep {
  step: string;
  status: "completed" | "warning" | "skipped" | "failed";
  summary: string;
  metadata: Record<string, unknown>;
}

export interface HypothesisItem {
  title: string;
  explanation: string;
  status: "confirmed_finding" | "inferred_hypothesis";
  supporting_files: string[];
}

export interface ChatResponse {
  query_id: string;
  repository_id: string;
  commit_sha: string | null;
  question: string;
  request_type: string;
  answer: string;
  evidence_label: EvidenceLabel;
  uncertainty_notice: string | null;
  citations: Citation[];
  rejected_citations: Citation[];
  evidence: RetrievedEvidence[];
  investigation_steps: InvestigationStep[];
  dependency_relations: CallReference[];
  execution_ms: number;
  model_used: string;
  llm_available: boolean;
}

export interface QueryHistoryItem {
  id: string;
  repository_id: string;
  question: string;
  request_type: string;
  answer: string;
  evidence_label: string;
  uncertainty_notice: string | null;
  citations_json: Citation[];
  execution_ms: number;
  created_at: string;
}

export interface Investigation {
  id: string;
  repository_id: string;
  commit_sha: string | null;
  bug_description: string;
  stack_trace: string | null;
  status: "pending" | "running" | "completed" | "failed";
  current_step: string | null;
  root_cause_summary: string | null;
  confirmed_findings: string[];
  hypotheses: HypothesisItem[];
  diagnostic_steps: string[];
  citations: Citation[];
  evidence: RetrievedEvidence[];
  investigation_steps: InvestigationStep[];
  evidence_label: EvidenceLabel | null;
  uncertainty_notice: string | null;
  error_message: string | null;
  execution_ms: number;
  created_at: string;
  completed_at: string | null;
}

export interface EvaluationCaseResult {
  case_id: string;
  question: string;
  expected_source_file: string | null;
  expected_line_range: number[] | null;
  sufficient_evidence_exists: boolean;
  retrieved_files: string[];
  hit_at_k: boolean;
  reciprocal_rank: number;
  citation_valid: boolean;
  abstention_correct: boolean | null;
  fact_coverage: number | null;
  passed: boolean;
  notes: string | null;
}

export interface EvaluationRun {
  id: string;
  repository_id: string;
  benchmark_name: string;
  total_cases: number;
  passed_cases: number;
  recall_at_k: number;
  mrr: number;
  citation_validity_rate: number;
  abstention_accuracy: number | null;
  top_k: number;
  config_snapshot: Record<string, unknown>;
  case_results: EvaluationCaseResult[];
  created_at: string;
}
