import { useRouter } from "next/router";
import { useState } from "react";

import { authFetch } from "../lib/api";
import type { RAGResponse } from "../lib/types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export default function RagPage() {
  const router = useRouter();
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<RAGResponse | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit() {
    setError("");
    setResult(null);
    setLoading(true);
    try {
      const response = await authFetch(`${API_URL}/rag/answer`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, k: 4 }),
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
        setError(typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail));
        return;
      }
      if (!response.ok) {
        setError("Request failed.");
        return;
      }
      setResult(await response.json());
    } catch {
      setError("Could not reach the backend.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main>
      <h1>RAG — Cited Answer</h1>
      <input
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        placeholder="Ask a recipe question..."
      />
      <button onClick={submit} disabled={!question || loading}>
        {loading ? "Asking..." : "Ask"}
      </button>
      {error && <p role="alert">{error}</p>}
      {result && (
        <section>
          <p>
            {result.answer.split(/(\[\d+\])/).map((part, index) => {
              const marker = part.match(/^\[(\d+)\]$/);
              if (!marker) {
                return <span key={index}>{part}</span>;
              }
              return (
                <sup data-testid="citation-marker" key={index} title={`Source ${marker[1]}`}>
                  {part}
                </sup>
              );
            })}
          </p>
          <ul>
            {result.citations.map((citation, index) => (
              <li key={`${citation.chunk_id}-${index}`}>
                [{index + 1}] chunk {citation.chunk_id}, score {citation.score.toFixed(2)}
              </li>
            ))}
          </ul>
          <p>Confidence {result.confidence.toFixed(2)}</p>
        </section>
      )}
    </main>
  );
}
