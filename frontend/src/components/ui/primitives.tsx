import {
  useEffect,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import { cn } from "@/lib/utils";

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("rounded-lg border border-[#E5E5E5] bg-white", className)}
      {...props}
    />
  );
}

export function CardHeader({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "flex items-center justify-between gap-3 border-b border-[#E5E5E5] px-4 py-3",
        className
      )}
      {...props}
    />
  );
}

export function CardContent({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("p-4 sm:p-5", className)} {...props} />;
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "subtle" | "ghost" | "danger";
  size?: "sm" | "md";
}

export function Button({
  variant = "primary",
  size = "md",
  className,
  disabled,
  type = "button",
  ...props
}: ButtonProps) {
  const variants = {
    primary:
      "bg-[#111111] text-white border border-[#111111] hover:bg-[#262626] disabled:bg-[#A3A3A3] disabled:border-[#A3A3A3]",
    secondary:
      "bg-white text-[#111111] border border-[#111111] hover:bg-[#F5F5F5] disabled:text-[#A3A3A3] disabled:border-[#D4D4D4]",
    subtle:
      "bg-[#F5F5F5] text-[#111111] border border-[#E5E5E5] hover:bg-[#EAEAEA] disabled:text-[#A3A3A3]",
    ghost:
      "bg-transparent text-[#525252] border border-transparent hover:bg-[#F5F5F5] hover:text-[#111111] disabled:text-[#A3A3A3]",
    danger:
      "bg-white text-[#111111] border border-[#D4D4D4] hover:border-[#111111] hover:bg-[#F5F5F5] disabled:text-[#A3A3A3]",
  };
  const sizes = {
    sm: "h-8 px-3 text-xs",
    md: "h-9 px-4 text-sm",
  };

  return (
    <button
      type={type}
      disabled={disabled}
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-md font-medium transition-colors disabled:cursor-not-allowed",
        variants[variant],
        sizes[size],
        className
      )}
      {...props}
    />
  );
}

export type BadgeTone = "solid" | "outline" | "muted" | "dashed";

interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
}

export function Badge({ tone = "muted", className, ...props }: BadgeProps) {
  const tones: Record<BadgeTone, string> = {
    solid: "bg-[#111111] text-white border-[#111111]",
    outline: "bg-white text-[#111111] border-[#111111]",
    muted: "bg-[#F5F5F5] text-[#525252] border-[#E5E5E5]",
    dashed: "bg-[#F5F5F5] text-[#111111] border-dashed border-[#A3A3A3]",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-medium leading-4",
        tones[tone],
        className
      )}
      {...props}
    />
  );
}

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "w-full rounded-md border border-[#E5E5E5] bg-white px-3 py-2 text-sm text-[#111111] placeholder:text-[#737373] transition-colors focus:border-[#111111] focus:outline-none disabled:bg-[#F5F5F5] disabled:text-[#737373]",
        className
      )}
      {...props}
    />
  );
}

export function Select({ className, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "w-full rounded-md border border-[#E5E5E5] bg-white px-2.5 py-2 text-sm text-[#111111] transition-colors focus:border-[#111111] focus:outline-none disabled:bg-[#F5F5F5] disabled:text-[#737373]",
        className
      )}
      {...props}
    />
  );
}

export function Textarea({ className, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      className={cn(
        "w-full rounded-md border border-[#E5E5E5] bg-white px-3 py-2 text-sm text-[#111111] placeholder:text-[#737373] transition-colors focus:border-[#111111] focus:outline-none disabled:bg-[#F5F5F5] disabled:text-[#737373]",
        className
      )}
      {...props}
    />
  );
}

export function Alert({
  tone = "info",
  title,
  children,
  className,
}: {
  tone?: "info" | "warning" | "danger" | "success";
  title?: string;
  children: ReactNode;
  className?: string;
}) {
  const Icon =
    tone === "success" ? CheckCircle2 : tone === "info" ? Info : AlertCircle;
  const borderClass =
    tone === "danger" || tone === "warning"
      ? "border-[#D4D4D4] border-l-2 border-l-[#111111] bg-[#F5F5F5]"
      : "border-[#E5E5E5] bg-[#F5F5F5]";

  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={cn("flex items-start gap-2.5 rounded-md border px-3.5 py-3 text-sm text-[#111111]", borderClass, className)}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0 text-[#111111]" />
      <div className="min-w-0 flex-1">
        {title && <div className="text-xs font-semibold text-[#111111]">{title}</div>}
        <div className="text-xs leading-relaxed text-[#525252]">{children}</div>
      </div>
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <Card>
      <CardContent className="flex flex-col items-center justify-center py-14 text-center">
        <div className="flex h-10 w-10 items-center justify-center rounded-md border border-[#E5E5E5] bg-[#F5F5F5] text-[#111111]">
          {icon}
        </div>
        <h2 className="mt-3.5 text-sm font-semibold text-[#111111]">{title}</h2>
        <p className="mt-1 max-w-md text-xs leading-relaxed text-[#525252]">{description}</p>
        {action && <div className="mt-4">{action}</div>}
      </CardContent>
    </Card>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded bg-[#F5F5F5]", className)} />;
}

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  children,
  wide = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div
        className={cn(
          "flex max-h-[90vh] w-full flex-col overflow-hidden rounded-lg border border-[#E5E5E5] bg-white",
          wide ? "max-w-5xl" : "max-w-lg"
        )}
      >
        <div className="flex items-start justify-between border-b border-[#E5E5E5] px-5 py-3.5">
          <div className="min-w-0 pr-4">
            <h3 className="truncate text-sm font-semibold text-[#111111]">{title}</h3>
            {subtitle && <p className="mt-0.5 text-xs text-[#525252]">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-[#525252] transition-colors hover:bg-[#F5F5F5] hover:text-[#111111]"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="overflow-y-auto p-5">{children}</div>
      </div>
    </div>
  );
}
