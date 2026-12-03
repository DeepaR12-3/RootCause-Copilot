import { AlertOctagon, AlertTriangle, CheckCircle2, CircleDashed, Info, Loader2, XCircle } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";

export function Card({ title, action, children, className = "" }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`min-w-0 rounded-lg border border-line bg-surface ${className}`}>
      {(title || action) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
          <h2 className="text-sm font-semibold">{title}</h2>
          {action}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold">{title}</h1>
        {subtitle && <p className="mt-0.5 text-ink2">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function StatTile({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="rounded-lg border border-line bg-surface p-4">
      <div className="text-xs text-ink2">{label}</div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {hint && <div className="mt-1 text-xs text-muted">{hint}</div>}
    </div>
  );
}

type Tone = "good" | "warning" | "serious" | "critical" | "neutral";

const TONE_DOT: Record<Tone, string> = {
  good: "text-good",
  warning: "text-warning",
  serious: "text-serious",
  critical: "text-critical",
  neutral: "text-muted",
};

const TONE_ICON: Record<Tone, typeof Info> = {
  good: CheckCircle2,
  warning: AlertTriangle,
  serious: AlertTriangle,
  critical: AlertOctagon,
  neutral: CircleDashed,
};

/** A status never relies on colour alone: it always has an icon and a word. */
export function Status({ tone, label }: { tone: Tone; label: string }) {
  const Icon = TONE_ICON[tone];
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-line bg-raised px-2 py-0.5 text-xs font-medium text-ink">
      <Icon size={13} className={TONE_DOT[tone]} aria-hidden />
      {label}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: string }) {
  const tone: Tone = severity === "critical" ? "critical" : severity === "warning" ? "warning" : "neutral";
  return <Status tone={tone} label={severity} />;
}

export function PodStatus({ status, ready }: { status: string; ready: boolean }) {
  if (status === "Running" && ready) return <Status tone="good" label="Healthy" />;
  if (status === "Running") return <Status tone="warning" label="Not ready" />;
  if (status === "Pending" || status === "Restarting") return <Status tone="serious" label={status} />;
  return <Status tone="critical" label={status} />;
}

export function SupportBadge({ level }: { level: string }) {
  const tone: Tone = level === "strong" ? "good" : level === "moderate" ? "warning" : "neutral";
  return <Status tone={tone} label={`${level} evidence`} />;
}

export function Button({ variant = "secondary", busy, children, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger"; busy?: boolean }) {
  const styles = {
    primary: "bg-accent text-accent-ink border-accent hover:opacity-90",
    secondary: "bg-surface text-ink border-line hover:bg-raised",
    danger: "bg-critical text-white border-critical hover:opacity-90",
  }[variant];
  return (
    <button {...props} disabled={props.disabled || busy} className={`inline-flex items-center justify-center gap-1.5 rounded-md border px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${styles} ${props.className ?? ""}`}>
      {busy && <Loader2 size={14} className="animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function ErrorBanner({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div role="alert" className="mb-4 flex items-start gap-2 rounded-md border border-critical/40 bg-critical/10 px-3 py-2 text-sm">
      <XCircle size={16} className="mt-0.5 shrink-0 text-critical" aria-hidden />
      <span>{message}</span>
    </div>
  );
}

export function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="mb-4 flex items-start gap-2 rounded-md border border-line bg-raised px-3 py-2 text-sm text-ink2">
      <Info size={16} className="mt-0.5 shrink-0" aria-hidden />
      <div>{children}</div>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="py-8 text-center text-ink2">{children}</div>;
}

/** Shown instead of an empty message when a request failed: "no incidents" and "couldn't check" are different claims. */
export function Unavailable({ message }: { message?: string | null }) {
  return <div className="py-8 text-center text-ink2">Could not load this{message ? `: ${message}` : "."}</div>;
}

export function Loading() {
  return (
    <div className="flex items-center justify-center gap-2 py-8 text-ink2">
      <Loader2 size={16} className="animate-spin" aria-hidden /> Loading…
    </div>
  );
}

export function Table({ headers, children }: { headers: ReactNode[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-line text-xs text-ink2">
            {headers.map((header, index) => (
              <th key={index} scope="col" className="whitespace-nowrap px-3 py-2 font-medium">
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="[&>tr]:border-b [&>tr]:border-line [&>tr:last-child]:border-0 [&_td]:px-3 [&_td]:py-2 [&_td]:align-top">{children}</tbody>
      </table>
    </div>
  );
}

export function formatTime(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const date = typeof value === "number" ? new Date(value * 1000) : new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)} s`;
  const minutes = Math.floor(seconds / 60);
  return minutes < 60 ? `${minutes} min ${Math.round(seconds % 60)} s` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

export function formatPercent(value: number | null | undefined, digits = 0): string {
  return value === null || value === undefined ? "—" : `${(value * 100).toFixed(digits)}%`;
}

const ACRONYMS = /\b(llm|cpu|http|db|oom|dns|api)\b/gi;

export function humanise(value: string): string {
  const text = value.replace(/_/g, " ");
  return (text.charAt(0).toUpperCase() + text.slice(1)).replace(ACRONYMS, (word) => word.toUpperCase());
}
