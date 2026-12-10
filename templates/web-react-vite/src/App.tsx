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
        <h1>{{project_title}}</h1>
        <p className="muted">{{description}}</p>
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
