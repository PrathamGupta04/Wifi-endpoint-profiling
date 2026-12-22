import { useState } from "react";
import { useAuth } from "../auth";
import { useTheme } from "../theme";

export default function Login() {
  const { login, notice } = useAuth();
  const [theme, toggleTheme] = useTheme();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await login(username.trim(), password);
    } catch (err) {
      setError(err.message);
      setPassword("");
      setBusy(false);
    }
  };

  return (
    <div className="login-page">
      <button className="btn icon login-theme" onClick={toggleTheme} aria-label="Toggle dark mode">
        {theme === "dark" ? "\u2600" : "\u263E"}
      </button>
      <form className="login-card" onSubmit={submit}>
        <div className="login-brand">
          <span className="brand-mark">◉</span>
          <div>
            <strong>Endpoint Profiler</strong>
            <small>Agentless device profiling</small>
          </div>
        </div>

        <h1>Sign in</h1>
        <p className="sub">Authorized users only. Sign-ins are recorded.</p>

        {notice && !error && <div className="banner warn" role="status">{notice}</div>}
        {error && <div className="banner danger" role="alert">{error}</div>}

        <div className="form-row">
          <label htmlFor="username">Username</label>
          <input id="username" className="input full" autoFocus autoComplete="username" value={username}
            onChange={(e) => setUsername(e.target.value)} maxLength={64} required />
        </div>

        <div className="form-row">
          <label htmlFor="password">Password</label>
          <div className="password-wrap">
            <input id="password" className="input full" type={show ? "text" : "password"} autoComplete="current-password"
              value={password} onChange={(e) => setPassword(e.target.value)} maxLength={128} required />
            <button type="button" className="link-btn" onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button>
          </div>
        </div>

        <button className="btn primary wide" type="submit" disabled={busy || !username || !password}>
          {busy ? "Signing in..." : "Sign in"}
        </button>

        <p className="login-foot">Accounts are created by an administrator. There is no public sign-up.</p>
      </form>
    </div>
  );
}