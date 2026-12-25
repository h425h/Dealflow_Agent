import { useState } from "react";
import type { Files } from "./types.ts";

const API = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "");

/** Only shown when the site is built with a server address. This is the one part that sends files anywhere. */
export function Ask({ files }: { files: Files }) {
  const [q, setQ] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<{ text: string; bad?: boolean } | null>(null);
  if (!API) return null;

  async function send(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setOut(null);
    try {
      const res = await fetch(`${API}/api/ask`, {
        method: "POST", headers: { "content-type": "application/json", authorization: `Bearer ${code}` },
        body: JSON.stringify({ files, question: q }),
      });
      const body = await res.json();
      setOut(res.ok ? { text: body.text } : { text: typeof body.detail === "string" ? body.detail : "The server didn't accept that question.", bad: true });
    } catch {
      setOut({ text: "The server can't be reached.", bad: true });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="askbox" aria-labelledby="ask-title">
      <h2 id="ask-title">Ask about these records</h2>
      <p>This sends the files to your Tieout server and to the model it uses. Everything above stays in this tab.</p>
      <form onSubmit={send}>
        <label>Question<input value={q} onChange={(e) => setQ(e.target.value)} minLength={3} maxLength={2000} required placeholder="Which customers would you call first?" /></label>
        <label>Access code<input type="password" autoComplete="off" value={code} onChange={(e) => setCode(e.target.value)} required /></label>
        <button className="main" disabled={busy}>{busy ? "Asking…" : "Ask"}</button>
      </form>
      {out && <p className={out.bad ? "bad" : "answer"} role="status">{out.text}</p>}
    </section>
  );
}
