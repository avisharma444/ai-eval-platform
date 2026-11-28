import type { Api } from "../api";
import { href } from "../router";
import type { Dataset } from "../types";
import { Link, Loading, Problem, useLoad, when } from "../ui";

export function DatasetsPage({ api }: { api: Api }) {
  const datasets = useLoad(() => api.get<Dataset[]>("/datasets"), [api]);
  return (
    <section>
      <h1>Datasets</h1>
      <p className="lead">Every case starts unreviewed. A version can be published, and then run, only when a
        person has approved every case; once published it is frozen with a checksum, and changes go into a new
        version.</p>
      {datasets.loading && <Loading what="datasets" />}
      <Problem text={datasets.error} />
      {datasets.data?.length === 0 && <p className="muted">No datasets yet.</p>}
      {datasets.data?.map((d) => (
        <div key={d.id} className="panel">
          <h2>{d.name} <span className="muted small">· plugin {d.plugin_id}</span></h2>
          {d.description && <p className="small">{d.description}</p>}
          <table className="grid">
            <thead><tr><th>Version</th><th>Status</th><th>Cases</th><th>Unreviewed</th><th>Checksum</th><th>Published</th></tr></thead>
            <tbody>
              {d.versions.map((v) => (
                <tr key={v.id}>
                  <td><Link to={href.version(v.id)}>v{v.number}</Link></td>
                  <td><span className={`badge ${v.status === "PUBLISHED" ? "good" : "pending-badge"}`}>{v.status}</span></td>
                  <td>{v.case_count}</td>
                  <td>{v.unreviewed}</td>
                  <td><code className="hash">{v.checksum ?? "—"}</code></td>
                  <td>{v.published_by ? `${v.published_by}, ${when(v.published_at)}` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}
