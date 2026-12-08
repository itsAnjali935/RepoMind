import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { DependenciesHealthResponse, Repository } from "@/types/api";

interface RepoContextValue {
  repositories: Repository[];
  selectedRepo: Repository | null;
  selectedRepoId: string | null;
  setSelectedRepoId: (id: string | null) => void;
  isLoadingRepos: boolean;
  reposError: Error | null;
  dependenciesHealth: DependenciesHealthResponse | undefined;
  dependenciesError: Error | null;
  refreshRepositories: () => Promise<void>;
  openAddRepoModal: () => void;
  addRepoModalOpen: boolean;
  setAddRepoModalOpen: (open: boolean) => void;
}

const RepoContext = createContext<RepoContextValue | null>(null);
const STORAGE_KEY = "repomind.selected_repo_id";

export function RepoProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [selectedRepoId, setSelectedRepoIdState] = useState<string | null>(() =>
    localStorage.getItem(STORAGE_KEY)
  );
  const [addRepoModalOpen, setAddRepoModalOpen] = useState(false);

  const {
    data: repositories = [],
    isLoading: isLoadingRepos,
    error: reposError,
  } = useQuery({
    queryKey: ["repositories"],
    queryFn: api.listRepositories,
    refetchInterval: (query) => {
      const list = query.state.data as Repository[] | undefined;
      const activeIndexing = list?.some((r) => r.status === "cloning" || r.status === "indexing");
      return activeIndexing ? 2500 : 15000;
    },
  });

  const { data: dependenciesHealth, error: dependenciesError } = useQuery({
    queryKey: ["health-dependencies"],
    queryFn: api.getDependenciesHealth,
    refetchInterval: 20000,
    retry: false,
  });

  useEffect(() => {
    if (repositories.length === 0) {
      return;
    }
    const exists = repositories.some((r) => r.id === selectedRepoId);
    if (!exists) {
      const firstId = repositories[0].id;
      setSelectedRepoIdState(firstId);
      localStorage.setItem(STORAGE_KEY, firstId);
    }
  }, [repositories, selectedRepoId]);

  const setSelectedRepoId = (id: string | null) => {
    setSelectedRepoIdState(id);
    if (id) {
      localStorage.setItem(STORAGE_KEY, id);
    } else {
      localStorage.removeItem(STORAGE_KEY);
    }
  };

  const selectedRepo = useMemo(
    () => repositories.find((r) => r.id === selectedRepoId) ?? null,
    [repositories, selectedRepoId]
  );

  const refreshRepositories = async () => {
    await queryClient.invalidateQueries({ queryKey: ["repositories"] });
  };

  return (
    <RepoContext.Provider
      value={{
        repositories,
        selectedRepo,
        selectedRepoId,
        setSelectedRepoId,
        isLoadingRepos,
        reposError: (reposError as Error) ?? null,
        dependenciesHealth,
        dependenciesError: (dependenciesError as Error) ?? null,
        refreshRepositories,
        openAddRepoModal: () => setAddRepoModalOpen(true),
        addRepoModalOpen,
        setAddRepoModalOpen,
      }}
    >
      {children}
    </RepoContext.Provider>
  );
}

export function useRepoContext() {
  const ctx = useContext(RepoContext);
  if (!ctx) {
    throw new Error("useRepoContext must be used inside RepoProvider");
  }
  return ctx;
}
