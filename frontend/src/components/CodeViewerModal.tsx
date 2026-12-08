import Editor from "@monaco-editor/react";
import { useQuery } from "@tanstack/react-query";
import { ExternalLink, FileCode2, Loader2 } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { Alert, Badge, Button, Modal } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { languageToMonaco } from "@/lib/utils";

export interface CodeLocationTarget {
  repositoryId: string;
  filePath: string;
  startLine: number;
  endLine: number;
  claim?: string;
}

export function CodeViewerModal({
  target,
  onClose,
}: {
  target: CodeLocationTarget | null;
  onClose: () => void;
}) {
  const navigate = useNavigate();

  const { data, isLoading, error } = useQuery({
    queryKey: ["file-detail", target?.repositoryId, target?.filePath],
    queryFn: () => api.getFileDetail(target!.repositoryId, target!.filePath),
    enabled: Boolean(target),
  });

  return (
    <Modal
      open={Boolean(target)}
      onClose={onClose}
      wide
      title={target ? `${target.filePath} (lines ${target.startLine}–${target.endLine})` : ""}
      subtitle={target?.claim || "Verified source reference"}
    >
      {isLoading && (
        <div className="flex h-80 items-center justify-center gap-2 text-xs text-[#525252]">
          <Loader2 className="h-4 w-4 animate-spin text-[#111111]" />
          Loading source file...
        </div>
      )}

      {error && (
        <Alert tone="danger" title="Could not load source file">
          {(error as Error).message}
        </Alert>
      )}

      {data && target && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone="solid">
                <FileCode2 className="h-3 w-3" />
                {data.language}
              </Badge>
              <Badge tone="muted">{data.line_count} lines</Badge>
              <Badge tone="muted">commit {data.commit_sha.slice(0, 7)}</Badge>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                onClose();
                navigate(
                  `/explorer?file=${encodeURIComponent(target.filePath)}&line=${target.startLine}`
                );
              }}
            >
              <ExternalLink className="h-3.5 w-3.5" />
              Open in Explorer
            </Button>
          </div>

          <div className="overflow-hidden rounded-md border border-[#E5E5E5] bg-white">
            <Editor
              height="440px"
              theme="vs"
              language={languageToMonaco(data.language)}
              value={data.content}
              options={{
                readOnly: true,
                minimap: { enabled: false },
                scrollBeyondLastLine: false,
                fontSize: 13,
                lineNumbers: "on",
                renderLineHighlight: "all",
              }}
              onMount={(editor, monaco) => {
                editor.revealLineInCenter(target.startLine);
                editor.setSelection(
                  new monaco.Selection(target.startLine, 1, target.endLine, 1)
                );
              }}
            />
          </div>
        </div>
      )}
    </Modal>
  );
}
