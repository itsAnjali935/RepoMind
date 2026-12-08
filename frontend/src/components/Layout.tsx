import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import {
  BarChart3,
  Bug,
  Check,
  FolderTree,
  LayoutDashboard,
  Loader2,
  Menu,
  MessageSquareCode,
  Plus,
  Settings,
  Terminal,
  X,
} from "lucide-react";
import {
  Alert,
  Badge,
  Button,
  Input,
  Modal,
  Select,
  type BadgeTone,
} from "@/components/ui/primitives";
import { useRepoContext } from "@/context/RepoContext";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/ask", label: "Ask Codebase", icon: MessageSquareCode },
  { to: "/investigator", label: "Bug Investigator", icon: Bug },
  { to: "/explorer", label: "Repository Explorer", icon: FolderTree },
  { to: "/evaluation", label: "Evaluation", icon: BarChart3 },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function statusTone(status?: string): BadgeTone {
  switch (status) {
    case "indexed":
    case "connected":
      return "solid";
    case "partial":
    case "degraded":
    case "cloning":
    case "indexing":
      return "dashed";
    case "failed":
    case "unavailable":
      return "outline";
    default:
      return "muted";
  }
}

export function Layout({ children }: { children: ReactNode }) {
  const {
    repositories,
    selectedRepo,
    selectedRepoId,
    setSelectedRepoId,
    dependenciesHealth,
    dependenciesError,
    refreshRepositories,
    addRepoModalOpen,
    setAddRepoModalOpen,
  } = useRepoContext();

  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [repoUrl, setRepoUrl] = useState("");
  const [autoIndex, setAutoIndex] = useState(true);
  const [addError, setAddError] = useState<string | null>(null);

  useEffect(() => {
    if (!mobileNavOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileNavOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileNavOpen]);

  const registerMutation = useMutation({
    mutationFn: async (url: string) => {
      const created = await api.registerRepository(url);
      if (autoIndex) {
        await api.triggerIndex(created.id);
      }
      return created;
    },
    onSuccess: async (created) => {
      await refreshRepositories();
      setSelectedRepoId(created.id);
      setRepoUrl("");
      setAddError(null);
      setAddRepoModalOpen(false);
    },
    onError: (err: Error) => {
      setAddError(err.message);
    },
  });

  const handleSubmitRepo = (e: FormEvent) => {
    e.preventDefault();
    setAddError(null);
    if (!repoUrl.trim()) {
      setAddError("Enter a public GitHub HTTPS URL, such as https://github.com/pallets/click.");
      return;
    }
    registerMutation.mutate(repoUrl.trim());
  };

  const ollamaStatus = dependenciesHealth?.ollama;
  const qdrantStatus = dependenciesHealth?.qdrant;
  const backendStatus = dependenciesError ? "unavailable" : dependenciesHealth ? "connected" : "checking";
  const modelName =
    (ollamaStatus?.metadata?.configured_model as string | undefined) || "not configured";

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[#F5F5F5] text-[#111111]">
      {/* Brand */}
      <div className="flex items-center justify-between border-b border-[#E5E5E5] px-4 py-4">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-[#111111] text-white">
            <Terminal className="h-5 w-5" />
          </div>
          <div>
            <div className="text-3xl font-extrabold leading-none tracking-tight text-[#111111]">
              RepoMind
            </div>
            <div className="mt-1 text-[11px] font-medium text-[#525252]">
              Code Intelligence
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileNavOpen(false)}
          className="rounded p-1 text-[#525252] hover:bg-[#EAEAEA] hover:text-[#111111] lg:hidden"
          aria-label="Close navigation menu"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Repository Selector */}
      <div className="space-y-2.5 border-b border-[#E5E5E5] p-3.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="sidebar-repo-select"
            className="text-[11px] font-semibold uppercase tracking-wider text-[#525252]"
          >
            Repository
          </label>
          <button
            type="button"
            onClick={() => {
              setAddError(null);
              setAddRepoModalOpen(true);
            }}
            className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium text-[#111111] transition-colors hover:bg-[#EAEAEA]"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Repo
          </button>
        </div>

        <Select
          id="sidebar-repo-select"
          value={selectedRepoId || ""}
          onChange={(e) => setSelectedRepoId(e.target.value || null)}
          className="text-xs"
        >
          {repositories.length === 0 ? (
            <option value="">No repositories added</option>
          ) : (
            repositories.map((r) => (
              <option key={r.id} value={r.id}>
                {r.owner}/{r.name}
              </option>
            ))
          )}
        </Select>

        {selectedRepo && (
          <div className="flex items-center justify-between text-xs">
            <span className="text-[#525252]">Index status</span>
            <Badge tone={statusTone(selectedRepo.status)}>
              {(selectedRepo.status === "cloning" || selectedRepo.status === "indexing") && (
                <Loader2 className="h-3 w-3 animate-spin" />
              )}
              {selectedRepo.status}
            </Badge>
          </div>
        )}
      </div>

      {/* Navigation */}
      <nav aria-label="Main navigation" className="flex-1 space-y-0.5 p-2.5">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            onClick={() => setMobileNavOpen(false)}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-2.5 rounded-md px-3 py-2 text-[13px] font-medium transition-colors",
                isActive
                  ? "bg-white text-[#111111] ring-1 ring-[#E5E5E5]"
                  : "text-[#525252] hover:bg-[#EAEAEA]/70 hover:text-[#111111]"
              )
            }
          >
            <Icon className="h-4 w-4 shrink-0" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      {/* Connection Status Footer */}
      <div className="space-y-2 border-t border-[#E5E5E5] p-3.5 text-xs">
        <div className="text-[10px] font-semibold uppercase tracking-wider text-[#737373]">
          System Status
        </div>
        <div className="space-y-1.5">
          {[
            { label: "FastAPI", status: backendStatus },
            { label: "Qdrant", status: qdrantStatus?.status || (dependenciesError ? "unavailable" : "checking") },
            { label: "Ollama", status: ollamaStatus?.status || (dependenciesError ? "unavailable" : "checking") },
          ].map((item) => {
            const ok = item.status === "connected";
            return (
              <div key={item.label} className="flex items-center justify-between">
                <span className="text-[#525252]">{item.label}</span>
                <span className="inline-flex items-center gap-1.5 font-medium text-[#111111]">
                  <span
                    className={cn(
                      "h-1.5 w-1.5 rounded-full",
                      ok ? "bg-[#111111]" : "border border-[#111111] bg-white"
                    )}
                  />
                  {ok ? "Ready" : item.status}
                </span>
              </div>
            );
          })}
        </div>
        <div className="truncate pt-1 font-mono text-[11px] text-[#737373]" title={modelName}>
          {modelName}
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen flex-col bg-white text-[#111111] lg:flex-row">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-[#111111] focus:px-3 focus:py-2 focus:text-xs focus:text-white"
      >
        Skip to main content
      </a>

      {/* Mobile Top Bar */}
      <header className="flex items-center justify-between border-b border-[#E5E5E5] bg-[#F5F5F5] px-4 py-3 lg:hidden">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setMobileNavOpen(true)}
            className="rounded-md border border-[#E5E5E5] bg-white p-1.5 text-[#111111] hover:bg-[#F5F5F5]"
            aria-label="Open navigation menu"
          >
            <Menu className="h-4 w-4" />
          </button>
          <span className="text-xl font-extrabold tracking-tight text-[#111111]">RepoMind</span>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => {
            setAddError(null);
            setAddRepoModalOpen(true);
          }}
        >
          <Plus className="h-3.5 w-3.5" />
          Add Repo
        </Button>
      </header>

      {/* Mobile Drawer */}
      {mobileNavOpen && (
        <div
          className="fixed inset-0 z-40 flex bg-black/30 lg:hidden"
          onClick={(e) => {
            if (e.target === e.currentTarget) setMobileNavOpen(false);
          }}
        >
          <aside className="h-full w-64 border-r border-[#E5E5E5] bg-[#F5F5F5]">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Desktop Compact Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-[#E5E5E5] bg-[#F5F5F5] lg:block">
        <div className="sticky top-0 h-screen overflow-y-auto">{sidebarContent}</div>
      </aside>

      {/* Main Content */}
      <main id="main-content" className="min-w-0 flex-1 bg-white">
        <div className="mx-auto max-w-6xl px-4 py-6 sm:px-8 sm:py-8">{children}</div>
      </main>

      {/* Add Repository Modal */}
      <Modal
        open={addRepoModalOpen}
        onClose={() => setAddRepoModalOpen(false)}
        title="Add Public GitHub Repository"
        subtitle="Enter a public https://github.com/<owner>/<repo> URL to index Python source files."
      >
        <form onSubmit={handleSubmitRepo} className="space-y-4">
          {addError && (
            <Alert tone="danger" title="Could not add repository">
              {addError}
            </Alert>
          )}
          <div className="space-y-1.5">
            <label htmlFor="repo-url-input" className="text-xs font-medium text-[#111111]">
              GitHub Repository URL
            </label>
            <Input
              id="repo-url-input"
              placeholder="https://github.com/pallets/click"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              autoFocus
            />
            <p className="text-[11px] text-[#525252]">
              Try a beginner-friendly Python repo like{" "}
              <button
                type="button"
                onClick={() => setRepoUrl("https://github.com/pallets/click")}
                className="font-mono underline hover:text-[#111111]"
              >
                https://github.com/pallets/click
              </button>{" "}
              or{" "}
              <button
                type="button"
                onClick={() => setRepoUrl("https://github.com/psf/requests")}
                className="font-mono underline hover:text-[#111111]"
              >
                https://github.com/psf/requests
              </button>
              .
            </p>
          </div>

          <label className="flex cursor-pointer items-center gap-2 text-xs text-[#111111]">
            <input
              type="checkbox"
              checked={autoIndex}
              onChange={(e) => setAutoIndex(e.target.checked)}
              className="h-4 w-4 rounded border-[#D4D4D4] accent-[#111111]"
            />
            Start cloning and indexing immediately
          </label>

          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setAddRepoModalOpen(false)}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={registerMutation.isPending}>
              {registerMutation.isPending ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Adding...
                </>
              ) : (
                <>
                  <Check className="h-3.5 w-3.5" />
                  Add Repository
                </>
              )}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
