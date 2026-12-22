import { useEffect, useState } from "react";
import { postJson } from "../api";

export default function ChangePassword({ onClose, onDone }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const onKey = (event) => event.key === "Escape" && !done && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, done]);

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    if (next.length < 8 || !/[A-Za-z]/.test(next) || !/\d/.test(next)) {
      setError("New password needs at least 8 characters, with letters and numbers.");
      return;
    }
    if (next !== repeat) {
      setError("The new passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      await postJson("/api/auth/change-password", { current_password: current, new_password: next });
      setDone(true);
      setTimeout(onDone, 1800);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <div className="backdrop" onClick={done ? undefined : onClose}>
      <form className="modal small" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <div className="modal-head">
          <h2 style={{ margin: 0 }}>Change password</h2>
          {!done && <button type="button" className="close" onClick={onClose} aria-label="Close">×</button>}
        </div>

        {done ? (
          <div className="banner" style={{ marginTop: 16 }}>Password changed. Signing you out so you can sign in again...</div>
        ) : (
          <>
            {error && <div className="banner danger" role="alert" style={{ marginTop: 16 }}>{error}</div>}
            <div className="form-row" style={{ marginTop: 16 }}>
              <label htmlFor="cp-current">Current password</label>
              <input id="cp-current" className="input full" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
            </div>
            <div className="form-row">
              <label htmlFor="cp-new">New password</label>
              <input id="cp-new" className="input full" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required />
            </div>
            <div className="form-row">
              <label htmlFor="cp-repeat">Repeat new password</label>
              <input id="cp-repeat" className="input full" type="password" autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} required />
            </div>
            <button className="btn primary" type="submit" disabled={busy}>{busy ? "Saving..." : "Change password"}</button>
          </>
        )}
      </form>
    </div>
  );
}