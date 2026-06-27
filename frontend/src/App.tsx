import { useState } from "react";
import { CanonicalDocument, uploadDocument } from "./api";

// Minimal reviewer shell: upload a document, then inspect every extracted value
// with its confidence and source-text provenance, plus validation + anomalies.
// The full source-crop viewer (page image + bbox overlay) lands with the image
// OCR path; here we surface the source_text the value was extracted from.
export default function App() {
  const [doc, setDoc] = useState<CanonicalDocument | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    try {
      setDoc(await uploadDocument(file));
    } catch (err) {
      setError(String(err));
    }
  }

  return (
    <div style={{ fontFamily: "system-ui", maxWidth: 880, margin: "2rem auto", padding: "0 1rem" }}>
      <h1>Financial Document Intelligence</h1>
      <p style={{ color: "#555" }}>
        Upload an invoice or receipt. Every value is traceable, validated, and confidence-scored.
      </p>
      <input type="file" onChange={onFile} />
      {error && <p style={{ color: "crimson" }}>{error}</p>}

      {doc && (
        <div style={{ marginTop: "1.5rem" }}>
          <h2>
            {doc.doc_type} · {doc.currency} ·{" "}
            <span style={{ color: doc.review_status === "auto_confirmed" ? "green" : "darkorange" }}>
              {doc.review_status}
            </span>
          </h2>

          <h3>Extracted fields (provenance + confidence)</h3>
          <table style={{ borderCollapse: "collapse", width: "100%" }}>
            <thead>
              <tr>
                <th style={th}>Field</th><th style={th}>Value</th>
                <th style={th}>Confidence</th><th style={th}>Source text</th>
              </tr>
            </thead>
            <tbody>
              {doc.fields.map((f) => (
                <tr key={f.name}>
                  <td style={td}>{f.name}</td>
                  <td style={td}>{f.value ?? "—"}</td>
                  <td style={{ ...td, color: f.confidence < 0.7 ? "crimson" : "green" }}>
                    {(f.confidence * 100).toFixed(0)}%
                  </td>
                  <td style={td}>{f.source_text ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <h3>Validation</h3>
          <ul>
            {doc.validation.checks.map((c) => (
              <li key={c.name}>
                {c.name}: <strong>{c.status}</strong>
              </li>
            ))}
          </ul>

          {doc.anomalies.length > 0 && (
            <>
              <h3>Anomalies</h3>
              <ul>
                {doc.anomalies.map((a, i) => (
                  <li key={i}>
                    [{a.severity}] {a.type} — {a.detail}
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </div>
  );
}

const th: React.CSSProperties = { textAlign: "left", borderBottom: "2px solid #ccc", padding: "4px 8px" };
const td: React.CSSProperties = { borderBottom: "1px solid #eee", padding: "4px 8px" };
