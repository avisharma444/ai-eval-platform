// A fake evaluation API for tests: routes "METHOD /path" to a JSON reply and records
// every request, so tests can assert on what the dashboard sent.
import { vi } from "vitest";

export interface Recorded {
  method: string;
  path: string;
  body: unknown;
  headers: Record<string, string>;
}

type Reply = unknown | { status: number; body: unknown } | ((req: Recorded) => unknown);

export const BASE = "http://api.test";

export function fakeApi(routes: Record<string, Reply>) {
  const requests: Recorded[] = [];
  const fetchMock = vi.fn(async (url: string, init: RequestInit = {}) => {
    const u = new URL(url);
    const method = (init.method ?? "GET").toUpperCase();
    const req: Recorded = {
      method,
      path: u.pathname + u.search,
      body: init.body ? JSON.parse(init.body as string) : undefined,
      headers: (init.headers ?? {}) as Record<string, string>,
    };
    requests.push(req);
    const key = `${method} ${u.pathname}${u.search}`;
    let reply: Reply | undefined = routes[key] ?? routes[`${method} ${u.pathname}`];
    if (reply === undefined) return new Response(JSON.stringify({ detail: `no route ${key}` }), { status: 404 });
    if (typeof reply === "function") reply = (reply as (r: Recorded) => unknown)(req);
    if (reply && typeof reply === "object" && "status" in reply && "body" in reply) {
      const r = reply as { status: number; body: unknown };
      return new Response(JSON.stringify(r.body), { status: r.status });
    }
    return new Response(JSON.stringify(reply), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { requests, fetchMock };
}
