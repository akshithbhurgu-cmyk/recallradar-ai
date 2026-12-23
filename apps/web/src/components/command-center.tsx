"use client";

import Link from "next/link";
import { FormEvent, useEffect, useMemo, useState } from "react";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

type Session = {
  access_token: string;
  expires_in_seconds: number;
  organization_id: string;
  user: { full_name: string; email: string; role: string; permissions?: string[] };
};
type Incident = { id: string; state: string; title: string; severity: string };
type ImpactNode = {
  id: string;
  node_type: string;
  label: string;
  classification: string;
  explanation: string;
  path: { type?: string; label?: string }[];
};
type Impact = { id: string; status: string; snapshot_sha256: string; nodes: ImpactNode[] };
type Workflow = {
  id: string;
  status: string;
  draft: {
    english?: string;
    hindi?: string;
    citations?: { sop_chunk_id: string; text: string }[];
    trust?: { warning?: string; human_verification_required?: boolean };
  };
};

const stages = ["Add source", "Confirm facts", "Trace impact", "Approve response", "Track resolution"];

async function request<T>(path: string, token: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...init.headers },
  });
  const payload = (await response.json()) as T & { detail?: string };
  if (!response.ok) throw new Error(payload.detail ?? `Request failed (${response.status})`);
  return payload;
}

function asObject(form: HTMLFormElement) {
  return Object.fromEntries(new FormData(form).entries());
}

export function CommandCenter() {
  const [session, setSession] = useState<Session | null>(null);
  const [incident, setIncident] = useState<Incident | null>(null);
  const [batch, setBatch] = useState("CM-2401-R");
  const [impact, setImpact] = useState<Impact | null>(null);
  const [selected, setSelected] = useState<ImpactNode | null>(null);
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [report, setReport] = useState<Record<string, unknown> | null>(null);
  const [severity, setSeverity] = useState("high");
  const [busy, setBusy] = useState(false);
  const [online, setOnline] = useState(true);
  const [message, setMessage] = useState("Create an incident to begin the guided response.");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const saved = sessionStorage.getItem("recallRadarSession");
    if (saved) setSession(JSON.parse(saved) as Session);
    const update = () => setOnline(navigator.onLine);
    update();
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);

  const step = useMemo(() => {
    if (report) return 4;
    if (workflow?.status === "approved_draft") return 4;
    if (impact) return 3;
    if (incident?.state === "investigating") return 2;
    if (incident) return 1;
    return 0;
  }, [incident, impact, workflow, report]);

  async function action(run: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await run();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The action could not be completed.");
    } finally {
      setBusy(false);
    }
  }

  if (!session) {
    return <main className="command-shell"><section className="empty-state"><p className="eyebrow">Secure session required</p><h1>Sign in to open the command center</h1><p>Your tenant and role are derived from the verified session.</p><Link className="primary-button" href="/login">Go to sign in</Link></section></main>;
  }
  const token = session.access_token;

  async function createIncident(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = asObject(event.currentTarget);
    await action(async () => {
      const created = await request<Incident>("/incidents", token, { method: "POST", body: JSON.stringify(values) });
      setIncident(created);
      setMessage("Incident created. Confirm the critical recall facts before tracing impact.");
    });
  }

  async function confirmFact(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!incident) return;
    const values = asObject(event.currentTarget);
    await action(async () => {
      const updated = await request<Incident>(`/incidents/${incident.id}/facts`, token, { method: "POST", body: JSON.stringify(values) });
      setIncident(updated);
      setBatch(String(values.fact_value));
      setMessage("Fact confirmed with evidence. Deterministic traceability is ready.");
    });
  }

  async function traceImpact() {
    if (!incident) return;
    await action(async () => {
      const result = await request<Impact>("/traceability/runs", token, { method: "POST", body: JSON.stringify({ batch_identifier: batch }) });
      await request(`/incidents/${incident.id}/impact/${result.id}`, token, { method: "POST" });
      setImpact(result);
      setSelected(result.nodes[0] ?? null);
      setMessage("Impact snapshot attached. Select any affected entity to see why it is affected.");
    });
  }

  async function runAi() {
    if (!incident) return;
    await action(async () => {
      const started = await request<Workflow>("/ai/workflows", token, { method: "POST", body: JSON.stringify({ incident_id: incident.id, language: "bilingual" }) });
      const drafted = await request<Workflow>(`/ai/workflows/${started.id}/confirm`, token, { method: "POST" });
      setWorkflow(drafted);
      setMessage("The cited bilingual draft is ready for authorized human approval.");
    });
  }

  async function approveAi() {
    if (!workflow) return;
    await action(async () => {
      const approved = await request<Workflow>(`/ai/workflows/${workflow.id}/approve`, token, { method: "POST" });
      setWorkflow(approved);
      setMessage("Draft approved by a human. High-risk execution remains outside AI authority.");
    });
  }

  async function generateReport() {
    if (!incident) return;
    await action(async () => {
      const result = await request<{ content: Record<string, unknown> }>(`/incidents/${incident.id}/reports`, token, { method: "POST" });
      setReport(result.content);
      setMessage("Audited incident report generated from current verified state.");
    });
  }

  return <main className="command-shell">
    <header className="command-header"><div><p className="eyebrow">RecallRadar India</p><h1>Incident command center</h1></div><div className="session-chip"><strong>{session.user.full_name}</strong><span>{session.user.role.replaceAll("_", " ")}</span></div></header>
    {!online && <div className="state-banner danger" role="alert">Offline. Actions are paused until the connection returns.</div>}
    <ol className="stage-strip" aria-label="Incident progress">{stages.map((label, index) => <li className={index === step ? "active" : index < step ? "complete" : ""} aria-current={index === step ? "step" : undefined} key={label}><span>{index + 1}</span>{label}</li>)}</ol>
    <div className="command-grid"><section className="command-main" aria-busy={busy}>
      {error && <div className="state-banner danger" role="alert"><strong>Action failed.</strong> {error}</div>}
      <div className="state-banner" aria-live="polite">{busy ? "Working…" : message}</div>
      {!incident && <section className="stage-panel"><p className="stage-number">Stage 1</p><h2>Add the recall source</h2><form className="console-form" onSubmit={createIncident}><label>Incident title<input name="title" defaultValue="Coconut milk recall" required minLength={3} /></label><label>Severity<select name="severity" value={severity} onChange={(event) => setSeverity(event.target.value)} className={`severity-select severity-${severity}`}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="critical">Critical</option></select></label><label className="wide">Source notice<textarea name="source_text" defaultValue="Supplier recall notice for coconut milk batch CM-2401-R." required /></label><button disabled={busy || !online}>Create incident</button></form></section>}
      {incident && incident.state === "draft" && <section className="stage-panel"><p className="stage-number">Stage 2</p><h2>Confirm critical facts</h2><p>Review evidence before any consequence-producing trace.</p><form className="console-form" onSubmit={confirmFact}><label>Fact key<input name="fact_key" defaultValue="batch_code" required /></label><label>Confirmed value<input name="fact_value" defaultValue={batch} required /></label><label className="wide">Evidence note<textarea name="evidence_note" defaultValue="Confirmed against the supplier recall notice." /></label><button disabled={busy || !online}>Confirm fact</button></form><Link href="/documents">Open document correction workbench</Link></section>}
      {incident?.state === "investigating" && !impact && <section className="stage-panel"><p className="stage-number">Stage 3</p><h2>Trace deterministic impact</h2><label>Confirmed batch code<input value={batch} onChange={(event) => setBatch(event.target.value)} /></label><button className="primary-button" onClick={traceImpact} disabled={busy || !online}>Run impact trace</button></section>}
      {impact && <section className="stage-panel"><p className="stage-number">Stage 3</p><h2>Affected entities</h2><p className="hash">Immutable snapshot {impact.snapshot_sha256.slice(0, 16)}…</p><div className="impact-layout"><div className="impact-list">{impact.nodes.length ? impact.nodes.map((node) => <button className={selected?.id === node.id ? "selected" : ""} key={node.id} onClick={() => setSelected(node)}><strong>{node.label}</strong><span>{node.node_type} · {node.classification}</span></button>) : <p className="empty-inline">No affected entities matched this batch.</p>}</div><aside className="evidence-drawer"><h3>Why affected?</h3>{selected ? <><p>{selected.explanation}</p><ol>{selected.path.map((item, index) => <li key={`${item.label}-${index}`}>{item.label ?? item.type ?? "Evidence link"}</li>)}</ol></> : <p>Select an entity to inspect its evidence chain.</p>}</aside></div>{!workflow && <button className="primary-button" onClick={runAi} disabled={busy || !online}>Draft cited response</button>}</section>}
      {workflow && <section className="stage-panel"><p className="stage-number">Stage 4</p><h2>Review the response draft</h2>{workflow.draft.trust?.warning && <div className="state-banner warning"><strong>Continuity mode.</strong> {workflow.draft.trust.warning}</div>}<article className="draft"><h3>English</h3><p>{workflow.draft.english}</p><h3>हिन्दी</h3><p lang="hi">{workflow.draft.hindi}</p><h3>Citations</h3>{workflow.draft.citations?.map((citation) => <blockquote key={citation.sop_chunk_id}>{citation.text}</blockquote>)}</article>{workflow.status !== "approved_draft" && <button className="primary-button" onClick={approveAi} disabled={busy || !online}>Approve reviewed draft</button>}</section>}
      {workflow?.status === "approved_draft" && <section className="stage-panel"><p className="stage-number">Stage 5</p><h2>Track resolution</h2><p>Use the mobile task panel for outlet evidence and create an incident report at any point.</p><button className="primary-button" onClick={generateReport} disabled={busy || !online}>Generate current report</button>{report && <pre className="report-preview">{JSON.stringify(report, null, 2)}</pre>}</section>}
    </section><aside className="command-aside"><h2>Incident status</h2>{incident ? <dl><dt>ID</dt><dd>{incident.id}</dd><dt>State</dt><dd><span className="status-label">{incident.state}</span></dd><dt>Severity</dt><dd>{incident.severity}</dd><dt>Tenant</dt><dd>{session.organization_id}</dd></dl> : <p>No active incident in this browser session.</p>}<OutletTask token={token} /></aside></div>
  </main>;
}

function OutletTask({ token }: { token: string }) {
  const [taskId, setTaskId] = useState("");
  const [status, setStatus] = useState("Enter an assigned task ID.");
  async function update(complete: boolean) {
    try {
      const result = await request<{ status: string }>(`/incidents/tasks/${taskId}/acknowledge?complete=${complete}`, token, { method: "POST" });
      setStatus(`Task is ${result.status}.`);
    } catch (error) { setStatus(error instanceof Error ? error.message : "Task update failed."); }
  }
  async function evidence(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = asObject(event.currentTarget);
    try {
      await request(`/incidents/tasks/${taskId}/evidence`, token, { method: "POST", body: JSON.stringify({ comment: values.comment, quantity: Number(values.quantity) || null }) });
      setStatus("Evidence attached to the assigned task.");
    } catch (error) { setStatus(error instanceof Error ? error.message : "Evidence upload failed."); }
  }
  return <section className="mobile-task"><p className="eyebrow">Outlet mobile view</p><h2>Assigned task</h2><label>Task ID<input value={taskId} onChange={(event) => setTaskId(event.target.value)} /></label><p aria-live="polite">{status}</p><div className="button-row"><button onClick={() => update(false)} disabled={!taskId}>Acknowledge</button><button onClick={() => update(true)} disabled={!taskId}>Complete</button></div><form onSubmit={evidence}><label>Evidence note<textarea name="comment" required /></label><label>Quantity<input name="quantity" type="number" min="0" step="0.01" /></label><button disabled={!taskId}>Attach evidence</button></form></section>;
}
