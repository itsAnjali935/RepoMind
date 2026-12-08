import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { BarChart3, CheckCircle2, Loader2, Play, RotateCcw, XCircle } from "lucide-react";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  EmptyState,
  Skeleton,
} from "@/components/ui/primitives";
import { useRepoContext } from "@/context/RepoContext";
import { ApiError, api } from "@/lib/api";
import { formatTimestamp } from "@/lib/utils";

export function EvaluationPage() {
  const { selectedRepo, openAddRepoModal } = useRepoContext();
  const [runLlmCheck, setRunLlmCheck] = useState(false);

  const isReady =
    selectedRepo && (selectedRepo.status === "indexed" || selectedRepo.status === "partial");

  const {
    data: runs = [],
    isLoading,
    error: fetchError,
    refetch,
  } = useQuery({
    queryKey: ["evaluation-results", selectedRepo?.id],
    queryFn: () => api.getEvaluationResults(selectedRepo?.id),
    enabled: Boolean(selectedRepo),
  });

  const runMutation = useMutation({
    mutationFn: () =>
      api.runEvaluation({
        repository_id: selectedRepo!.id,
        run_llm_quality_check: runLlmCheck,
      }),
    onSuccess: () => refetch(),
  });

  const latest = runs[0] ?? null;
  const runErr = runMutation.error as ApiError | Error | null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-[#111111] sm:text-4xl">
            Evaluation
          </h1>
          <p className="mt-1.5 text-sm text-[#525252]">
            Measure Recall@k, Mean Reciprocal Rank, citation validity, and abstention accuracy.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-[#111111]">
            <input
              type="checkbox"
              checked={runLlmCheck}
              onChange={(e) => setRunLlmCheck(e.target.checked)}
              className="h-4 w-4 rounded border-[#D4D4D4] accent-[#111111]"
            />
            Include end-to-end LLM check
          </label>
          <Button
            disabled={!isReady || runMutation.isPending}
            onClick={() => runMutation.mutate()}
          >
            {runMutation.isPending ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Running Benchmark...
              </>
            ) : (
              <>
                <Play className="h-4 w-4" />
                Run Evaluation
              </>
            )}
          </Button>
        </div>
      </div>

      {!selectedRepo && (
        <EmptyState
          icon={<BarChart3 className="h-5 w-5" />}
          title="No repository selected"
          description="Select or add an indexed repository in the sidebar to run evaluation benchmarks."
          action={<Button onClick={openAddRepoModal}>Add Repository</Button>}
        />
      )}

      {selectedRepo && !isReady && (
        <Alert tone="warning" title="Repository not indexed">
          Repository status is currently <strong>{selectedRepo.status}</strong>. Complete indexing
          before running benchmarks.
        </Alert>
      )}

      {fetchError && (
        <Alert tone="danger" title="Could not load evaluation results">
          {(fetchError as Error).message}
        </Alert>
      )}

      {runErr && (
        <Alert
          tone="danger"
          title={runErr instanceof ApiError && runErr.isTimeout ? "Evaluation timed out" : "Evaluation failed"}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>{runErr.message}</span>
            <Button variant="secondary" size="sm" onClick={() => runMutation.mutate()}>
              <RotateCcw className="h-3.5 w-3.5" />
              Retry
            </Button>
          </div>
        </Alert>
      )}

      {selectedRepo && isLoading && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      )}

      {selectedRepo && !isLoading && !latest && (
        <EmptyState
          icon={<BarChart3 className="h-5 w-5" />}
          title="Not evaluated"
          description={`No evaluation benchmark has been run for ${selectedRepo.owner}/${selectedRepo.name}. Run the evaluation suite to compute real Recall@k, MRR, and citation validity metrics.`}
          action={
            <Button disabled={!isReady || runMutation.isPending} onClick={() => runMutation.mutate()}>
              <Play className="h-4 w-4" />
              Run Evaluation
            </Button>
          }
        />
      )}

      {latest && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardContent className="space-y-1">
                <div className="text-xs text-[#525252]">Recall@{latest.top_k}</div>
                <div className="text-2xl font-semibold tracking-tight text-[#111111]">
                  {(latest.recall_at_k * 100).toFixed(1)}%
                </div>
                <div className="text-[11px] text-[#737373]">Positive retrieval hit rate</div>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="space-y-1">
                <div className="text-xs text-[#525252]">Mean Reciprocal Rank</div>
                <div className="text-2xl font-semibold tracking-tight text-[#111111]">
                  {latest.mrr.toFixed(3)}
                </div>
                <div className="text-[11px] text-[#737373]">Ranking quality of first hit</div>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="space-y-1">
                <div className="text-xs text-[#525252]">Citation Validity</div>
                <div className="text-2xl font-semibold tracking-tight text-[#111111]">
                  {(latest.citation_validity_rate * 100).toFixed(1)}%
                </div>
                <div className="text-[11px] text-[#737373]">Path &amp; line-bound checks</div>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="space-y-1">
                <div className="text-xs text-[#525252]">Abstention Accuracy</div>
                <div className="text-2xl font-semibold tracking-tight text-[#111111]">
                  {latest.abstention_accuracy !== null
                    ? `${(latest.abstention_accuracy * 100).toFixed(1)}%`
                    : "N/A"}
                </div>
                <div className="text-[11px] text-[#737373]">
                  {latest.passed_cases}/{latest.total_cases} total cases passed
                </div>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader className="flex-wrap">
              <div>
                <div className="text-sm font-semibold text-[#111111]">{latest.benchmark_name}</div>
                <div className="mt-0.5 text-[11px] text-[#525252]">
                  Run #{latest.id} · {formatTimestamp(latest.created_at)} · commit{" "}
                  <code className="font-mono">
                    {String(latest.config_snapshot.commit_sha || "").slice(0, 7)}
                  </code>{" "}
                  · embedding{" "}
                  <code className="font-mono">
                    {String(latest.config_snapshot.embedding_model || "")}
                  </code>
                </div>
              </div>
              <Badge tone="solid">
                {latest.passed_cases}/{latest.total_cases} passed
              </Badge>
            </CardHeader>
            <CardContent className="overflow-x-auto p-0 sm:p-0">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#E5E5E5] bg-[#F5F5F5] text-[11px] font-semibold uppercase tracking-wider text-[#525252]">
                  <tr>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5">Case</th>
                    <th className="px-4 py-2.5">Expected Source</th>
                    <th className="px-4 py-2.5">RR</th>
                    <th className="px-4 py-2.5">Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E5E5E5]">
                  {latest.case_results.map((c) => (
                    <tr key={c.case_id} className="transition-colors hover:bg-[#FAFAFA]">
                      <td className="px-4 py-3">
                        {c.passed ? (
                          <Badge tone="solid">
                            <CheckCircle2 className="h-3 w-3" />
                            Pass
                          </Badge>
                        ) : (
                          <Badge tone="outline">
                            <XCircle className="h-3 w-3" />
                            Fail
                          </Badge>
                        )}
                      </td>
                      <td className="max-w-md px-4 py-3">
                        <div className="font-mono text-[11px] font-medium text-[#111111]">
                          {c.case_id}
                        </div>
                        <div className="truncate text-[#525252]">{c.question}</div>
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-[#111111]">
                        {c.expected_source_file ? (
                          <>
                            {c.expected_source_file}
                            {c.expected_line_range
                              ? `:${c.expected_line_range[0]}-${c.expected_line_range[1]}`
                              : ""}
                          </>
                        ) : (
                          <span className="text-[#525252]">Abstention probe</span>
                        )}
                      </td>
                      <td className="px-4 py-3 font-mono text-[#111111]">
                        {c.sufficient_evidence_exists ? c.reciprocal_rank.toFixed(2) : "—"}
                      </td>
                      <td className="px-4 py-3 text-[#525252]">{c.notes}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
