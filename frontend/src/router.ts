// Hash routes (#/runs/abc), so the static host needs no rewrite rules.
import { useEffect, useState } from "react";

export type Route =
  | { page: "runs" }
  | { page: "run"; runId: string }
  | { page: "case"; runId: string; caseKey: string }
  | { page: "datasets" }
  | { page: "version"; versionId: string }
  | { page: "not-found"; path: string };

export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#/, "") || "/";
  const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
  if (parts.length === 0 || (parts.length === 1 && parts[0] === "runs")) return { page: "runs" };
  if (parts[0] === "runs" && parts.length === 2) return { page: "run", runId: parts[1] };
  if (parts[0] === "runs" && parts.length === 4 && parts[2] === "cases")
    return { page: "case", runId: parts[1], caseKey: parts[3] };
  if (parts.length === 1 && parts[0] === "datasets") return { page: "datasets" };
  if (parts[0] === "versions" && parts.length === 2) return { page: "version", versionId: parts[1] };
  return { page: "not-found", path };
}

export const href = {
  runs: () => "#/runs",
  run: (runId: string) => `#/runs/${encodeURIComponent(runId)}`,
  case: (runId: string, caseKey: string) =>
    `#/runs/${encodeURIComponent(runId)}/cases/${encodeURIComponent(caseKey)}`,
  datasets: () => "#/datasets",
  version: (versionId: string) => `#/versions/${encodeURIComponent(versionId)}`,
};

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
