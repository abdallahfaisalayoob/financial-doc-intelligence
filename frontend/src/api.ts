// Thin API client for the FDI backend. Org scoping via X-Org-Id header.
const BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";
const ORG = import.meta.env.VITE_ORG_ID ?? "demo-org";

const headers = { "X-Org-Id": ORG };

export interface ProvenanceField {
  name: string;
  value: string | null;
  confidence: number;
  page: number;
  bbox: number[];
  source_text: string | null;
}

export interface CanonicalDocument {
  document_id: string;
  doc_type: string;
  doc_type_confidence: number;
  currency: string | null;
  totals: { total: string | null; subtotal: string | null; tax: string | null };
  fields: ProvenanceField[];
  anomalies: { type: string; severity: string; detail: string | null }[];
  validation: { passed: boolean | null; checks: { name: string; status: string }[] };
  review_status: string;
}

export async function uploadDocument(file: File): Promise<CanonicalDocument> {
  const form = new FormData();
  form.append("file", file);
  const r = await fetch(`${BASE}/documents`, { method: "POST", headers, body: form });
  if (!r.ok) throw new Error(`upload failed: ${r.status}`);
  return r.json();
}

export async function reviewQueue(): Promise<CanonicalDocument[]> {
  const r = await fetch(`${BASE}/review/queue`, { headers });
  return r.json();
}

export async function correctField(id: string, field: string, value: string) {
  await fetch(`${BASE}/review/${id}/correct`, {
    method: "POST",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify({ field_name: field, new_value: value }),
  });
}

export async function confirmDocument(id: string) {
  await fetch(`${BASE}/review/${id}/confirm`, {
    method: "POST",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
}
