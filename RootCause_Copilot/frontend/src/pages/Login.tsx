import { Activity } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Button, ErrorBanner } from "../components/ui";
import { login } from "../services/api";

export function Login() {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username, password);
      navigate("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-page p-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-lg border border-line bg-surface p-6">
        <div className="mb-1 flex items-center gap-2 text-lg font-semibold"><Activity size={20} className="text-accent" aria-hidden /> RootCause Copilot</div>
        <p className="mb-5 text-ink2">Sign in to investigate incidents.</p>
        <ErrorBanner message={error} />
        <label className="mb-3 block">
          <span className="mb-1 block text-xs font-medium text-ink2">Username</span>
          <input className="w-full" autoComplete="username" required value={username} onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label className="mb-5 block">
          <span className="mb-1 block text-xs font-medium text-ink2">Password</span>
          <input className="w-full" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <Button type="submit" variant="primary" busy={busy} className="w-full">Sign in</Button>
      </form>
    </div>
  );
}
