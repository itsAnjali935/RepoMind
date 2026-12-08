import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Bug,
  CheckCircle2,
  ClipboardList,
  FileCode2,
  Lightbulb,
  Loader2,
  Play,
} from "lucide-react";
import { CodeViewerModal, type CodeLocationTarget } from "@/components/CodeViewerModal";
import { EvidenceBadge } from "@/components/EvidenceBadge";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  EmptyState,
  Select,
  Textarea,
} from "@/components/ui/primitives";
import { useRepoContext } from "@/context/RepoContext";
import { api } from "@/lib/api";
import { formatTimestamp } from "@/lib/utils";
import type { Investigation } from "@/types/api";

export function BugInvestigatorPage() {
  const { repositories, selectedRepoId, setSelectedRepoId, openAddRepoModal } = useRepoContext();
  const [bugDescription, setBugDescription] = useState("");
  const [stackTrace, setStackTrace] = useState("");
  const [activeId, setActiveId] = useState<string | null>(null);
  const [viewerTarget, setViewerTarget] = useState<CodeLocationTarget | null>(null);

  const targetRepo = repositories.find((r) => r.id === selectedRepoId) ?? null;
  const isReady =
    targetRepo && (targetRepo.status === "indexed" || targetRepo.status === "partial");

  const { data: recentInvestigations = [], refetch: refetchList } = useQuery({
    queryKey: ["investigations", selectedRepoId],
    queryFn: () => api.listInvestigations(selectedRepoId || undefined),
    enabled: Boolean(selectedRepoId),
  });

  const {
    data: activeInvestigation,
    error: pollError,
  } = useQuery({
    queryKey: ["investigation", activeId],
    queryFn: () => api.getInvestigation(activeId!),
    enabled: Boolean(activeId),
    refetchInterval: (query) => {
      const inv = query.state.data as Investigation | undefined;
      if (!inv || inv.status === "pending" || inv.status === "running") {
        return 1500;
      }
      return false;
    },
  });

  const startMutation = useMutation({
    mutationFn: () =>
      api.startInvestigation({
        repository_id: targetRepo!.id,
        bug_description: bugDescription.trim(),
        stack_trace: stackTrace.trim() || undefined,
      }),
    onSuccess: async (created) => {
      setActiveId(created.id);
      await refetchList();
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!isReady || !bugDescription.trim() || startMutation.isPending) return;
    startMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight text-[#111111] sm:text-4xl">
          Bug Investigator
        </h1>
        <p className="mt-1.5 text-sm text-[#525252]">
          Submit a bug description or Python stack trace. Confirmed observations are strictly separated
          from inferred hypotheses.
        </p>
      </div>

      {repositories.length === 0 ? (
        <EmptyState
          icon={<Bug className="h-5 w-5" />}
          title="No repository available"
          description="Register and index a public Python repository before starting a bug investigation."
          action={<Button onClick={openAddRepoModal}>Add Repository</Button>}
        />
      ) : (
        <Card>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <div className="space-y-1.5">
                  <label htmlFor="inv-repo-select" className="text-xs font-medium text-[#111111]">
                    Target Repository
                  </label>
                  <Select
                    id="inv-repo-select"
                    value={selectedRepoId || ""}
                    onChange={(e) => setSelectedRepoId(e.target.value || null)}
                  >
                    {repositories.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.owner}/{r.name} ({r.status})
                      </option>
                    ))}
                  </Select>
                </div>
                <div className="space-y-1.5 md:col-span-2">
                  <label htmlFor="inv-bug-desc" className="text-xs font-medium text-[#111111]">
                    Bug Description
                  </label>
                  <Textarea
                    id="inv-bug-desc"
                    rows={2}
                    placeholder="Describe the failing behavior, edge case, or symptom..."
                    value={bugDescription}
                    onChange={(e) => setBugDescription(e.target.value)}
                    disabled={!isReady || startMutation.isPending}
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="inv-stack-trace" className="text-xs font-medium text-[#111111]">
                  Stack Trace / Error Output (optional)
                </label>
                <Textarea
                  id="inv-stack-trace"
                  rows={4}
                  className="font-mono text-xs"
                  placeholder={'Traceback (most recent call last):\n  File "app/auth.py", line 12, in verify_token\nValueError: Missing token'}
                  value={stackTrace}
                  onChange={(e) => setStackTrace(e.target.value)}
                  disabled={!isReady || startMutation.isPending}
                />
              </div>

              {!isReady && targetRepo && (
                <Alert tone="warning" title="Indexing required">
                  Selected repository status is <strong>{targetRepo.status}</strong>. Complete
                  indexing on Overview before running an investigation.
                </Alert>
              )}

              {startMutation.error && (
                <Alert tone="danger" title="Could not start investigation">
                  {(startMutation.error as Error).message}
                </Alert>
              )}

              <div className="flex justify-end">
                <Button
                  type="submit"
                  disabled={!isReady || !bugDescription.trim() || startMutation.isPending}
                >
                  {startMutation.isPending ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Starting...
                    </>
                  ) : (
                    <>
                      <Play className="h-4 w-4" />
                      Start Investigation
                    </>
                  )}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {pollError && (
        <Alert tone="danger" title="Failed to poll investigation status">
          {(pollError as Error).message}
        </Alert>
      )}

      {/* Active Investigation View */}
      {activeInvestigation && (
        <Card>
          <CardHeader className="flex-wrap">
            <div className="flex flex-wrap items-center gap-2">
              <Bug className="h-4 w-4 text-[#111111]" />
              <span className="text-sm font-semibold text-[#111111]">
                Investigation #{activeInvestigation.id}
              </span>
              <Badge
                tone={
                  activeInvestigation.status === "completed"
                    ? "solid"
                    : activeInvestigation.status === "failed"
                      ? "outline"
                      : "dashed"
                }
              >
                {(activeInvestigation.status === "pending" ||
                  activeInvestigation.status === "running") && (
                  <Loader2 className="h-3 w-3 animate-spin" />
                )}
                {activeInvestigation.status}
              </Badge>
              {activeInvestigation.evidence_label && (
                <EvidenceBadge label={activeInvestigation.evidence_label} />
              )}
            </div>
            <span className="font-mono text-xs text-[#737373]">
              {activeInvestigation.execution_ms > 0
                ? `${activeInvestigation.execution_ms} ms`
                : activeInvestigation.current_step}
            </span>
          </CardHeader>

          <CardContent className="space-y-5">
            {(activeInvestigation.status === "pending" ||
              activeInvestigation.status === "running") && (
              <Alert tone="info" title="Investigation running">
                {activeInvestigation.current_step ||
                  "Retrieving stack-trace symbols, checking dependencies, and verifying evidence..."}
              </Alert>
            )}

            {activeInvestigation.uncertainty_notice && (
              <Alert tone="warning" title="Uncertainty & Verification Notice">
                {activeInvestigation.uncertainty_notice}
              </Alert>
            )}

            {activeInvestigation.error_message && !activeInvestigation.uncertainty_notice && (
              <Alert tone="danger" title="Investigation Error">
                {activeInvestigation.error_message}
              </Alert>
            )}

            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[#525252]">
                Likely Root Cause Summary
              </h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[#111111]">
                {activeInvestigation.root_cause_summary ||
                  "Waiting for LangGraph investigation workflow to finish..."}
              </p>
            </div>

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {/* Confirmed Findings */}
              <div className="space-y-2.5 rounded-md border border-[#E5E5E5] bg-[#FAFAFA] p-4">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[#111111]">
                  <CheckCircle2 className="h-4 w-4" />
                  Confirmed Observations (Directly Observed)
                </div>
                {activeInvestigation.confirmed_findings.length === 0 ? (
                  <p className="text-xs text-[#737373]">No confirmed findings recorded.</p>
                ) : (
                  <ul className="list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-[#262626]">
                    {activeInvestigation.confirmed_findings.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                )}
              </div>

              {/* Hypotheses */}
              <div className="space-y-2.5 rounded-md border border-dashed border-[#A3A3A3] bg-[#F5F5F5] p-4">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[#111111]">
                  <Lightbulb className="h-4 w-4" />
                  Alternative &amp; Inferred Hypotheses
                </div>
                {activeInvestigation.hypotheses.length === 0 ? (
                  <p className="text-xs text-[#737373]">No alternative hypotheses generated.</p>
                ) : (
                  <div className="space-y-2">
                    {activeInvestigation.hypotheses.map((h, i) => (
                      <div
                        key={i}
                        className="rounded-md border border-[#E5E5E5] bg-white p-2.5 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-[#111111]">{h.title}</span>
                          <Badge tone={h.status === "confirmed_finding" ? "solid" : "dashed"}>
                            {h.status === "confirmed_finding" ? "confirmed" : "inferred"}
                          </Badge>
                        </div>
                        <p className="mt-1 leading-relaxed text-[#525252]">{h.explanation}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Diagnostic Steps */}
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#525252]">
                <ClipboardList className="h-3.5 w-3.5 text-[#111111]" />
                Suggested Diagnostic Steps
              </div>
              {activeInvestigation.diagnostic_steps.length === 0 ? (
                <p className="text-xs text-[#737373]">No diagnostic steps listed.</p>
              ) : (
                <ol className="list-decimal space-y-1.5 pl-5 text-xs leading-relaxed text-[#262626]">
                  {activeInvestigation.diagnostic_steps.map((step, i) => (
                    <li key={i}>{step}</li>
                  ))}
                </ol>
              )}
            </div>

            {/* Supporting Code Citations */}
            <div className="space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[#525252]">
                Supporting Code Evidence ({activeInvestigation.citations.length})
              </div>
              {activeInvestigation.citations.length === 0 ? (
                <p className="text-xs text-[#737373]">
                  No verified source citations were attached to this investigation.
                </p>
              ) : (
                <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
                  {activeInvestigation.citations.map((cit, idx) => (
                    <div
                      key={idx}
                      className="space-y-1.5 rounded-md border border-[#E5E5E5] bg-[#FAFAFA] p-3"
                    >
                      <button
                        type="button"
                        onClick={() =>
                          setViewerTarget({
                            repositoryId: activeInvestigation.repository_id,
                            filePath: cit.file_path,
                            startLine: cit.start_line,
                            endLine: cit.end_line,
                            claim: cit.claim,
                          })
                        }
                        className="inline-flex items-center gap-1.5 font-mono text-xs font-medium text-[#111111] underline decoration-[#A3A3A3] underline-offset-4 hover:decoration-[#111111]"
                      >
                        <FileCode2 className="h-3.5 w-3.5" />
                        {cit.file_path}:{cit.start_line}–{cit.end_line}
                      </button>
                      <p className="text-xs text-[#525252]">{cit.claim}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Past Investigations */}
      {recentInvestigations.length > 0 && (
        <Card>
          <CardHeader>
            <span className="text-sm font-semibold text-[#111111]">Investigation History</span>
            <Badge tone="muted">{recentInvestigations.length}</Badge>
          </CardHeader>
          <CardContent className="divide-y divide-[#E5E5E5] p-0">
            {recentInvestigations.map((inv) => {
              const selected = inv.id === activeId;
              return (
                <button
                  key={inv.id}
                  type="button"
                  onClick={() => setActiveId(inv.id)}
                  className={`flex w-full items-center justify-between gap-4 px-4 py-3 text-left transition-colors ${
                    selected ? "bg-[#F5F5F5]" : "hover:bg-[#FAFAFA]"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-[#111111]">
                      {inv.bug_description}
                    </div>
                    <div className="text-[11px] text-[#737373]">
                      #{inv.id} · {formatTimestamp(inv.created_at)}
                    </div>
                  </div>
                  <Badge
                    tone={
                      inv.status === "completed"
                        ? "solid"
                        : inv.status === "failed"
                          ? "outline"
                          : "dashed"
                    }
                  >
                    {inv.status}
                  </Badge>
                </button>
              );
            })}
          </CardContent>
        </Card>
      )}

      <CodeViewerModal target={viewerTarget} onClose={() => setViewerTarget(null)} />
    </div>
  );
}
