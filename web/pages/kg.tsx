import { useRouter } from "next/router";
import { useState } from "react";

import { authFetch } from "../lib/api";
import type { KGResponse } from "../lib/types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export default function KgPage() {
  const router = useRouter();
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<KGResponse | null>(null);
  const [error, setError] = useState("");

  async function submit() {
    setError("");
    setResult(null);
    try {
      const response = await authFetch(`${API_URL}/kg/query`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      if (response.status === 401) {
        await router.push("/login");
        return;
      }
      if (response.status === 403) {
        setError("Insufficient scope for this request.");
        return;
      }
      if (response.status === 503) {
        setError("The backend is starting up. Please try again in a moment.");
        return;
      }
      if (response.status === 422) {
        const body = await response.json();
        const detail = body.detail;
        setError(detail?.supported_patterns ? detail.supported_patterns.join("; ") : JSON.stringify(detail));
        return;
      }
      if (!response.ok) {
        setError("Request failed.");
        return;
      }
      setResult(await response.json());
    } catch {
      setError("Could not reach the backend.");
    }
  }

  const columns = result?.rows.length ? Object.keys(result.rows[0]) : [];

  return (
    <main>
      <h1>Knowledge Graph — Recipe Query</h1>
      <input
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        placeholder="e.g. Find Sichuan recipes"
      />
      <button onClick={submit} disabled={!question}>Ask</button>
      {error && <p role="alert">{error}</p>}
      {result && (
        <section>
          <pre>{result.cypher}</pre>
          <p>{result.count} rows</p>
          <table>
            <thead>
              <tr>{columns.map((column) => <th key={column}>{column}</th>)}</tr>
            </thead>
            <tbody>
              {result.rows.map((row, index) => (
                <tr data-testid="kg-row" key={index}>
                  {columns.map((column) => (
                    <td key={column}>{String(row[column] ?? "")}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </main>
  );
}
