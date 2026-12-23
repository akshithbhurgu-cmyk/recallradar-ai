"use client";

import { FormEvent, useState } from "react";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

type Candidate = { fact_key: string; fact_value: string; confidence: number };
type DocumentResult = { id: string; status: string; runs: { facts: Candidate[]; status: string }[] };

async function jsonRequest(path: string, token: string, body?: object, method = "POST") {
  const response = await fetch(`${apiBase}${path}`, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail ?? "Request failed");
  return result;
}

export function DocumentWorkbench() {
  const [token, setToken] = useState("");
  const [incidentId, setIncidentId] = useState("");
  const [document, setDocument] = useState<DocumentResult | null>(null);
  const [message, setMessage] = useState("Upload a PDF or image to begin.");

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const file = new FormData(event.currentTarget).get("file") as File | null;
    if (!file) return;
    setMessage("Uploading securely…");
    try {
      const content = await file.arrayBuffer();
      const contentBase64 = btoa(String.fromCharCode(...new Uint8Array(content)));
      const uploaded = await jsonRequest("/documents", token, { incident_id: incidentId, file_name: file.name, content_type: file.type, content_base64: contentBase64 });
      const processed = await jsonRequest(`/documents/${uploaded.id}/process`, token);
      setDocument(processed);
      setMessage(`Processing is ${processed.status}. Confirm or correct any facts below.`);
    } catch (error) { setMessage(error instanceof Error ? error.message : "Upload failed"); }
  }

  async function confirm(candidate: Candidate) {
    if (!document) return;
    try {
      await jsonRequest(`/documents/${document.id}/facts`, token, { fact_key: candidate.fact_key, fact_value: candidate.fact_value, note: "Confirmed in Phase 6 document workbench." });
      setMessage(`${candidate.fact_key} was confirmed and evidence-linked to the incident.`);
    } catch (error) { setMessage(error instanceof Error ? error.message : "Confirmation failed"); }
  }

  async function manualCorrection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!document) return;
    const form = new FormData(event.currentTarget);
    try {
      await jsonRequest(`/documents/${document.id}/facts`, token, { fact_key: form.get("factKey"), fact_value: form.get("factValue"), note: "Manually entered in Phase 6 document workbench." });
      setMessage("The manually entered fact was confirmed and evidence-linked to the incident.");
      event.currentTarget.reset();
    } catch (error) { setMessage(error instanceof Error ? error.message : "Manual correction failed"); }
  }

  const candidates = document?.runs.flatMap((run) => run.facts) ?? [];
  return <main className="workbench-shell"><section className="workbench-card"><p className="eyebrow">Phase 6 · Human confirmation required</p><h1>Document correction workbench</h1><p className="auth-copy">Digital PDFs are extracted first. Images and scans remain available for manual confirmation until an OCR provider is configured.</p><form className="auth-form" onSubmit={upload}><label>Access token<input value={token} onChange={(e) => setToken(e.target.value)} required /></label><label>Incident ID<input value={incidentId} onChange={(e) => setIncidentId(e.target.value)} required /></label><label>Recall document<input name="file" type="file" accept="application/pdf,image/png,image/jpeg" required /></label><button type="submit">Upload and process</button></form><p className="auth-message">{message}</p>{document && <section className="facts"><h2>Extracted facts</h2>{candidates.length ? candidates.map((candidate) => <div className="fact" key={`${candidate.fact_key}-${candidate.fact_value}`}><span><strong>{candidate.fact_key}</strong>: {candidate.fact_value} ({Math.round(candidate.confidence * 100)}%)</span><button onClick={() => confirm(candidate)}>Confirm</button></div>) : <p>No reliable facts were extracted.</p>}<form className="auth-form" onSubmit={manualCorrection}><label>Fact key<input name="factKey" placeholder="batch_code" required /></label><label>Fact value<input name="factValue" required /></label><button type="submit">Confirm manual fact</button></form></section>}</section></main>;
}
