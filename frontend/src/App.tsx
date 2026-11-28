import { useState } from "react";
import { readKey, storeKey, type Api } from "./api";
import { API_URL } from "./config";
import { CaseEvidencePage } from "./pages/CaseEvidencePage";
import { DatasetsPage } from "./pages/DatasetsPage";
import { RunReportPage } from "./pages/RunReportPage";
import { RunsPage } from "./pages/RunsPage";
import { VersionPage } from "./pages/VersionPage";
import { href, useRoute } from "./router";
import { Link } from "./ui";

function OperatorKey() {
  const [saved, setSaved] = useState(() => readKey() !== "");
  const [draft, setDraft] = useState("");
  if (saved) {
    return (
      <div className="key">
        <span>Key saved for this tab</span>
        <button type="button" className="link-button" onClick={() => { storeKey(""); setSaved(false); }}>
          Forget
        </button>
      </div>
    );
  }
  return (
    <form
      className="key"
      onSubmit={(event) => {
        event.preventDefault();
        storeKey(draft.trim());
        setDraft("");
        setSaved(draft.trim() !== "");
      }}
    >
      <label htmlFor="operator-key">Operator key</label>
      <input id="operator-key" type="password" autoComplete="off" value={draft}
             placeholder="needed only to review, publish or start runs"
             onChange={(e) => setDraft(e.target.value)} />
      <button type="submit">Save key</button>
    </form>
  );
}

export function App({ api }: { api: Api }) {
  const route = useRoute();
  let page;
  switch (route.page) {
    case "runs":
      page = <RunsPage api={api} />;
      break;
    case "run":
      page = <RunReportPage api={api} runId={route.runId} />;
      break;
    case "case":
      page = <CaseEvidencePage api={api} runId={route.runId} caseKey={route.caseKey} />;
      break;
    case "datasets":
      page = <DatasetsPage api={api} />;
      break;
    case "version":
      page = <VersionPage api={api} versionId={route.versionId} />;
      break;
    default:
      page = <p>Nothing at <code>{route.path}</code>. <Link to={href.runs()}>Back to runs</Link></p>;
  }
  return (
    <div className="shell">
      <header className="top">
        <div className="brand">
          <strong>AI evaluation service</strong>
          <span className="muted">release certification with evidence</span>
        </div>
        <nav>
          <Link to={href.runs()} className={route.page === "runs" || route.page === "run" || route.page === "case" ? "active" : ""}>Runs</Link>
          <Link to={href.datasets()} className={route.page === "datasets" || route.page === "version" ? "active" : ""}>Datasets</Link>
        </nav>
        <OperatorKey />
      </header>
      <main>{page}</main>
      <footer className="muted">
        API: <code>{API_URL}</code> · reads are public; reviewing, publishing and starting runs need the operator key
      </footer>
    </div>
  );
}
