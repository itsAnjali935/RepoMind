import { useMutation, useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Bug,
  Code2,
  FolderGit2,
  FolderTree,
  Loader2,
  MessageSquareCode,
  Plus,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { useNavigate } from "react-router-dom";
import { EvidenceBadge } from "@/components/EvidenceBadge";
import { statusTone } from "@/components/Layout";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  EmptyState,
  Skeleton,
} from "@/components/ui/primitives";
import { useRepoContext } from "@/context/RepoContext";
import { api } from "@/lib/api";
import { formatTimestamp } from "@/lib/utils";

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  const secs = ms / 1000;
  if (secs < 60) return `${secs.toFixed(1)}s`;
  const mins = Math.floor(secs / 60);
  const rem = Math.round(secs % 60);
  return `${mins}m ${rem}s`;
}

function formatQueryType(reqType: string): string {
  switch (reqType) {
    case "bug_investigation":
      return "Bug Investigation";
    case "architecture":
      return "Architecture";
    case "dependency":
      return "Dependencies";
    default:
      return "Code Question";
  }
}

export function OverviewPage() {
  const navigate = useNavigate();
  const {
    selectedRepo,
    isLoadingRepos,
    reposError,
    refreshRepositories,
    setSelectedRepoId,
    openAddRepoModal,
  } = useRepoContext();

  const {
    data: recentQueries = [],
    isLoading: isLoadingQueries,
    error: queriesError,
  } = useQuery({
    queryKey: ["query-history", selectedRepo?.id],
    queryFn: () => api.getQueryHistory(selectedRepo?.id),
    enabled: Boolean(selectedRepo),
  });

  const indexMutation = useMutation({
    mutationFn: (repoId: string) => api.triggerIndex(repoId),
    onSuccess: refreshRepositories,
  });

  const deleteMutation = useMutation({
    mutationFn: (repoId: string) => api.deleteRepository(repoId),
    onSuccess: async () => {
      setSelectedRepoId(null);
      await refreshRepositories();
    },
  });

  if (isLoadingRepos) {
    return (
      <div className="space-y-8">
        <div className="space-y-3">
          <Skeleton className="h-12 w-72" />
          <Skeleton className="h-4 w-96" />
        </div>
        <Skeleton className="h-24 w-full" />
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Skeleton className="h-40 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      </div>
    );
  }

  if (reposError) {
    return (
      <div className="space-y-6">
        <h1 className="text-4xl font-bold tracking-tight text-[#111111] sm:text-5xl">
          Overview
        </h1>
        <Alert tone="danger" title="Unable to load repositories">
          {reposError.message}{" "}
          <button
            type="button"
            onClick={() => refreshRepositories()}
            className="ml-1 font-medium text-[#111111] underline"
          >
            Retry
          </button>
        </Alert>
      </div>
    );
  }

  if (!selectedRepo) {
    return (
      <div className="space-y-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-4xl font-bold tracking-tight text-[#111111] sm:text-5xl">
              RepoMind
            </h1>
            <p className="mt-2 text-base text-[#525252]">
              Understand unfamiliar codebases and investigate bugs in plain English.
            </p>
          </div>
          <Button onClick={openAddRepoModal}>
            <Plus className="h-4 w-4" />
            Add Repository
          </Button>
        </div>

        <EmptyState
          icon={<FolderGit2 className="h-5 w-5" />}
          title="Add a GitHub repository to get started"
          description="Paste any public Python repository URL from GitHub. RepoMind will read its files and prepare it for Q&A and bug tracing."
          action={
            <Button onClick={openAddRepoModal}>
              <Plus className="h-4 w-4" />
              Add Your First Repository
            </Button>
          }
        />
      </div>
    );
  }

  const isIndexing = selectedRepo.status === "cloning" || selectedRepo.status === "indexing";
  const isReady = selectedRepo.status === "indexed" || selectedRepo.status === "partial";
  const showStatusNotice =
    isIndexing || selectedRepo.status === "failed" || selectedRepo.status === "partial";

  return (
    <div className="space-y-10">
      {/* Huge RepoMind Title & Active Repository */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 space-y-2.5">
          <h1 className="text-5xl font-extrabold tracking-tight text-[#111111] sm:text-6xl">
            RepoMind
          </h1>
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="text-lg font-semibold text-[#111111]">
              {selectedRepo.owner}/{selectedRepo.name}
            </span>
            <Badge tone={statusTone(selectedRepo.status)} className="px-2.5 py-0.5 text-xs">
              {isIndexing && <Loader2 className="h-3 w-3 animate-spin" />}
              {selectedRepo.status === "indexed" ? "Ready" : selectedRepo.status}
            </Badge>
          </div>
          <p className="text-sm text-[#525252]">
            {isReady
              ? "Indexed and ready for questions, bug investigations, and file browsing."
              : "Index this repository to start asking questions and investigating bugs."}
          </p>
        </div>

        <div className="flex items-center gap-2 pt-1">
          <Button
            variant="secondary"
            size="sm"
            disabled={isIndexing || indexMutation.isPending}
            onClick={() => indexMutation.mutate(selectedRepo.id)}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isIndexing ? "animate-spin" : ""}`} />
            {selectedRepo.last_indexed_at ? "Re-index" : "Start Indexing"}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={isIndexing || deleteMutation.isPending}
            onClick={() => deleteMutation.mutate(selectedRepo.id)}
          >
            <Trash2 className="h-3.5 w-3.5" />
            Remove
          </Button>
        </div>
      </div>

      {indexMutation.error && (
        <Alert tone="danger" title="Indexing request failed">
          {(indexMutation.error as Error).message}
        </Alert>
      )}

      {deleteMutation.error && (
        <Alert tone="danger" title="Could not remove repository">
          {(deleteMutation.error as Error).message}
        </Alert>
      )}

      {showStatusNotice && selectedRepo.status_message && (
        <Alert
          tone={
            selectedRepo.status === "failed"
              ? "danger"
              : selectedRepo.status === "partial"
                ? "warning"
                : "info"
          }
          title={isIndexing ? "Indexing in progress" : "Repository notice"}
        >
          {selectedRepo.status_message}
        </Alert>
      )}

      {/* Single Clean Summary Strip */}
      <div className="grid grid-cols-1 divide-y divide-[#E5E5E5] rounded-lg border border-[#E5E5E5] bg-[#FAFAFA] sm:grid-cols-3 sm:divide-x sm:divide-y-0">
        <div className="px-6 py-5">
          <div className="text-xs font-medium text-[#525252]">Files Indexed</div>
          <div className="mt-1 text-3xl font-semibold tracking-tight text-[#111111]">
            {selectedRepo.indexed_files_count.toLocaleString()}
          </div>
        </div>
        <div className="px-6 py-5">
          <div className="text-xs font-medium text-[#525252]">Searchable Code Chunks</div>
          <div className="mt-1 text-3xl font-semibold tracking-tight text-[#111111]">
            {selectedRepo.indexed_chunks_count.toLocaleString()}
          </div>
        </div>
        <div className="px-6 py-5">
          <div className="text-xs font-medium text-[#525252]">Last Updated</div>
          <div className="mt-1 text-2xl font-semibold tracking-tight text-[#111111]">
            {formatTimestamp(selectedRepo.last_indexed_at)}
          </div>
        </div>
      </div>

      {/* Two Clear Primary Workflows */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[#111111]">What would you like to do?</h2>
          <button
            type="button"
            disabled={!isReady}
            onClick={() => navigate("/explorer")}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[#525252] transition-colors hover:text-[#111111] disabled:opacity-40"
          >
            <FolderTree className="h-3.5 w-3.5" />
            Browse all {selectedRepo.indexed_files_count} files →
          </button>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Card className="transition-colors hover:border-[#111111]">
            <CardContent className="flex h-full flex-col justify-between gap-5 p-6">
              <div className="space-y-2">
                <div className="flex h-9 w-9 items-center justify-center rounded-md border border-[#E5E5E5] bg-[#F5F5F5] text-[#111111]">
                  <MessageSquareCode className="h-4 w-4" />
                </div>
                <h3 className="text-base font-semibold text-[#111111]">Ask a Question</h3>
                <p className="text-sm leading-relaxed text-[#525252]">
                  Ask how features work, where logic lives, or how files connect. Every answer cites
                  real lines of code.
                </p>
              </div>
              <div>
                <Button disabled={!isReady} onClick={() => navigate("/ask")}>
                  Ask Codebase
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </div>
            </CardContent>
          </Card>

          <Card className="transition-colors hover:border-[#111111]">
            <CardContent className="flex h-full flex-col justify-between gap-5 p-6">
              <div className="space-y-2">
                <div className="flex h-9 w-9 items-center justify-center rounded-md border border-[#E5E5E5] bg-[#F5F5F5] text-[#111111]">
                  <Bug className="h-4 w-4" />
                </div>
                <h3 className="text-base font-semibold text-[#111111]">Investigate a Bug</h3>
                <p className="text-sm leading-relaxed text-[#525252]">
                  Paste an error message or Python stack trace to find likely causes and clear next
                  debugging steps.
                </p>
              </div>
              <div>
                <Button
                  variant="secondary"
                  disabled={!isReady}
                  onClick={() => navigate("/investigator")}
                >
                  Open Bug Investigator
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      {/* Simplified Recent Queries */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[#111111]">Recent Questions</h2>
          {recentQueries.length > 0 && (
            <span className="text-xs text-[#737373]">{recentQueries.length} total</span>
          )}
        </div>

        <Card>
          <CardContent className="p-0 sm:p-0">
            {isLoadingQueries ? (
              <div className="space-y-2.5 p-5">
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-10 w-full" />
              </div>
            ) : queriesError ? (
              <div className="p-4">
                <Alert tone="danger" title="Could not load recent questions">
                  {(queriesError as Error).message}
                </Alert>
              </div>
            ) : recentQueries.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-10 text-center">
                <Code2 className="h-5 w-5 text-[#737373]" />
                <p className="mt-2 text-xs text-[#525252]">
                  Your recent questions for this repository will appear here.
                </p>
              </div>
            ) : (
              <div className="divide-y divide-[#E5E5E5]">
                {recentQueries.slice(0, 5).map((q) => (
                  <div
                    key={q.id}
                    className="flex flex-col justify-between gap-3 px-5 py-4 sm:flex-row sm:items-center"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="truncate text-sm font-medium text-[#111111]">
                        {q.question}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-xs text-[#737373]">
                        <span>{formatQueryType(q.request_type)}</span>
                        <span>·</span>
                        <span>{q.citations_json.length} citations</span>
                        <span>·</span>
                        <span>{formatDuration(q.execution_ms)}</span>
                        <span>·</span>
                        <span>{formatTimestamp(q.created_at)}</span>
                      </div>
                    </div>
                    <div className="shrink-0">
                      <EvidenceBadge label={q.evidence_label} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
