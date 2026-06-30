import { useRouter } from "next/router";
import { useState } from "react";

import { authFetch } from "../lib/api";
import type { ExtractResponse } from "../lib/types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export default function ExtractPage() {
  const router = useRouter();
  const [text, setText] = useState("");
  const [result, setResult] = useState<ExtractResponse | null>(null);
  const [error, setError] = useState("");

  async function submit() {
    setError("");
    setResult(null);
    try {
      const response = await authFetch(`${API_URL}/extract`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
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
    }
  }

  return (
    <main>
      <h1>Extract — Named Entity Recognition</h1>
      <textarea value={text} onChange={(e) => setText(e.target.value)} />
      <button onClick={submit} disabled={!text}>Extract</button>
      {error && <p role="alert">{error}</p>}
      {result && (
        <section>
          {result.entities.map((entity) => (
            <span
              className="entity-span"
              data-testid="entity-span"
              key={`${entity.start}-${entity.end}-${entity.label}`}
              title={`${entity.label} ${entity.start}-${entity.end}`}
            >
              {entity.text}
            </span>
          ))}
        </section>
      )}
    </main>
  );
}
