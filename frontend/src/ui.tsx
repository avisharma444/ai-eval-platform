// Small shared pieces: links, data loading, badges, number formatting.
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { ApiError } from "./api";
import type { CheckResult, Decision, Interval, Json, RunStatus, Verdict } from "./types";

export function Link({ to, children, className }: { to: string; children: ReactNode; className?: string }) {
  return (
    <a
      href={to}
      className={className}
      onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey) return; // let new tabs open
        event.preventDefault();
        window.location.hash = to.replace(/^#/, "");
      }}
    >
      {children}
    </a>
  );
}

export interface Loaded<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

export function useLoad<T>(load: () => Promise<T>, deps: unknown[]): Loaded<T> {
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(load, deps);
  const [state, setState] = useState<{
    source: typeof run; data: T | null; error: string | null; loading: boolean;
  }>({ source: run, data: null, error: null, loading: true });
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  useEffect(() => {
    let alive = true;
    setState((s) => ({ source: run, data: s.source === run ? s.data : null, error: null, loading: true }));
    run().then(
      (data) => alive && setState({ source: run, data, error: null, loading: false }),
      (err: unknown) => alive && setState((s) => ({ ...s, error: message(err), loading: false })),
    );
    return () => {
      alive = false;
    };
  }, [run, tick]);
  return state.source === run
    ? { data: state.data, error: state.error, loading: state.loading, reload }
    : { data: null, error: null, loading: true, reload };
}

export function message(err: unknown): string {
  if (err instanceof ApiError) return err.detail;
  if (err instanceof TypeError) return "could not reach the evaluation API (it may be waking up: try again in a minute)";
  if (err instanceof SyntaxError) return "the evaluation API returned an unreadable response";
  return err instanceof Error ? err.message : String(err);
}

export function Problem({ text, retry }: { text: string | null; retry?: () => void }) {
  if (!text) return null;
  return (
    <div className="problem">
      <span role="alert">{text}</span>
      {retry && <> <button type="button" className="link-button" onClick={retry}>Retry</button></>}
    </div>
  );
}

export function Loading({ what }: { what: string }) {
  return <p className="muted" role="status">Loading {what}…</p>;
}

export function DataTable({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="scroll-table" role="region" aria-label={`${label} table`} tabIndex={0}>
      <table className="grid" aria-label={label}>{children}</table>
    </div>
  );
}

export function StatusBadge({ status }: { status: RunStatus }) {
  return <span className={`badge status-${status.toLowerCase()}`}>{status}</span>;
}

export function DecisionBadge({ decision }: { decision: Decision | null }) {
  if (!decision) return <span className="badge muted-badge">—</span>;
  const certified = decision.status === "CERTIFIED";
  return <span className={`badge ${certified ? "good" : "bad"}`}>{certified ? "CERTIFIED" : "NOT CERTIFIED"}</span>;
}

export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  const cls = { PASS: "good", FAIL: "bad", ERROR: "bad", NOT_APPLICABLE: "muted-badge" }[verdict];
  return <span className={`badge ${cls}`}>{verdict === "NOT_APPLICABLE" ? "N/A" : verdict}</span>;
}

export function fmt(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return Math.abs(value) >= 100 ? value.toFixed(0) : value.toFixed(3);
}

export function fmtInterval(interval: Interval | null | undefined): string {
  return interval ? `[${fmt(interval.low)}, ${fmt(interval.high)}]` : "—";
}

export function IntervalValue({ interval }: { interval: Interval | null }) {
  if (!interval) return <span aria-label="No interval">—</span>;
  const method = interval.method?.toLowerCase() === "wilson" ? "Wilson" : interval.method;
  return (
    <>
      {fmtInterval(interval)}
      <span className="muted small block">
        {interval.confidence === undefined ? "95%" : `${Number((100 * interval.confidence).toFixed(2))}%`}
        {method ? ` · ${method}` : ""}
      </span>
    </>
  );
}

export function isJsonObject(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function CheckEvidence({ result }: { result: CheckResult }) {
  const hasDetails = Object.keys(result.evidence ?? {}).length > 0;
  return (
    <>
      {result.observation_ref && <p className="small evidence-ref">Observation reference <code>{result.observation_ref}</code></p>}
      {hasDetails ? <JsonBlock value={result.evidence} /> : <p className="muted small">No structured evidence was recorded.</p>}
    </>
  );
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}

export function when(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function JsonBlock({ value }: { value: unknown }) {
  return <pre className="json">{JSON.stringify(value, null, 2)}</pre>;
}
