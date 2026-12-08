import { useEffect, useMemo, useRef, useState } from "react";
import Editor from "@monaco-editor/react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import {
  ChevronDown,
  ChevronRight,
  Code2,
  FileCode2,
  Folder,
  FolderOpen,
  FolderTree,
  GitBranch,
  Search,
} from "lucide-react";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  EmptyState,
  Input,
  Skeleton,
} from "@/components/ui/primitives";
import { useRepoContext } from "@/context/RepoContext";
import { api } from "@/lib/api";
import { languageToMonaco } from "@/lib/utils";
import type { IndexedFileSummary } from "@/types/api";

interface TreeNode {
  name: string;
  path: string;
  isDir: boolean;
  file?: IndexedFileSummary;
  children: TreeNode[];
}

function buildFileTree(files: IndexedFileSummary[]): TreeNode[] {
  const root: TreeNode = { name: "", path: "", isDir: true, children: [] };

  for (const file of files) {
    const parts = file.file_path.split("/");
    let current = root;
    let runningPath = "";

    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      runningPath = runningPath ? `${runningPath}/${part}` : part;
      const isFile = i === parts.length - 1;

      let child = current.children.find((c) => c.name === part && c.isDir === !isFile);
      if (!child) {
        child = {
          name: part,
          path: runningPath,
          isDir: !isFile,
          file: isFile ? file : undefined,
          children: [],
        };
        current.children.push(child);
      }
      current = child;
    }
  }

  const sortTree = (nodes: TreeNode[]) => {
    nodes.sort((a, b) => {
      if (a.isDir !== b.isDir) return a.isDir ? -1 : 1;
      return a.name.localeCompare(b.name);
    });
    for (const node of nodes) {
      if (node.isDir) sortTree(node.children);
    }
  };
  sortTree(root.children);
  return root.children;
}

export function RepositoryExplorerPage() {
  const { selectedRepo, openAddRepoModal } = useRepoContext();
  const [searchParams] = useSearchParams();
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedFilePath, setSelectedFilePath] = useState<string | null>(() =>
    searchParams.get("file")
  );
  const [targetLine, setTargetLine] = useState<number | null>(() => {
    const raw = searchParams.get("line");
    return raw ? Number(raw) : null;
  });
  const [collapsedDirs, setCollapsedDirs] = useState<Record<string, boolean>>({});
  const editorRef = useRef<any>(null);

  const isReady =
    selectedRepo && (selectedRepo.status === "indexed" || selectedRepo.status === "partial");

  const {
    data: files = [],
    isLoading: isLoadingFiles,
    error: filesError,
  } = useQuery({
    queryKey: ["repo-files", selectedRepo?.id],
    queryFn: () => api.listFiles(selectedRepo!.id),
    enabled: Boolean(isReady),
  });

  useEffect(() => {
    if (files.length === 0) return;
    const paramFile = searchParams.get("file");
    if (paramFile && files.some((f) => f.file_path === paramFile)) {
      setSelectedFilePath(paramFile);
      return;
    }
    if (!selectedFilePath || !files.some((f) => f.file_path === selectedFilePath)) {
      setSelectedFilePath(files[0].file_path);
      setTargetLine(null);
    }
  }, [files, selectedFilePath, searchParams]);

  const filteredFiles = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return files;
    return files.filter(
      (f) =>
        f.file_path.toLowerCase().includes(q) ||
        f.symbols.some((s) => s.name.toLowerCase().includes(q))
    );
  }, [files, searchTerm]);

  const fileTree = useMemo(() => buildFileTree(filteredFiles), [filteredFiles]);

  const {
    data: fileDetail,
    isLoading: isLoadingDetail,
    error: detailError,
  } = useQuery({
    queryKey: ["file-detail", selectedRepo?.id, selectedFilePath],
    queryFn: () => api.getFileDetail(selectedRepo!.id, selectedFilePath!),
    enabled: Boolean(isReady && selectedFilePath),
  });

  useEffect(() => {
    if (editorRef.current && targetLine && fileDetail) {
      editorRef.current.revealLineInCenter(targetLine);
      editorRef.current.setPosition({ lineNumber: targetLine, column: 1 });
    }
  }, [targetLine, fileDetail]);

  if (!selectedRepo) {
    return (
      <div className="space-y-6">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#111111]">
            Repository Explorer
          </h1>
          <p className="mt-1 text-sm text-[#525252]">
            Browse indexed files, AST symbols, and static cross-file references.
          </p>
        </div>
        <EmptyState
          icon={<FolderTree className="h-5 w-5" />}
          title="No repository selected"
          description="Add or choose an indexed repository in the sidebar to inspect its source tree."
          action={<Button onClick={openAddRepoModal}>Add Repository</Button>}
        />
      </div>
    );
  }

  if (!isReady) {
    return (
      <div className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight text-[#111111]">Repository Explorer</h1>
        <Alert tone="warning" title="Indexed repository required">
          Repository status is currently <strong>{selectedRepo.status}</strong>. Complete indexing
          on Overview to explore files and symbols.
        </Alert>
      </div>
    );
  }

  const toggleDir = (dirPath: string) => {
    setCollapsedDirs((prev) => ({ ...prev, [dirPath]: !prev[dirPath] }));
  };

  const renderTreeNodes = (nodes: TreeNode[], depth = 0) =>
    nodes.map((node) => {
      if (node.isDir) {
        const isSearching = searchTerm.trim().length > 0;
        const isExpanded = isSearching || !collapsedDirs[node.path];
        return (
          <div key={node.path}>
            <button
              type="button"
              onClick={() => toggleDir(node.path)}
              style={{ paddingLeft: `${depth * 12 + 10}px` }}
              className="flex w-full items-center gap-1.5 py-1.5 pr-3 text-left text-xs font-medium text-[#525252] transition-colors hover:bg-[#F5F5F5] hover:text-[#111111]"
            >
              {isExpanded ? (
                <ChevronDown className="h-3.5 w-3.5 shrink-0" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5 shrink-0" />
              )}
              {isExpanded ? (
                <FolderOpen className="h-3.5 w-3.5 shrink-0 text-[#111111]" />
              ) : (
                <Folder className="h-3.5 w-3.5 shrink-0 text-[#525252]" />
              )}
              <span className="truncate font-mono">{node.name}</span>
            </button>
            {isExpanded && renderTreeNodes(node.children, depth + 1)}
          </div>
        );
      }

      const active = node.path === selectedFilePath;
      return (
        <button
          key={node.path}
          type="button"
          onClick={() => {
            setSelectedFilePath(node.path);
            setTargetLine(null);
          }}
          style={{ paddingLeft: `${depth * 12 + 24}px` }}
          className={`flex w-full items-center justify-between gap-2 py-1.5 pr-3 text-left text-xs transition-colors ${
            active
              ? "bg-[#111111] text-white"
              : "text-[#262626] hover:bg-[#F5F5F5] hover:text-[#111111]"
          }`}
        >
          <span className="flex min-w-0 items-center gap-1.5 font-mono">
            <FileCode2 className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">{node.name}</span>
          </span>
          {node.file && node.file.symbol_count > 0 && (
            <span
              className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] ${
                active ? "bg-white/15 text-white" : "bg-[#F5F5F5] text-[#525252]"
              }`}
            >
              {node.file.symbol_count}
            </span>
          )}
        </button>
      );
    });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-[#111111] sm:text-4xl">
            Repository Explorer
          </h1>
          <p className="mt-1 text-xs text-[#525252]">
            {selectedRepo.owner}/{selectedRepo.name} · {files.length} indexed files
          </p>
        </div>
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[#737373]" />
          <Input
            aria-label="Filter files by filename or symbol"
            className="pl-8"
            placeholder="Search filename or symbol..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />
        </div>
      </div>

      {filesError && (
        <Alert tone="danger" title="Could not load file list">
          {(filesError as Error).message}
        </Alert>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* File Tree */}
        <Card className="lg:col-span-3">
          <CardHeader>
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#525252]">
              File Tree ({filteredFiles.length})
            </span>
          </CardHeader>
          <div className="max-h-[620px] overflow-y-auto py-1">
            {isLoadingFiles ? (
              <div className="space-y-2 p-3">
                <Skeleton className="h-5 w-full" />
                <Skeleton className="h-5 w-4/5" />
                <Skeleton className="h-5 w-full" />
              </div>
            ) : fileTree.length === 0 ? (
              <div className="p-4 text-xs text-[#737373]">No files match "{searchTerm}".</div>
            ) : (
              renderTreeNodes(fileTree)
            )}
          </div>
        </Card>

        {/* Source Viewer */}
        <Card className="overflow-hidden lg:col-span-6">
          <CardHeader>
            <span className="truncate font-mono text-xs font-medium text-[#111111]">
              {selectedFilePath || "Select a file"}
            </span>
            {fileDetail && (
              <div className="flex shrink-0 items-center gap-1.5">
                <Badge tone="solid">{fileDetail.language}</Badge>
                <Badge tone="muted">{fileDetail.line_count} lines</Badge>
              </div>
            )}
          </CardHeader>

          {detailError && (
            <div className="p-4">
              <Alert tone="danger" title="Could not load file">
                {(detailError as Error).message}
              </Alert>
            </div>
          )}

          {fileDetail?.parse_warning && (
            <div className="border-b border-[#E5E5E5] bg-[#F5F5F5] px-4 py-2 text-xs text-[#111111]">
              AST warning: {fileDetail.parse_warning}
            </div>
          )}

          <div className="h-[600px] bg-white">
            {isLoadingDetail ? (
              <div className="flex h-full items-center justify-center text-xs text-[#737373]">
                Loading source code...
              </div>
            ) : fileDetail ? (
              <Editor
                height="600px"
                theme="vs"
                language={languageToMonaco(fileDetail.language)}
                value={fileDetail.content}
                options={{
                  readOnly: true,
                  minimap: { enabled: false },
                  scrollBeyondLastLine: false,
                  fontSize: 13,
                  lineNumbers: "on",
                }}
                onMount={(editor) => {
                  editorRef.current = editor;
                  if (targetLine) {
                    editor.revealLineInCenter(targetLine);
                    editor.setPosition({ lineNumber: targetLine, column: 1 });
                  }
                }}
              />
            ) : null}
          </div>
        </Card>

        {/* Symbols & Related References */}
        <Card className="lg:col-span-3">
          <CardHeader>
            <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#525252]">
              <Code2 className="h-3.5 w-3.5 text-[#111111]" />
              Symbols &amp; References
            </span>
          </CardHeader>
          <CardContent className="max-h-[600px] space-y-5 overflow-y-auto">
            <div className="space-y-2">
              <div className="text-[11px] font-semibold text-[#525252]">
                Functions &amp; Classes ({fileDetail?.symbols.length || 0})
              </div>
              {!fileDetail || fileDetail.symbols.length === 0 ? (
                <p className="text-xs text-[#737373]">No AST symbols extracted for this file.</p>
              ) : (
                <div className="space-y-1.5">
                  {fileDetail.symbols.map((sym, idx) => (
                    <button
                      key={`${sym.name}:${sym.start_line}:${idx}`}
                      type="button"
                      onClick={() => setTargetLine(sym.start_line)}
                      className="flex w-full items-center justify-between gap-2 rounded-md border border-[#E5E5E5] bg-[#FAFAFA] px-2.5 py-1.5 text-left text-xs transition-colors hover:border-[#111111] hover:bg-[#F5F5F5]"
                    >
                      <span className="truncate font-mono text-[#111111]">
                        {sym.parent ? `${sym.parent}.${sym.name}` : sym.name}
                      </span>
                      <span className="shrink-0 font-mono text-[10px] text-[#737373]">
                        {sym.symbol_type} · L{sym.start_line}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="space-y-2">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold text-[#525252]">
                <GitBranch className="h-3 w-3 text-[#111111]" />
                Incoming Static Callers ({fileDetail?.related_references.length || 0})
              </div>
              {!fileDetail || fileDetail.related_references.length === 0 ? (
                <p className="text-xs text-[#737373]">No cross-file callers detected.</p>
              ) : (
                <div className="space-y-1.5">
                  {fileDetail.related_references.map((ref, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => {
                        setSelectedFilePath(ref.source_file);
                        setTargetLine(ref.line);
                      }}
                      className="block w-full rounded-md border border-[#E5E5E5] bg-[#FAFAFA] p-2 text-left text-[11px] transition-colors hover:border-[#111111] hover:bg-[#F5F5F5]"
                    >
                      <div className="truncate font-mono font-medium text-[#111111]">
                        {ref.source_file}:{ref.line}
                      </div>
                      <div className="truncate text-[#525252]">
                        {ref.caller} → <code className="font-mono">{ref.target_symbol}</code>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
