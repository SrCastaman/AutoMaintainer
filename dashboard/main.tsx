import { createRoot } from "react-dom/client";
import { useEffect, useState } from "react";
import "./style.css";

type Run = {
  id: string;
  repo_id: string | null;
  started_ns: number;
  issue_number: number | null;
  outcome: string;
  active: boolean;
  requested: boolean;
  provider: string;
  model: string | null;
  usage: { tokens?: number; input_tokens?: number; output_tokens?: number };
  actual_cost: number | null;
  elapsed_ms: number;
  failure: string | null;
  tests: string[];
  diff: string | null;
  files_changed: number;
  proposal?: "sandbox" | "local" | null;
  spans: { agent: string; outcome: string; elapsed_ms: number }[];
};
type Hook = {
  id: number;
  number: number;
  created: number;
  kind: string | null;
  state: string;
  attempts: number | null;
  classification: string | null;
  decision: string | null;
  model: string | null;
  tokens: number;
  conclusion: string | null;
};
function Webhooks({ rows }: { rows: Hook[] | null }) {
  const [pending, filter] = useState(false);
  const active = (h: Hook) => ["QUEUED", "RUNNING", "RETRY"].includes(h.state);
  const visible = (rows ?? []).filter((h) => !pending || active(h));
  return (
    <section className="mb-6" aria-label="GitHub queue">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <small>GITHUB / LOCAL INFERENCE</small>
          <h2>Webhook queue</h2>
        </div>
        <button aria-pressed={pending} onClick={() => filter(!pending)}>
          Pending · {rows?.filter(active).length ?? 0}
        </button>
      </div>
      <small>
        Latest 100 deliveries · Read only · Independent of the workflow filters
      </small>
      {!rows ? (
        <p role="alert">Cannot read the webhook database.</p>
      ) : !visible.length ? (
        <p>{pending ? "No pending analyses." : "No webhook analyses yet."}</p>
      ) : (
        <div className="mt-3 max-h-96 overflow-auto">
          {visible.map((h) => (
            <details key={h.id} className="hook">
              <summary>
                <b>
                  {h.kind ?? "GitHub"} #{h.number}
                </b>{" "}
                ·{" "}
                <span
                  className={
                    h.state === "COMPLETED" ? "text-teal-800" : "text-amber-900"
                  }
                >
                  {h.state}
                </span>{" "}
                · {h.decision?.replaceAll("_", " ") ?? "Awaiting analysis"}
                <br />
                <small>
                  {new Date(h.created * 1000).toLocaleString()} ·{" "}
                  {h.model ?? "Local"} · {h.tokens} tokens
                </small>
              </summary>
              <div className="metrics mt-2">
                <strong>
                  {h.classification ?? "Unclassified"} · {h.attempts ?? 0}{" "}
                  attempts
                </strong>
                <p>
                  {h.conclusion ||
                    (h.state === "LEGACY"
                      ? "Older job without recovery data."
                      : h.state === "STALE"
                        ? "Source or permissions changed."
                        : h.state === "SCREENED"
                          ? "Sensitive content withheld."
                          : h.state === "RETRY"
                            ? "The receiver checks pending work every 30 seconds."
                            : active(h)
                              ? "Waiting for local analysis."
                              : "No conclusion available.")}
                </p>
              </div>
            </details>
          ))}
        </div>
      )}
    </section>
  );
}
type Review = {
  job: number;
  head: string;
  key: string;
  status: string;
  verified: boolean;
  configured: boolean;
};
function CIReview({ row, online }: { row: Review; online: boolean }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [saved, setSaved] = useState("");
  const status = saved || row.status;
  const pending = status === "WAITING_FOR_APPROVAL";
  async function choose(choice: "approve" | "reject") {
    const label = choice === "approve" ? "Approve" : "Reject";
    if (
      !confirm(
        label +
          " proposal " +
          row.key.slice(0, 8) +
          " for job " +
          row.job +
          " locally? This decision is final. No files or GitHub branches will change.",
      )
    )
      return;
    setBusy(true);
    try {
      const response = await fetch(
        "/api/ci/" + row.job + "/" + row.key + "/" + choice,
        { method: "POST", headers: { "X-AM-Action": "ci-decision" } },
      );
      if (!response.ok) throw Error();
      setSaved((await response.json()).status);
      setMessage("Decision recorded locally.");
    } catch {
      setMessage(
        "Decision not confirmed. Check the latest status and checkout before retrying.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <article className="ci-review">
      <div className="flex flex-wrap gap-2 items-center justify-between">
        <h3>Signed subtraction · #{row.job}</h3>
        <b className="ci-status">{status.replaceAll("_", " ")}</b>
      </div>
      <small>
        Commit {row.head.slice(0, 12)} · Proposal {row.key.slice(0, 8)}
      </small>
      {row.verified ? (
        <>
          <p className="mt-3">
            The original function added the inputs. For 2 − 5 it returned 7
            instead of −3.
          </p>
          <div className="ci-grid">
            <div>
              <small>calculator.py · subtract</small>
              <pre>
                <span>− return left + right</span>
                {"\n"}+ return left - right
              </pre>
            </div>
            <div>
              <small>Verified cases · original → proposed</small>
              <div className="ci-cases">
                {[
                  [5, 2, 7, 3],
                  [5, 0, 5, 5],
                  [2, 5, 7, -3],
                  [0, 0, 0, 0],
                ].map(([a, b, old, next]) => (
                  <div key={a + "-" + b}>
                    <small>
                      {a} − {b}
                    </small>
                    <br />
                    {old} → <b>{next}</b>
                  </div>
                ))}
              </div>
            </div>
          </div>
          <p className="mt-2">
            <strong>4/4 passed</strong> · Technical review passed. A decision
            only updates local records.
          </p>
          {pending && (
            <div className="flex flex-wrap gap-2 mt-3">
              <button
                className="ci-approve"
                disabled={!online || busy}
                onClick={() => choose("approve")}
              >
                Approve locally
              </button>
              <button
                disabled={!online || busy}
                onClick={() => choose("reject")}
              >
                Reject proposal
              </button>
            </div>
          )}
        </>
      ) : (
        <p>
          {row.configured
            ? "Review unavailable. Check the revision, source and local policy."
            : "Read only. Start the dashboard with --ci-checkout to review this change."}
        </p>
      )}
      <p role="status">{message}</p>
    </article>
  );
}
type Data = {
  ci: Review[] | null;
  webhooks: Hook[] | null;
  runs: Run[];
  scores: Record<
    string,
    {
      runs: number;
      successes: number;
      tokens: number;
      median_ms: number;
      estimated_cost: number;
    }
  >;
};
const repo = (r: Run) => r.repo_id?.slice(0, 12) ?? "Unscoped";
const status = (r: Run) =>
  r.active && r.requested
    ? "Cancellation requested"
    : r.outcome.replaceAll("_", " ");
const waiting = (r: Run) => r.outcome === "WAITING_FOR_APPROVAL";
function App() {
  const [data, setData] = useState<Data>({
      runs: [],
      scores: {},
      webhooks: [],
      ci: [],
    }),
    [filter, setFilter] = useState("All runs"),
    [scope, setScope] = useState(""),
    [id, pick] = useState(""),
    [notice, say] = useState(""),
    [online, connect] = useState<boolean | null>(null);
  useEffect(() => {
    let stopped = false,
      timer = 0;
    async function sync() {
      try {
        const res = await fetch("/api/runs");
        if (!res.ok) throw Error();
        const next = await res.json();
        if (!stopped) {
          setData(next);
          connect(true);
        }
      } catch {
        if (!stopped) connect(false);
      } finally {
        if (!stopped) timer = window.setTimeout(sync, 5000);
      }
    }
    sync();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);
  const runs = data.runs.filter(
    (r) => !scope || (r.repo_id ?? "none") === scope,
  );
  const groups: Record<string, Run[]> = {
    "All runs": runs,
    Active: runs.filter((r) => r.active),
    Approvals: runs.filter(waiting),
  };
  const list = groups[filter],
    run = list.find((r) => r.id === id) ?? list[0];
  async function cancel(key: string) {
    if (
      !confirm(
        "Request cancellation of " +
          key.slice(0, 10) +
          " at the next workflow checkpoint?",
      )
    )
      return;
    try {
      const res = await fetch("/api/cancel/" + encodeURIComponent(key), {
        method: "POST",
        headers: { "X-AM-Action": "cancel" },
      });
      say(
        res.ok
          ? "Cancellation requested for " + key.slice(0, 10)
          : "Request declined. Check the latest status.",
      );
    } catch {
      say("Connection failed. Check the run before retrying.");
    }
  }
  return (
    <>
      <header>
        <div className="flex items-center justify-between gap-3">
          <strong>
            <span>AM</span> AutoMaintainer
          </strong>
          <small role="status">
            {online === null
              ? "Connecting"
              : online
                ? "● Local · 5s refresh"
                : "Offline · stale data"}
          </small>
        </div>
      </header>
      <main>
        <div className="flex flex-wrap items-end justify-between gap-4 my-8">
          <div>
            <small>OPERATIONS / LOCAL</small>
            <h1>Execution monitor</h1>
          </div>
          <label>
            Repository{" "}
            <select value={scope} onChange={(e) => setScope(e.target.value)}>
              <option value="">All repositories</option>
              {[...new Set(data.runs.map((r) => r.repo_id))].map((k) => (
                <option key={k ?? "none"} value={k ?? "none"}>
                  {k?.slice(0, 12) ?? "Unscoped"}
                </option>
              ))}
            </select>
          </label>
        </div>
        {data.ci === null ? (
          <p role="alert">Cannot read CI proposals.</p>
        ) : (
          data.ci?.length > 0 && (
            <section aria-label="CI proposals" className="mb-6">
              <small>GITHUB ACTIONS / SANDBOX</small>
              <h2>CI proposals</h2>
              <small>
                Latest 20 proposals · Independent of repository filters
              </small>
              <div className="max-h-[36rem] overflow-auto">
                {data.ci.map((row) => (
                  <CIReview key={row.key} row={row} online={online === true} />
                ))}
              </div>
            </section>
          )
        )}
        <Webhooks rows={data.webhooks} />
        <nav className="flex gap-2 flex-wrap mb-4">
          {Object.entries(groups).map(([k, v]) => (
            <button
              key={k}
              aria-pressed={filter === k}
              onClick={() => setFilter(k)}
            >
              {k} · {v.length}
            </button>
          ))}
          <a className="ml-auto self-center underline" href="#benchmark">
            Benchmarks ↓
          </a>
        </nav>
        <p role="status">{notice}</p>
        <div className="grid gap-5 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <section>
            <h2>History</h2>
            <small>Latest 100 runs across repositories</small>
            <div className="max-h-[34rem] overflow-auto my-3">
              {!list.length && (
                <p>
                  No matching runs. Check the filter or run a plan using the
                  same database.
                </p>
              )}
              {list.map((r) => (
                <button
                  className="entry"
                  key={r.id}
                  aria-pressed={run === r}
                  onClick={() => pick(r.id)}
                >
                  <b>
                    {repo(r)} {r.issue_number ? "#" + r.issue_number : ""}
                  </b>{" "}
                  · {r.id.slice(0, 8)}
                  <br />
                  {status(r)}
                  <br />
                  <small>
                    {r.started_ns
                      ? new Date(r.started_ns / 1e6).toLocaleString()
                      : "Time unavailable"}
                  </small>
                </button>
              ))}
            </div>
          </section>
          <section>
            {!run ? (
              <h2>Run details</h2>
            ) : (
              <>
                <small>RUN / {run.id}</small>
                <h2>{status(run)}</h2>
                {waiting(run) && (
                  <div className="metrics mt-2">
                    <p>Human review required. Approval is unavailable here.</p>
                    {run.proposal && (
                      <>
                        <p>
                          Review all changes across {run.files_changed}{" "}
                          {run.files_changed === 1 ? "file" : "files"}. One
                          local decision covers the entire proposal. No code
                          will be published.
                        </p>
                        <p>
                          Run ID · <code>{run.id}</code>
                        </p>
                        <small>
                          Use automaintainer decide with the run ID, --repo{" "}
                          {run.proposal === "local"
                            ? "and the original --issue and any --checks files"
                            : "and the Sandbox checkout"}
                          . Choose --approve or --reject.
                        </small>
                      </>
                    )}
                  </div>
                )}
                {run.failure && <p>Reason · {run.failure}</p>}
                {run.active && !run.requested && (
                  <button
                    className="cancel"
                    disabled={!online}
                    onClick={() => cancel(run.id)}
                  >
                    Request cancellation
                  </button>
                )}
                <div className="metrics grid grid-cols-2 sm:grid-cols-4 gap-3 my-4">
                  {[
                    ["Model", run.model ?? run.provider],
                    ["Tokens", run.usage.tokens ?? "N/A"],
                    ["Actual cost", run.actual_cost ?? "Unknown"],
                    ["Elapsed", Math.round(run.elapsed_ms) + " ms"],
                  ].map(([k, v]) => (
                    <div key={k}>
                      <small>{k}</small>
                      <b className="block">{v}</b>
                    </div>
                  ))}
                </div>
                <h3>Agent timeline</h3>
                <ol>
                  {run.spans.map((s, i) => (
                    <li className="flex justify-between gap-2" key={i}>
                      <b>{s.agent}</b>
                      <span>{s.outcome}</span>
                      <small>{Math.round(s.elapsed_ms)} ms</small>
                    </li>
                  ))}
                </ol>
                {!run.spans.length && <p>No checkpoints recorded.</p>}
                <h3>Test results</h3>
                {run.tests.length
                  ? run.tests.map((t, i) => (
                      <p key={i}>
                        {i ? "Attempt " + i : "Baseline"} · {t}
                      </p>
                    ))
                  : "No tests recorded"}
                <h3>Generated diff</h3>
                {run.diff ? <pre>{run.diff}</pre> : "No retained patch"}
              </>
            )}
          </section>
        </div>
        <section id="benchmark" className="mt-5 overflow-auto">
          <h2>Benchmarks</h2>
          <p>Separate experiment · independent of the repository filter</p>
          {Object.keys(data.scores).length ? (
            <table>
              <thead>
                <tr>
                  {["Mode", "Success", "Tokens", "Median", "Est. cost"].map(
                    (x) => (
                      <th key={x}>{x}</th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {Object.entries(data.scores).map(([name, s]) => (
                  <tr key={name}>
                    <th>{name}</th>
                    <td>
                      <meter value={s.successes} max={s.runs} /> {s.successes}/
                      {s.runs}
                    </td>
                    <td>{s.tokens}</td>
                    <td>{Math.round(s.median_ms)} ms</td>
                    <td>{s.estimated_cost}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            "Start with --report pointing to results.json to compare modes."
          )}
        </section>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
