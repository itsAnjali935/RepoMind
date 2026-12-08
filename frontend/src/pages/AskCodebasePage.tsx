import { useState, type FormEvent, type KeyboardEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AlertTriangle,
  CheckCircle2,
  FileCode2,
  GitBranch,
  Loader2,
  MessageSquareCode,
  RotateCcw,
  Send,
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
  Textarea,
} from "@/components/ui/primitives";
import { useRepoContext } from "@/context/RepoContext";
import { ApiError, api } from "@/lib/api";
import type { ChatResponse } from "@/types/api";

const EXAMPLE_QUESTIONS = [
  "Where is authentication or request validation implemented?",
  "Explain the main request lifecycle from entry point to response.",
  "Which functions call the core parsing or processing methods?",
  "What components could be affected if error handling changes?",
];

export function AskCodebasePage() {
  const { selectedRepo, openAddRepoModal } = useRepoContext();
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<ChatResponse | null>(null);
  const [viewerTarget, setViewerTarget] = useState<CodeLocationTarget | null>(null);

  const askMutation = useMutation({
    mutationFn: (q: string) =>
      api.askCodebase({
        repository_id: selectedRepo!.id,
        question: q,
      }),
    onSuccess: (data) => {
      setResult(data);
    },
  });

  const isReady =
    selectedRepo && (selectedRepo.status === "indexed" || selectedRepo.status === "partial");

  const submitQuestion = () => {
    if (!isReady || !question.trim() || askMutation.isPending) return;
    askMutation.mutate(question.trim());
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    submitQuestion();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      submitQuestion();
    }
  };

  const mutationError = askMutation.error as ApiError | Error | null;
  const isTimeout = mutationError instanceof ApiError && mutationError.isTimeout;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight text-[#111111] sm:text-4xl">
          Ask Codebase
        </h1>
        <p className="mt-1.5 text-sm text-[#525252]">
          Ask natural-language questions about architecture, call flows, and implementation details.
        </p>
      </div>

      {!selectedRepo && (
        <EmptyState
          icon={<MessageSquareCode className="h-5 w-5" />}
          title="No repository selected"
          description="Add or choose an indexed repository from the sidebar before asking codebase questions."
          action={<Button onClick={openAddRepoModal}>Add Repository</Button>}
        />
      )}

      {selectedRepo && !isReady && (
        <Alert tone="warning" title="Repository is not indexed yet">
          Current status is <strong>{selectedRepo.status}</strong>. Wait for indexing to complete on
          Overview before asking questions.
        </Alert>
      )}

      {selectedRepo && (
        <Card>
          <CardContent className="space-y-4">
            <form onSubmit={handleSubmit} className="space-y-3">
              <div className="flex items-center justify-between">
                <label htmlFor="ask-question-input" className="text-xs font-medium text-[#111111]">
                  Question for {selectedRepo.owner}/{selectedRepo.name}
                </label>
                <span className="text-[11px] text-[#737373]">Ctrl + Enter to submit</span>
              </div>
              <Textarea
                id="ask-question-input"
                rows={3}
                placeholder="Example: Where is request validation implemented and which functions call it?"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={handleKeyDown}
                disabled={!isReady || askMutation.isPending}
              />
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex flex-wrap gap-1.5">
                  {EXAMPLE_QUESTIONS.map((ex) => (
                    <button
                      key={ex}
                      type="button"
                      disabled={!isReady || askMutation.isPending}
                      onClick={() => setQuestion(ex)}
                      className="rounded border border-[#E5E5E5] bg-[#F5F5F5] px-2.5 py-1 text-left text-[11px] text-[#525252] transition-colors hover:border-[#111111] hover:text-[#111111] disabled:opacity-50"
                    >
                      {ex}
                    </button>
                  ))}
                </div>
                <Button
                  type="submit"
                  className="shrink-0"
                  disabled={!isReady || !question.trim() || askMutation.isPending}
                >
                  {askMutation.isPending ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Analyzing...
                    </>
                  ) : (
                    <>
                      <Send className="h-4 w-4" />
                      Ask Agent
                    </>
                  )}
                </Button>
              </div>
            </form>

            {askMutation.isPending && (
              <Alert tone="info" title="Running LangGraph agent">
                Retrieving dense + BM25 chunks, analyzing AST calls, generating answer via Ollama,
                and verifying citations against indexed files...
              </Alert>
            )}

            {mutationError && (
              <Alert
                tone="danger"
                title={isTimeout ? "Request timed out" : "Question failed"}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>{mutationError.message}</span>
                  <Button variant="secondary" size="sm" onClick={submitQuestion}>
                    <RotateCcw className="h-3.5 w-3.5" />
                    Retry
                  </Button>
                </div>
              </Alert>
            )}
          </CardContent>
        </Card>
      )}

      {/* Results Split View */}
      {result && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          {/* Answer & Citations */}
          <div className="space-y-4 lg:col-span-2">
            <Card>
              <CardHeader className="flex-wrap">
                <div className="flex flex-wrap items-center gap-2">
                  <EvidenceBadge label={result.evidence_label} />
                  <Badge tone="muted">{result.request_type}</Badge>
                  <Badge tone="muted">{result.execution_ms} ms</Badge>
                </div>
                <span className="font-mono text-[11px] text-[#737373]">{result.model_used}</span>
              </CardHeader>
              <CardContent className="space-y-4">
                {(result.evidence_label === "insufficient_evidence" ||
                  result.uncertainty_notice) && (
                  <Alert
                    tone={result.evidence_label === "insufficient_evidence" ? "warning" : "info"}
                    title="Evidence & Verification Notice"
                  >
                    {result.uncertainty_notice ||
                      "Retrieved repository evidence is insufficient to confirm all details."}
                  </Alert>
                )}

                <div className="markdown-body">
                  <Markdown remarkPlugins={[remarkGfm]}>{result.answer}</Markdown>
                </div>
              </CardContent>
            </Card>

            {/* Verified Citations */}
            <Card>
              <CardHeader>
                <span className="text-sm font-semibold text-[#111111]">
                  Verified Source Citations
                </span>
                <Badge tone="solid">{result.citations.length} verified</Badge>
              </CardHeader>
              <CardContent>
                {result.citations.length === 0 ? (
                  <p className="text-xs text-[#525252]">
                    No verified file and line citations were attached to this answer.
                  </p>
                ) : (
                  <div className="space-y-3">
                    {result.citations.map((cit, idx) => (
                      <div
                        key={`${cit.file_path}:${cit.start_line}:${idx}`}
                        className="space-y-2 rounded-md border border-[#E5E5E5] bg-[#FAFAFA] p-3.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <button
                            type="button"
                            onClick={() =>
                              setViewerTarget({
                                repositoryId: result.repository_id,
                                filePath: cit.file_path,
                                startLine: cit.start_line,
                                endLine: cit.end_line,
                                claim: cit.claim,
                              })
                            }
                            className="inline-flex items-center gap-1.5 font-mono text-xs font-semibold text-[#111111] underline decoration-[#A3A3A3] underline-offset-4 hover:decoration-[#111111]"
                          >
                            <FileCode2 className="h-3.5 w-3.5" />
                            {cit.file_path}:{cit.start_line}–{cit.end_line}
                          </button>
                          <Badge tone="solid">
                            <CheckCircle2 className="h-3 w-3" />
                            path &amp; lines verified
                          </Badge>
                        </div>
                        <p className="text-xs text-[#262626]">{cit.claim}</p>
                        {cit.snippet && (
                          <pre className="max-h-44 overflow-auto rounded border border-[#E5E5E5] bg-white p-2.5 font-mono text-[11px] leading-relaxed text-[#111111]">
                            {cit.snippet}
                          </pre>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {result.rejected_citations.length > 0 && (
                  <div className="mt-4 rounded-md border border-dashed border-[#A3A3A3] bg-[#F5F5F5] p-3">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-[#111111]">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      {result.rejected_citations.length} unverified citation(s) filtered out
                    </div>
                    <ul className="mt-1.5 space-y-1 text-[11px] text-[#525252]">
                      {result.rejected_citations.map((rc, i) => (
                        <li key={i}>
                          <code className="font-mono text-[#111111]">
                            {rc.file_path}:{rc.start_line}-{rc.end_line}
                          </code>{" "}
                          — {rc.verification_note}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Evidence & Agent Trace Panel */}
          <div className="space-y-4">
            <Card>
              <CardHeader>
                <span className="text-sm font-semibold text-[#111111]">Retrieved Snippets</span>
                <Badge tone="muted">{result.evidence.length}</Badge>
              </CardHeader>
              <CardContent className="space-y-2.5">
                {result.evidence.length === 0 ? (
                  <p className="text-xs text-[#525252]">No matching code chunks retrieved.</p>
                ) : (
                  result.evidence.map((ev) => (
                    <div
                      key={ev.chunk_id}
                      className="space-y-1.5 rounded-md border border-[#E5E5E5] bg-[#FAFAFA] p-2.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            setViewerTarget({
                              repositoryId: result.repository_id,
                              filePath: ev.file_path,
                              startLine: ev.start_line,
                              endLine: ev.end_line,
                              claim: `Retrieved ${ev.symbol_name}`,
                            })
                          }
                          className="truncate font-mono text-[11px] font-medium text-[#111111] underline decoration-[#A3A3A3] underline-offset-2 hover:decoration-[#111111]"
                        >
                          {ev.file_path}:{ev.start_line}-{ev.end_line}
                        </button>
                        <Badge tone="muted">{ev.retrieval_source}</Badge>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-[10px] text-[#525252]">
                        <span className="font-mono text-[#111111]">{ev.symbol_name}</span>
                        <span>RRF {ev.rrf_score.toFixed(4)}</span>
                        {ev.dense_score !== null && <span>Dense {ev.dense_score.toFixed(3)}</span>}
                        {ev.bm25_score !== null && <span>BM25 {ev.bm25_score.toFixed(2)}</span>}
                      </div>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <span className="text-sm font-semibold text-[#111111]">Agent Steps</span>
              </CardHeader>
              <CardContent className="space-y-2">
                {result.investigation_steps.map((step, idx) => (
                  <div
                    key={idx}
                    className="rounded-md border border-[#E5E5E5] bg-[#FAFAFA] px-2.5 py-2 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-medium text-[#111111]">{step.step}</span>
                      <Badge
                        tone={
                          step.status === "completed"
                            ? "solid"
                            : step.status === "warning"
                              ? "dashed"
                              : step.status === "failed"
                                ? "outline"
                                : "muted"
                        }
                      >
                        {step.status}
                      </Badge>
                    </div>
                    <p className="mt-1 text-[11px] text-[#525252]">{step.summary}</p>
                  </div>
                ))}
              </CardContent>
            </Card>

            {result.dependency_relations.length > 0 && (
              <Card>
                <CardHeader>
                  <span className="flex items-center gap-1.5 text-sm font-semibold text-[#111111]">
                    <GitBranch className="h-3.5 w-3.5" />
                    Call &amp; Import Relations
                  </span>
                </CardHeader>
                <CardContent className="space-y-1.5 text-[11px]">
                  {result.dependency_relations.slice(0, 10).map((rel, idx) => (
                    <div
                      key={idx}
                      className="flex items-center justify-between gap-2 text-[#262626]"
                    >
                      <span className="truncate font-mono">
                        {rel.caller} → {rel.callee}
                      </span>
                      <Badge
                        tone={rel.relationship_type === "statically_observed" ? "solid" : "dashed"}
                      >
                        {rel.relationship_type === "statically_observed" ? "static" : "inferred"}
                      </Badge>
                    </div>
                  ))}
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      )}

      <CodeViewerModal target={viewerTarget} onClose={() => setViewerTarget(null)} />
    </div>
  );
}
