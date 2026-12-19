import { useState, type FormEvent } from "react";
import { fetchGreeting } from "./api";

export function App() {
  const [name, setName] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const greeting = await fetchGreeting(name);
      setMessage(greeting.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="app">
      <header>
        <h1>mark-ideas-built-not</h1>
        <p className="muted">**Mark ideas 'built, not shipped'.** The 'ideas' table shows #8, #9, #10, #13, #14, #15, #21 and #22 as 'built', while their builds are 'unshipped' with no 'pr_url'. The 'idea-queue-reconcile' skill a</p>
      </header>

      <form onSubmit={onSubmit} className="card">
        <label htmlFor="name">Your name</label>
        <input id="name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Ada" />
        <button type="submit" disabled={loading}>
          {loading ? "Asking..." : "Say hello"}
        </button>
      </form>

      {message && <p role="status">{message}</p>}
      {error && <p role="alert">{error}</p>}
    </main>
  );
}
