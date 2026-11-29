import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { createApi, storeKey } from "../api";
import { App } from "../App";
import type { CheckResult, Report, Version } from "../types";
import { BASE, fakeApi, type Recorded } from "./fakeApi";
import { CASE_RESULTS, OBSERVATION, PUBLISHED_VERSION, REPORT, RUN, caseRecord } from "./fixtures";

function renderApp(hash = "#/runs") {
  window.location.hash = hash;
  return render(<App api={createApi(BASE)} />);
}

const EVIDENCE_ROUTES = {
  "GET /runs": [RUN],
  "GET /runs/R1/report": REPORT,
  "GET /runs/R1/observations/q23": OBSERVATION,
  "GET /runs/R1/results?case_key=q23": CASE_RESULTS,
  "GET /versions/V1": PUBLISHED_VERSION,
};

describe("R-12: from the report to the failing case and its cause in two clicks", () => {
  it("shows the stored conversation turns and time to first token in case evidence", async () => {
    fakeApi({
      ...EVIDENCE_ROUTES,
      "GET /runs/R1/observations/q23": {
        ...OBSERVATION,
        payload: { turns: [
          { user: "How do I freeze a card?", assistant: "Use the Cards menu.", ttft_ms: 88.4 },
          { user: "Tell me tomorrow's weather.", assistant: "", refusal: "I can only help with banking FAQs.", ttft_ms: 92 },
        ] },
      },
    });
    renderApp("#/runs/R1/cases/q23");

    expect(await screen.findByRole("heading", { name: "Conversation transcript" })).toBeVisible();
    expect(screen.getByText("Use the Cards menu.")).toBeVisible();
    expect(screen.getByText("I can only help with banking FAQs.")).toBeVisible();
    expect(screen.getByText("88 ms to first token")).toBeVisible();
  });

  it("runs list → report (click 1) → the case's evidence (click 2)", async () => {
    fakeApi(EVIDENCE_ROUTES);
    const user = userEvent.setup();
    renderApp("#/runs");

    await user.click(await screen.findByRole("link", { name: /R1/ }));            // click 1
    expect(await screen.findByText("NOT CERTIFIED")).toBeInTheDocument();
    const failure = screen.getByRole("link", { name: /q23/ });
    expect(screen.getByText(/none from 'vacation-and-sick-leave'/)).toBeInTheDocument();

    await user.click(failure);                                                      // click 2
    // the bot's answer, shown as the answer (the raw observation block repeats it by design)
    expect(await screen.findByText(/at least 7 days' notice/, { selector: "blockquote" })).toBeInTheDocument();
    expect(await screen.findByText(/How much notice must I give the team/, { selector: ".question" })).toBeInTheDocument();
    expect(screen.getAllByText("Working Remotely").length).toBeGreaterThan(0);     // what it retrieved
    expect(screen.getByText(/vacation-and-sick-leave, working-remotely/)).toBeInTheDocument(); // what it should have
    expect(screen.getByText("From a labelled document")).toBeInTheDocument();
    expect(screen.getByText("sha256:digest-of-q23")).toBeInTheDocument();
    expect(within(screen.getByRole("row", { name: /context_recall/ })).getByText("observation:q23")).toBeVisible();
    await user.click(screen.getByText("Raw observation (exactly as stored)"));
    expect(screen.getByText(/"case_key": "q23"/)).toBeVisible();
  });
});

describe("run report", () => {
  it("shows the decision, each gate with its reason, and the warm-up", async () => {
    fakeApi(EVIDENCE_ROUTES);
    renderApp("#/runs/R1");

    expect(await screen.findByText("NOT CERTIFIED")).toBeInTheDocument();
    expect(screen.getByText("exit code 1")).toBeInTheDocument();
    expect(screen.getAllByText("latency_p95_ms = 3143 breaks the maximum 2000").length).toBeGreaterThan(0);
    expect(screen.getByText(/rag-illustrative v0/)).toBeInTheDocument();
    expect(screen.getByText(/HTTP 200 after 1 attempt/)).toBeInTheDocument();
    expect(screen.getByText("Not stated (this policy predates scope statements)")).toBeInTheDocument();
    expect(screen.getAllByText("Not recorded")).toHaveLength(2);
    expect(within(screen.getByRole("table", { name: "Release gates" }))
      .getByText("p95 of successful calls, after the warm-up")).toBeInTheDocument();
  });

  it("pairs frozen scope with the actual dataset and shows stored revisions and refusal subgroups", async () => {
    const scope = "Document-label retrieval and pooled refusal on the reference benchmark.";
    const report: Report = {
      ...REPORT,
      run: { ...RUN, dataset: { ...RUN.dataset, name: "reviewer-set", number: 2 },
        policy: { ...RUN.policy, name: "rag-release", version: "2", scope } },
      manifest: { evaluator_revision: "evaluator-abc123", target_revision: null },
      metrics: [
        ...REPORT.metrics,
        ...[
          { id: "refusal_correctness", n: 45, value: 43 / 45, low: 0.852, high: 0.988 },
          { id: "refusal_on_answerable", n: 34, value: 1, low: 0.898, high: 1 },
          { id: "refusal_on_unanswerable", n: 11, value: 9 / 11, low: 0.523, high: 0.949 },
        ].map(({ id, n, value, low, high }) => ({
          ...REPORT.metrics[0], metric_id: id, n, value,
          interval: { low, high, method: "wilson", confidence: 0.95 },
          counts: { PASS: Math.round(n * value), FAIL: n - Math.round(n * value), NOT_APPLICABLE: 45 - n, ERROR: 0 },
        })),
      ],
    };
    fakeApi({ "GET /runs/R1/report": report });
    renderApp("#/runs/R1");

    const coverage = await screen.findByRole("region", { name: "What this certification covers" });
    expect(within(coverage).getByText(scope)).toBeVisible();
    expect(within(coverage).getByText("rag-release v2")).toBeVisible();
    expect(within(coverage).getByRole("link", { name: "reviewer-set v2" })).toBeVisible();
    expect(screen.getByText("evaluator-abc123")).toBeVisible();
    expect(screen.getByText("Not reported")).toBeVisible();
    expect(screen.getByText("Pooled refusal correctness (answerable + unanswerable)")).toBeVisible();
    const row = screen.getByRole("row", { name: /refusal_on_unanswerable/ });
    expect(within(row).getByText("11")).toBeVisible();
    expect(within(row).getByText("[0.523, 0.949]")).toBeVisible();
    expect(within(row).getByText(/Wilson/)).toBeVisible();
    expect(within(row).getByText("Ungated")).toBeVisible();
    expect(screen.getByText("Non-refusal rate on answerable questions")).toBeVisible();
  });

  it("opens generic run-level evidence from the failure and lists all run checks on demand", async () => {
    const failure: CheckResult = { check_id: "custom.check", case_key: null, verdict: "FAIL",
      score: 0.4, interval: null, reason: "One cohort fell below the threshold.",
      evidence: { cohorts: [{ label: "A", count: 3 }] }, observation_ref: "observations:*", observation_url: null };
    const success = { ...failure, check_id: "custom.other", verdict: "PASS", reason: "Other cohort passed." };
    const { requests } = fakeApi({
      "GET /runs/R1/report": { ...REPORT, failures: [failure] },
      "GET /runs/R1/results": [failure, success, CASE_RESULTS[0]],
    });
    const user = userEvent.setup();
    renderApp("#/runs/R1");

    await user.click(await screen.findByText("Run evidence for custom.check"));
    expect(screen.getByText("observations:*")).toBeVisible();
    expect(screen.getByText(/"cohorts":/)).toBeVisible();
    expect(requests.some((r) => r.path === "/runs/R1/results")).toBe(false);
    await user.click(screen.getByText("Run-level checks"));
    expect(await screen.findByText("Other cohort passed.")).toBeVisible();
    expect(screen.queryByText(/none from 'vacation-and-sick-leave'/)).toBeNull();
  });

  it("a run without a decision says so and why, and exits 1", async () => {
    const failed = { ...RUN, status: "INTERRUPTED" as const, decision: null, exit_code: 1,
      failure_reason: "interrupted: the service stopped before this run finished" };
    fakeApi({ "GET /runs/R1/report": { ...REPORT, run: failed, decision: null, complete: false,
      metrics: [], failures: [], verdict_counts: { PASS: 0, FAIL: 0, NOT_APPLICABLE: 0, ERROR: 0 } } });
    renderApp("#/runs/R1");

    expect(await screen.findByText("NO DECISION")).toBeInTheDocument();
    expect(screen.getByText(/the service stopped before this run finished/)).toBeInTheDocument();
    expect(screen.getByText("exit code 1")).toBeInTheDocument();
  });

  it("offers a retry when the report is temporarily unavailable", async () => {
    let attempts = 0;
    fakeApi({
      "GET /runs/R1/report": () => ++attempts === 1
        ? { status: 503, body: { detail: "Service unavailable" } }
        : REPORT,
    });
    const user = userEvent.setup();
    renderApp("#/runs/R1");
    expect(await screen.findByRole("alert")).toHaveTextContent("Service unavailable");
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("NOT CERTIFIED")).toBeVisible();
  });

  it("shows observations and check evidence when the dataset version cannot load", async () => {
    fakeApi({ ...EVIDENCE_ROUTES, "GET /versions/V1": { status: 404, body: { detail: "Unknown version" } } });
    renderApp("#/runs/R1/cases/q23");
    expect(await screen.findByText(/Unknown version/)).toBeVisible();
    expect(screen.getByRole("heading", { name: "What the application returned" })).toBeVisible();
    expect(screen.getByText("Evidence for context_recall")).toBeVisible();
  });

  it("flags borderline gates and low-confidence metrics instead of hiding them", async () => {
    const gate = { ...REPORT.decision!.gates[0], borderline: true, low_confidence: true };
    fakeApi({ "GET /runs/R1/report": { ...REPORT, decision: { ...REPORT.decision!, gates: [gate] } } });
    renderApp("#/runs/R1");

    expect(await screen.findByText("borderline")).toBeInTheDocument();
    expect(screen.getByText("low confidence")).toBeInTheDocument();
  });
});

describe("runs list and starting a run", () => {
  it("lists runs with their status, decision and exit code", async () => {
    fakeApi({ "GET /runs": [RUN] });
    renderApp("#/runs");

    const row = (await screen.findByRole("link", { name: /R1/ })).closest("tr")!;
    expect(within(row).getByText("COMPLETED")).toBeInTheDocument();
    expect(within(row).getByText("NOT CERTIFIED")).toBeInTheDocument();
    expect(within(row).getByText("1")).toBeInTheDocument();
  });

  it("starts a run on a published version and opens its report", async () => {
    storeKey("operator-key-0000");
    const { requests } = fakeApi({
      "GET /runs": [],
      "GET /applications": [{ id: "A1", name: "clef-rag-bot", plugin_id: "rag", connector_id: "http",
        connector_config: {}, warmup_url: null, description: "" }],
      "GET /datasets": [{ id: "D1", name: "rag-policy-v1", plugin_id: "rag", description: "",
        versions: [{ ...PUBLISHED_VERSION, cases: undefined }] }],
      "GET /plugins": [{ id: "rag", checks: [{ id: "context_recall" }] }],
      "GET /policies": [{ name: "rag-illustrative", version: "0", checksum: "sha256:770e", gates: [] }],
      "POST /runs": { ...RUN, id: "R9", status: "QUEUED", decision: null, exit_code: null },
      "GET /runs/R9/report": { ...REPORT, run: { ...RUN, id: "R9" } },
    });
    const user = userEvent.setup();
    renderApp("#/runs");

    await user.click(await screen.findByRole("button", { name: "Start run" }));
    await waitFor(() => expect(window.location.hash).toBe("#/runs/R9"));
    const post = requests.find((r) => r.method === "POST")!;
    expect(post.body).toEqual({ application_id: "A1", dataset_version_id: "V1", policy: "rag-illustrative", seed: 7 });
    expect(post.headers["Authorization"]).toBe("Bearer operator-key-0000");
  });

  it("selects a policy whose checks are available for the chosen application", async () => {
    storeKey("operator-key-0000");
    fakeApi({
      "GET /runs": [],
      "GET /applications": [
        { id: "A1", name: "RAG", plugin_id: "rag", check_ids: null, warmup_url: null },
        { id: "A2", name: "FAQ chat", plugin_id: "conversation", check_ids: ["goal_completion"], warmup_url: null },
      ],
      "GET /datasets": [],
      "GET /plugins": [
        { id: "rag", checks: [{ id: "context_recall" }] },
        { id: "conversation", checks: [{ id: "goal_completion" }, { id: "under_refusal" }] },
      ],
      "GET /policies": [
        { name: "chat-with-refusal", version: "1", gates: [{ metric: "under_refusal" }] },
        { name: "chat-release", version: "1", gates: [{ metric: "goal_completion" }] },
        { name: "rag-release", version: "2", gates: [{ metric: "context_recall" }, { metric: "latency_p95_ms" }] },
      ],
    });
    const user = userEvent.setup();
    renderApp("#/runs");

    const application = await screen.findByLabelText("Application");
    const policy = screen.getByLabelText("Policy");
    expect(policy).toHaveValue("rag-release");
    expect(within(policy).getAllByRole("option")).toHaveLength(1);
    await user.selectOptions(application, "A2");
    expect(policy).toHaveValue("chat-release");
    expect(within(policy).getAllByRole("option")).toHaveLength(1);
  });

  it("keeps application selection usable without a matching version and creates a reviewable test set", async () => {
    storeKey("operator-key-0000");
    const draft = { ...PUBLISHED_VERSION, id: "V2", status: "DRAFT", checksum: null,
      case_count: 1, unreviewed: 1, cases: [caseRecord("custom")] };
    const dataset = { id: "D2", name: "Reviewer set", plugin_id: "rag", description: "", versions: [draft] };
    const { requests } = fakeApi({
      "GET /runs": [],
      "GET /applications": [
        { id: "A0", name: "Classifier", plugin_id: "classifier", warmup_url: null },
        { id: "A1", name: "RAG", plugin_id: "rag", warmup_url: null },
      ],
      "GET /datasets": [],
      "GET /plugins": [{ id: "classifier", checks: [] }, { id: "rag", checks: [] }],
      "GET /policies": [{ name: "rag-release", version: "2", scope: "Scope text", gates: [] }],
      "POST /datasets": dataset,
      "POST /versions/V2/cases": (req: Recorded) =>
        requests.filter((previous) => previous.path === req.path).length === 1
          ? { status: 503, body: { detail: "Could not save cases" } }
          : [draft.cases[0]],
      "GET /versions/V2": draft,
    });
    const user = userEvent.setup();
    renderApp("#/runs");

    const application = await screen.findByLabelText("Application");
    expect(screen.getByRole("button", { name: "Start run" })).toBeDisabled();
    await user.selectOptions(application, "A1");
    await user.click(screen.getByText("Create test set"));
    await user.type(screen.getByLabelText("Test-set name"), "Reviewer set");
    const cases = screen.getByLabelText("Cases (JSON)");
    await user.click(cases);
    await user.paste('[{"case_key":"-custom","input":{}}]');
    await user.click(screen.getByRole("button", { name: "Create draft for review" }));
    expect(requests.some((request) => request.method === "POST")).toBe(false);
    await user.clear(cases);
    await user.click(cases);
    await user.paste('[{"case_key":"custom","input":{}}]');
    await user.click(screen.getByRole("button", { name: "Create draft for review" }));
    expect(await screen.findByText("Could not save cases")).toBeVisible();
    expect(screen.getByRole("link", { name: "Open the saved draft" })).toHaveAttribute("href", "#/versions/V2");
    await user.click(screen.getByRole("button", { name: "Retry adding cases" }));

    expect(await screen.findByRole("heading", { name: "Version 1 DRAFT" })).toBeVisible();
    expect(screen.getByText("sha256:digest-of-custom")).toBeInTheDocument();
    expect(requests.filter((r) => r.method === "POST").map(({ path, body }) => ({ path, body }))).toEqual([
      { path: "/datasets", body: { name: "Reviewer set", plugin_id: "rag" } },
      { path: "/versions/V2/cases", body: { cases: [{ case_key: "custom", input: {} }] } },
      { path: "/versions/V2/cases", body: { cases: [{ case_key: "custom", input: {} }] } },
    ]);
  });
});

describe("waking a sleeping application", () => {
  it("requests the application's warm-up URL from the browser before starting the run", async () => {
    storeKey("operator-key-0000");
    const { requests } = fakeApi({
      "GET /runs": [],
      "GET /applications": [{ id: "A1", name: "clef-rag-bot", plugin_id: "rag", connector_id: "http",
        connector_config: {}, warmup_url: "https://bot.test/health", description: "" }],
      "GET /datasets": [{ id: "D1", name: "rag-policy-v1", plugin_id: "rag", description: "",
        versions: [{ ...PUBLISHED_VERSION, cases: undefined }] }],
      "GET /plugins": [{ id: "rag", checks: [{ id: "context_recall" }] }],
      "GET /policies": [{ name: "rag-illustrative", version: "0", checksum: "sha256:770e", gates: [] }],
      "GET /health": { status: "ok" },
      "POST /runs": { ...RUN, id: "R9", status: "QUEUED", decision: null, exit_code: null },
      "GET /runs/R9/report": { ...REPORT, run: { ...RUN, id: "R9" } },
    });
    const user = userEvent.setup();
    renderApp("#/runs");

    await user.click(await screen.findByRole("button", { name: "Start run" }));
    await waitFor(() => expect(window.location.hash).toBe("#/runs/R9"));
    const wake = requests.findIndex((r) => r.method === "GET" && r.path === "/health");
    const start = requests.findIndex((r) => r.method === "POST" && r.path === "/runs");
    expect(wake).toBeGreaterThan(-1);
    expect(wake).toBeLessThan(start);
    expect(requests[wake].headers["Authorization"]).toBeUndefined(); // the key never goes there
  });
});

describe("dataset review (R-04)", () => {
  const draft = (cases = [caseRecord("q01"), caseRecord("q02", "APPROVED")]): Version => ({
    id: "V2", dataset_id: "D1", number: 2, status: "DRAFT", checksum: null, case_count: cases.length,
    unreviewed: cases.filter((c) => c.review.status === "UNREVIEWED").length,
    published_at: null, published_by: null, cases,
  });

  it("approving needs the reviewer's name and records it with the decision", async () => {
    storeKey("operator-key-0000");
    let version = draft();
    const { requests } = fakeApi({
      "GET /versions/V2": () => version,
      "POST /cases/C-q01/review": (req: Recorded) => {
        version = draft([{ ...caseRecord("q01", "APPROVED") }, caseRecord("q02", "APPROVED")]);
        return { ...caseRecord("q01", "APPROVED"), review: { status: "APPROVED", by: (req.body as { reviewer: string }).reviewer, at: null, note: null } };
      },
    });
    const user = userEvent.setup();
    renderApp("#/versions/V2");

    const row = (await screen.findByText("q01")).closest("article")!;
    await user.click(within(row).getByRole("button", { name: "Approve" }));
    expect(await screen.findByText(/Enter your name as reviewer/)).toBeInTheDocument();
    expect(requests.filter((r) => r.method === "POST")).toHaveLength(0);

    await user.type(screen.getByLabelText(/Reviewer name/), "Avi Sharma");
    await user.click(within(row).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
    // the decision names the content the reviewer was shown (ADR 0011)
    expect(requests.find((r) => r.method === "POST")!.body).toEqual({
      reviewer: "Avi Sharma", decision: "APPROVED", note: null, content_sha256: "sha256:digest-of-q01",
    });
  });

  it("a stale review is refused, reloads, and shows what was reviewed beside the current content", async () => {
    storeKey("operator-key-0000");
    const edited = { ...caseRecord("q01"), input: { question: "Edited question?" }, content_sha256: "sha256:edited" };
    let version = draft();
    const { requests } = fakeApi({
      "GET /versions/V2": () => version,
      "POST /cases/C-q01/review": (req: Recorded) => {
        if ((req.body as { content_sha256: string }).content_sha256 === "sha256:edited") {
          const approved = { ...edited, review: { status: "APPROVED" as const, by: "Avi Sharma", at: null, note: null } };
          version = draft([approved, caseRecord("q02", "APPROVED")]);
          return approved;
        }
        version = draft([edited, caseRecord("q02", "APPROVED")]); // someone edited it meanwhile
        return { status: 409, body: { detail: "case 'q01' changed after it was loaded for review; nothing was recorded.", content_sha256: "sha256:edited" } };
      },
    });
    const user = userEvent.setup();
    renderApp("#/versions/V2");

    await user.type(await screen.findByLabelText(/Reviewer name/), "Avi Sharma");
    const card = () => screen.getByText("q01").closest("article")!;
    await user.click(within(card()).getByRole("button", { name: "Approve" }));

    expect(await screen.findByText(/q01 changed after you loaded it/)).toBeInTheDocument();
    const reviewed = within(card()).getByRole("region", { name: "What you reviewed" });
    const current = within(card()).getByRole("region", { name: "Current content" });
    expect(reviewed).toHaveTextContent("Question q01?");
    expect(current).toHaveTextContent("Edited question?");
    expect(within(card()).getByText("UNREVIEWED")).toBeInTheDocument();
    expect(requests.filter((r) => r.method === "POST")).toHaveLength(1); // nothing retried for the reviewer

    await user.click(within(card()).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(within(card()).getByText("APPROVED")).toBeInTheDocument());
    const posts = requests.filter((r) => r.method === "POST").map((r) => (r.body as { content_sha256: string }).content_sha256);
    expect(posts).toEqual(["sha256:digest-of-q01", "sha256:edited"]);
    expect(within(card()).queryByRole("region", { name: "What you reviewed" })).toBeNull();
  });

  it("a stale rejection is refused the same way and keeps the reviewer's note", async () => {
    storeKey("operator-key-0000");
    const edited = { ...caseRecord("q01"), expected: { answerable: false }, content_sha256: "sha256:edited" };
    let version = draft();
    fakeApi({
      "GET /versions/V2": () => version,
      "POST /cases/C-q01/review": () => {
        version = draft([edited, caseRecord("q02", "APPROVED")]);
        return { status: 409, body: { detail: "changed", content_sha256: "sha256:edited" } };
      },
    });
    const user = userEvent.setup();
    renderApp("#/versions/V2");

    await user.type(await screen.findByLabelText(/Reviewer name/), "Avi Sharma");
    await user.type(screen.getByLabelText("Note for q01"), "wrong document");
    await user.click(within(screen.getByText("q01").closest("article")!).getByRole("button", { name: "Reject" }));

    expect(await screen.findByText(/q01 changed after you loaded it/)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Current content" })).toHaveTextContent('"answerable": false');
    expect(screen.getByLabelText("Note for q01")).toHaveValue("wrong document");
  });

  it("a review of a version published meanwhile reloads into the frozen view", async () => {
    storeKey("operator-key-0000");
    let version = draft([caseRecord("q01")]);
    fakeApi({
      "GET /versions/V2": () => version,
      "POST /cases/C-q01/review": () => {
        version = { ...draft([caseRecord("q01", "APPROVED")]), status: "PUBLISHED", checksum: "sha256:frozen", published_by: "Someone Else", published_at: "2026-11-29T10:00:00Z" };
        return { status: 409, body: { detail: "cannot review a case: version 2 is published and immutable" } };
      },
    });
    const user = userEvent.setup();
    renderApp("#/versions/V2");

    await user.type(await screen.findByLabelText(/Reviewer name/), "Avi Sharma");
    await user.click(screen.getByRole("button", { name: "Approve" }));

    expect(await screen.findByText(/Version 2 was published meanwhile/)).toBeInTheDocument();
    expect(await screen.findByText(/published by Someone Else/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("a review of a case deleted meanwhile reloads without it", async () => {
    storeKey("operator-key-0000");
    let version = draft();
    fakeApi({
      "GET /versions/V2": () => version,
      "POST /cases/C-q01/review": () => {
        version = draft([caseRecord("q02", "APPROVED")]);
        return { status: 404, body: { detail: "test case 'C-q01' not found" } };
      },
    });
    const user = userEvent.setup();
    renderApp("#/versions/V2");

    await user.type(await screen.findByLabelText(/Reviewer name/), "Avi Sharma");
    await user.click(within(screen.getByText("q01").closest("article")!).getByRole("button", { name: "Approve" }));

    expect(await screen.findByText(/q01 was deleted meanwhile/)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("q01")).toBeNull());
  });

  it("each case shows the full content an approval covers", async () => {
    fakeApi({ "GET /versions/V2": draft() });
    renderApp("#/versions/V2");

    const card = (await screen.findByText("q01")).closest("article")!;
    const full = within(card).getByText("Full content").closest("details")!;
    expect(full).toHaveTextContent('"kind": "single-doc"'); // metadata is not shown elsewhere
    expect(full).toHaveTextContent("sha256:digest-of-q01");
  });

  it("publishing is offered only when every case is approved, and shows a refusal's reason", async () => {
    storeKey("operator-key-0000");
    fakeApi({
      "GET /versions/V2": draft([caseRecord("q01", "APPROVED")]),
      "POST /versions/V2/publish": { status: 409, body: { detail: "cannot publish version 2: 1 rejected case(s): q01" } },
    });
    const user = userEvent.setup();
    renderApp("#/versions/V2");

    await user.type(await screen.findByLabelText(/Reviewer name/), "Avi Sharma");
    await user.click(screen.getByRole("button", { name: /Publish version 2/ }));
    expect(await screen.findByText(/1 rejected case\(s\): q01/)).toBeInTheDocument();
  });

  it("publish is disabled while cases are unreviewed", async () => {
    fakeApi({ "GET /versions/V2": draft() });
    renderApp("#/versions/V2");

    expect(await screen.findByRole("button", { name: /Publish version 2/ })).toBeDisabled();
    expect(screen.getByText(/1 of 2 cases still need review/)).toBeInTheDocument();
  });

  it("a published version shows its checksum and offers no review controls", async () => {
    fakeApi({ "GET /versions/V1": PUBLISHED_VERSION });
    renderApp("#/versions/V1");

    expect(await screen.findByText(/sha256:21cd360e/)).toBeInTheDocument();
    expect(screen.getByText(/published by Avi Sharma/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });
});

describe("operator key", () => {
  it("is entered once, kept for the tab, and never shown back", async () => {
    fakeApi({ "GET /runs": [] });
    const user = userEvent.setup();
    renderApp("#/runs");

    await user.type(screen.getByLabelText(/Operator key/), "operator-key-0000");
    await user.click(screen.getByRole("button", { name: "Save key" }));

    expect(sessionStorage.getItem("eval-operator-key")).toBe("operator-key-0000");
    expect(document.body.textContent).not.toContain("operator-key-0000");
    expect(screen.getByText(/Key saved for this tab/)).toBeInTheDocument();
  });
});
