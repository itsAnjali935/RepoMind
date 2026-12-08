import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, RefreshCw, Save, Server, Terminal } from "lucide-react";
import { statusTone } from "@/components/Layout";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  Input,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";

export function SettingsPage() {
  const queryClient = useQueryClient();

  const {
    data: health,
    isFetching: isFetchingHealth,
    refetch: refetchHealth,
  } = useQuery({
    queryKey: ["health"],
    queryFn: api.getHealth,
    retry: false,
  });

  const {
    data: deps,
    isFetching: isFetchingDeps,
    error: depsError,
    refetch: refetchDeps,
  } = useQuery({
    queryKey: ["health-dependencies"],
    queryFn: api.getDependenciesHealth,
    retry: false,
  });

  const { data: runtime, error: settingsError } = useQuery({
    queryKey: ["runtime-settings"],
    queryFn: api.getSettings,
  });

  const [topK, setTopK] = useState("8");
  const [denseTopK, setDenseTopK] = useState("12");
  const [bm25TopK, setBm25TopK] = useState("12");
  const [rrfK, setRrfK] = useState("60");
  const [ollamaModel, setOllamaModel] = useState("");
  const [savedNotice, setSavedNotice] = useState(false);

  useEffect(() => {
    if (!runtime) return;
    setTopK(String(runtime.retrieval_top_k));
    setDenseTopK(String(runtime.dense_top_k));
    setBm25TopK(String(runtime.bm25_top_k));
    setRrfK(String(runtime.rrf_k));
    setOllamaModel(runtime.ollama_model);
  }, [runtime]);

  const updateMutation = useMutation({
    mutationFn: () =>
      api.updateSettings({
        retrieval_top_k: Number(topK),
        dense_top_k: Number(denseTopK),
        bm25_top_k: Number(bm25TopK),
        rrf_k: Number(rrfK),
        ollama_model: ollamaModel.trim(),
      }),
    onSuccess: async () => {
      setSavedNotice(true);
      await queryClient.invalidateQueries({ queryKey: ["runtime-settings"] });
      await queryClient.invalidateQueries({ queryKey: ["health-dependencies"] });
      window.setTimeout(() => setSavedNotice(false), 3500);
    },
  });

  const handleSave = (e: FormEvent) => {
    e.preventDefault();
    updateMutation.mutate();
  };

  const rechecking = isFetchingHealth || isFetchingDeps;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-[#111111] sm:text-4xl">
            Settings &amp; Dependencies
          </h1>
          <p className="mt-1.5 text-sm text-[#525252]">
            Inspect FastAPI, Qdrant, Ollama, and embedding readiness, and adjust retrieval parameters.
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          disabled={rechecking}
          onClick={() => {
            refetchHealth();
            refetchDeps();
          }}
        >
          <RefreshCw className={`h-3.5 w-3.5 ${rechecking ? "animate-spin" : ""}`} />
          Recheck Dependencies
        </Button>
      </div>

      {depsError && (
        <Alert tone="danger" title="FastAPI backend unreachable">
          {(depsError as Error).message}
        </Alert>
      )}

      {/* Dependency Status Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <span className="flex items-center gap-2 text-sm font-semibold text-[#111111]">
              <Server className="h-4 w-4" />
              FastAPI Backend &amp; SQLite
            </span>
            <Badge tone={health ? statusTone(health.database_status) : "outline"}>
              {health ? health.database_status : "unreachable"}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-1 text-xs text-[#525252]">
            <div>
              Version: <span className="font-mono text-[#111111]">{health?.version || "—"}</span>
            </div>
            <div>
              Overall status:{" "}
              <span className="font-mono text-[#111111]">{health?.status || "unreachable"}</span>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <span className="text-sm font-semibold text-[#111111]">Qdrant Vector Database</span>
            <Badge tone={statusTone(deps?.qdrant.status)}>{deps?.qdrant.status || "unknown"}</Badge>
          </CardHeader>
          <CardContent className="space-y-2.5 text-xs text-[#525252]">
            <p>{deps?.qdrant.detail || "Checking Qdrant connectivity..."}</p>
            {deps?.qdrant.setup_hint && <Alert tone="warning">{deps.qdrant.setup_hint}</Alert>}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <span className="text-sm font-semibold text-[#111111]">Ollama Local LLM</span>
            <Badge tone={statusTone(deps?.ollama.status)}>{deps?.ollama.status || "unknown"}</Badge>
          </CardHeader>
          <CardContent className="space-y-2.5 text-xs text-[#525252]">
            <p>{deps?.ollama.detail || "Checking Ollama connectivity..."}</p>
            {deps?.ollama.setup_hint && <Alert tone="warning">{deps.ollama.setup_hint}</Alert>}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <span className="text-sm font-semibold text-[#111111]">Embedding Model</span>
            <Badge tone={statusTone(deps?.embeddings.status)}>
              {deps?.embeddings.status || "unknown"}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-2.5 text-xs text-[#525252]">
            <p>{deps?.embeddings.detail || "Checking embedding provider..."}</p>
            {deps?.embeddings.setup_hint && (
              <Alert tone="warning">{deps.embeddings.setup_hint}</Alert>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Retrieval Configuration */}
      <Card>
        <CardHeader>
          <span className="text-sm font-semibold text-[#111111]">
            Retrieval &amp; Model Parameters
          </span>
        </CardHeader>
        <CardContent>
          {settingsError ? (
            <Alert tone="danger" title="Could not load runtime settings">
              {(settingsError as Error).message}
            </Alert>
          ) : (
            <form onSubmit={handleSave} className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
                <div className="space-y-1.5">
                  <label htmlFor="set-topk" className="text-xs font-medium text-[#111111]">
                    Final Top-K
                  </label>
                  <Input
                    id="set-topk"
                    type="number"
                    min={1}
                    max={30}
                    value={topK}
                    onChange={(e) => setTopK(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="set-dense-topk" className="text-xs font-medium text-[#111111]">
                    Dense Top-K
                  </label>
                  <Input
                    id="set-dense-topk"
                    type="number"
                    min={1}
                    max={50}
                    value={denseTopK}
                    onChange={(e) => setDenseTopK(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="set-bm25-topk" className="text-xs font-medium text-[#111111]">
                    BM25 Top-K
                  </label>
                  <Input
                    id="set-bm25-topk"
                    type="number"
                    min={1}
                    max={50}
                    value={bm25TopK}
                    onChange={(e) => setBm25TopK(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="set-rrfk" className="text-xs font-medium text-[#111111]">
                    RRF Constant (k)
                  </label>
                  <Input
                    id="set-rrfk"
                    type="number"
                    min={1}
                    max={200}
                    value={rrfK}
                    onChange={(e) => setRrfK(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="set-ollama-model" className="text-xs font-medium text-[#111111]">
                    Ollama Model
                  </label>
                  <Input
                    id="set-ollama-model"
                    value={ollamaModel}
                    onChange={(e) => setOllamaModel(e.target.value)}
                  />
                </div>
              </div>

              {updateMutation.error && (
                <Alert tone="danger" title="Could not save settings">
                  {(updateMutation.error as Error).message}
                </Alert>
              )}

              {savedNotice && (
                <Alert tone="success" title="Settings saved">
                  <span className="inline-flex items-center gap-1.5">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Runtime retrieval parameters updated.
                  </span>
                </Alert>
              )}

              <div className="flex justify-end">
                <Button type="submit" disabled={updateMutation.isPending}>
                  <Save className="h-3.5 w-3.5" />
                  {updateMutation.isPending ? "Saving..." : "Save Runtime Settings"}
                </Button>
              </div>
            </form>
          )}
        </CardContent>
      </Card>

      {/* Setup Guide */}
      <Card>
        <CardHeader>
          <span className="flex items-center gap-2 text-sm font-semibold text-[#111111]">
            <Terminal className="h-4 w-4" />
            Local Dependency Setup Guide
          </span>
        </CardHeader>
        <CardContent className="space-y-2.5 text-xs text-[#525252]">
          <p>Run Qdrant and Ollama locally without paid cloud APIs:</p>
          <pre className="overflow-x-auto rounded-md border border-[#E5E5E5] bg-[#F5F5F5] p-3.5 font-mono text-[11px] leading-relaxed text-[#111111]">
{`# 1. Start Qdrant vector database
docker compose up -d qdrant

# 2. Start Ollama and pull the default code model
ollama serve
ollama pull qwen2.5-coder:3b`}
          </pre>
        </CardContent>
      </Card>
    </div>
  );
}
