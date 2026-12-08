import type {
  ChatResponse,
  DependenciesHealthResponse,
  EvaluationRun,
  HealthResponse,
  IndexedFileDetail,
  IndexedFileSummary,
  Investigation,
  QueryHistoryItem,
  Repository,
  RuntimeSettings,
} from "@/types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  code: string;
  isTimeout: boolean;

  constructor(message: string, status: number, code = "api_error", isTimeout = false) {
    super(message);
    this.status = status;
    this.code = code;
    this.isTimeout = isTimeout;
  }
}

interface RequestOptions extends RequestInit {
  timeoutMs?: number;
}

async function request<T>(path: string, init?: RequestOptions): Promise<T> {
  const url = `${API_BASE}${path}`;
  const timeoutMs = init?.timeoutMs ?? 20_000;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  let res: Response;
  try {
    res = await fetch(url, {
      ...init,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
    });
  } catch (err) {
    window.clearTimeout(timer);
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError(
        `Request timed out after ${Math.round(timeoutMs / 1000)}s. Ensure FastAPI, Qdrant, and Ollama are running.`,
        408,
        "request_timeout",
        true
      );
    }
    throw new ApiError(
      "Could not reach the FastAPI backend. Check that the server is running on port 8000.",
      0,
      "network_error"
    );
  } finally {
    window.clearTimeout(timer);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  const text = await res.text();
  let parsed: Record<string, unknown> | null = null;
  try {
    parsed = text ? (JSON.parse(text) as Record<string, unknown>) : null;
  } catch {
    parsed = null;
  }

  if (!res.ok) {
    const errObj = (parsed?.error as Record<string, unknown> | undefined) || {};
    const detail =
      typeof errObj.message === "string"
        ? errObj.message
        : typeof parsed?.detail === "string"
          ? parsed.detail
          : `Request failed with HTTP ${res.status}`;
    const code = typeof errObj.code === "string" ? errObj.code : "http_error";
    throw new ApiError(detail, res.status, code);
  }

  return parsed as T;
}

export const api = {
  getHealth: () => request<HealthResponse>("/health", { timeoutMs: 8_000 }),
  getDependenciesHealth: () =>
    request<DependenciesHealthResponse>("/health/dependencies", { timeoutMs: 8_000 }),

  listRepositories: () => request<Repository[]>("/api/repositories"),
  getRepository: (repoId: string) => request<Repository>(`/api/repositories/${repoId}`),
  registerRepository: (url: string) =>
    request<Repository>("/api/repositories", {
      method: "POST",
      body: JSON.stringify({ url }),
      timeoutMs: 25_000,
    }),
  triggerIndex: (repoId: string) =>
    request<{ repository_id: string; status: string; message: string }>(
      `/api/repositories/${repoId}/index`,
      { method: "POST" }
    ),
  deleteRepository: (repoId: string) =>
    request<void>(`/api/repositories/${repoId}`, { method: "DELETE" }),

  listFiles: (repoId: string) =>
    request<IndexedFileSummary[]>(`/api/repositories/${repoId}/files`),
  getFileDetail: (repoId: string, filePath: string) => {
    const encoded = filePath
      .split("/")
      .map((seg) => encodeURIComponent(seg))
      .join("/");
    return request<IndexedFileDetail>(`/api/repositories/${repoId}/files/${encoded}`);
  },

  askCodebase: (payload: { repository_id: string; question: string; top_k?: number }) =>
    request<ChatResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 130_000,
    }),
  getQueryHistory: (repoId?: string) =>
    request<QueryHistoryItem[]>(
      repoId ? `/api/chat/history?repository_id=${encodeURIComponent(repoId)}` : "/api/chat/history"
    ),

  startInvestigation: (payload: {
    repository_id: string;
    bug_description: string;
    stack_trace?: string;
  }) =>
    request<Investigation>("/api/investigations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getInvestigation: (investigationId: string) =>
    request<Investigation>(`/api/investigations/${investigationId}`),
  listInvestigations: (repoId?: string) =>
    request<Investigation[]>(
      repoId
        ? `/api/investigations?repository_id=${encodeURIComponent(repoId)}`
        : "/api/investigations"
    ),

  runEvaluation: (payload: {
    repository_id: string;
    top_k?: number;
    run_llm_quality_check?: boolean;
  }) =>
    request<EvaluationRun>("/api/evaluation/run", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 180_000,
    }),
  getEvaluationResults: (repoId?: string) =>
    request<EvaluationRun[]>(
      repoId
        ? `/api/evaluation/results?repository_id=${encodeURIComponent(repoId)}`
        : "/api/evaluation/results"
    ),

  getSettings: () => request<RuntimeSettings>("/api/settings"),
  updateSettings: (payload: Partial<RuntimeSettings>) =>
    request<RuntimeSettings>("/api/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
};
