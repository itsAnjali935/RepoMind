import { AlertTriangle, CheckCircle2, ShieldAlert } from "lucide-react";
import { Badge } from "@/components/ui/primitives";
import type { EvidenceLabel } from "@/types/api";

export function EvidenceBadge({ label }: { label: EvidenceLabel | string | null | undefined }) {
  if (label === "strong_evidence") {
    return (
      <Badge tone="solid">
        <CheckCircle2 className="h-3 w-3" />
        Strong Evidence
      </Badge>
    );
  }
  if (label === "partial_evidence") {
    return (
      <Badge tone="dashed">
        <AlertTriangle className="h-3 w-3" />
        Partial Evidence
      </Badge>
    );
  }
  return (
    <Badge tone="outline">
      <ShieldAlert className="h-3 w-3" />
      Insufficient Evidence
    </Badge>
  );
}
