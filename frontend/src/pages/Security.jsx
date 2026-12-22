import { useCallback, useEffect, useState } from "react";
import { deleteJson, getJson, patchJson, postJson } from "../api";

const when = (iso) => (iso ? new Date(iso).toLocaleString() : "Never");
const words = (text) => text.replace(/_/g, " ");

function UserStatus({ user }) {
  if (user.disabled) return <span className="pill bad">Disabled</span>;
  if (user.locked) return <span className="pill wait">Locked</span>;
  return <span className="pill ok">Active</span>;
}

export default function Security({ currentUser }) {
  const [users, setUsers] = useState([]);
  const [log, setLog] = useState([]);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [form, setForm] = useState({ username: "", password: "", role: "viewer" });
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    Promise.all([getJson("/api/users"), getJson("/api/audit-log?limit=100")])
      .then(([userList, logList]) => {
        setUsers(userList);
        setLog(logList);
      })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (action, success) => {
    setError("");
    setMessage("");
    try {
      await action();
      setMessage(success);
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  const createUser = async (event) => {
    event.preventDefault();
    setBusy(true);
    await act(async () => {
      await postJson("/api/users", form);
      setForm({ username: "", password: "", role: "viewer" });
    }, `User '${form.username.toLowerCase()}' created`);
    setBusy(false);
  };

  return (
    <>
      {error && <div className="banner danger" role="alert">{error}</div>}
      {message && <div className="banner" role="status">{message}</div>}

      <div className="grid-2">
        <section className="panel">
          <h2>Users ({users.length})</h2>
          <p className="sub">Accounts that can sign in to this dashboard</p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>User</th><th>Role</th><th>Status</th><th>Last sign-in</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {users.map((u) => {
                  const self = u.username === currentUser.username;
                  return (
                    <tr key={u.username}>
                      <td><strong>{u.username}</strong>{self && <span className="tag">you</span>}</td>
                      <td><span className={`role-badge ${u.role}`}>{u.role}</span></td>
                      <td><UserStatus user={u} /></td>
                      <td>{when(u.last_login)}</td>
                      <td>
                        <div className="actions">
                          {u.locked && (
                            <button className="btn small" onClick={() => act(() => patchJson(`/api/users/${u.username}`, { unlock: true }), `${u.username} unlocked`)}>Unlock</button>
                          )}
                          <button className="btn small" disabled={self}
                            onClick={() => act(() => patchJson(`/api/users/${u.username}`, { disabled: !u.disabled }), `${u.username} ${u.disabled ? "enabled" : "disabled"}`)}>
                            {u.disabled ? "Enable" : "Disable"}
                          </button>
                          <button className="btn small danger" disabled={self}
                            onClick={() => window.confirm(`Delete user '${u.username}'?`) && act(() => deleteJson(`/api/users/${u.username}`), `${u.username} deleted`)}>
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        <div className="stack">
          <section className="panel">
            <h2>Add a user</h2>
            <p className="sub">There is no public sign-up. Only an admin can create accounts.</p>
            <form onSubmit={createUser}>
              <div className="form-row">
                <label htmlFor="new-username">Username</label>
                <input id="new-username" className="input full" value={form.username} autoComplete="off"
                  onChange={(e) => setForm({ ...form, username: e.target.value })} required />
              </div>
              <div className="form-row">
                <label htmlFor="new-password">Temporary password</label>
                <input id="new-password" className="input full" type="password" value={form.password} autoComplete="new-password"
                  onChange={(e) => setForm({ ...form, password: e.target.value })} required />
              </div>
              <div className="form-row">
                <label htmlFor="new-role">Role</label>
                <select id="new-role" className="select" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                  <option value="viewer">Viewer (read-only)</option>
                  <option value="admin">Admin (full access)</option>
                </select>
              </div>
              <button className="btn primary" type="submit" disabled={busy}>{busy ? "Creating..." : "Create user"}</button>
            </form>
          </section>

          <section className="panel">
            <h2>Who can do what</h2>
            <table>
              <thead><tr><th>Role</th><th>Access</th></tr></thead>
              <tbody>
                <tr><td><span className="role-badge admin">admin</span></td><td>Everything: classify devices, manage users, read the audit log</td></tr>
                <tr><td><span className="role-badge viewer">viewer</span></td><td>Read-only: dashboard, profiles, live devices, models</td></tr>
                <tr><td><span className="role-badge viewer">watcher</span></td><td>The watcher script. Sends device data using an API key</td></tr>
              </tbody>
            </table>
          </section>
        </div>
      </div>

      <section className="panel">
        <div className="toolbar" style={{ marginBottom: 4 }}>
          <div>
            <h2>Audit log</h2>
            <p className="sub" style={{ marginBottom: 0 }}>The latest 100 security events</p>
          </div>
          <span className="spacer" />
          <button className="btn" onClick={load}>Refresh</button>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Time</th><th>User</th><th>Event</th><th>Result</th><th>IP address</th><th>Detail</th></tr>
            </thead>
            <tbody>
              {log.map((row, index) => (
                <tr key={`${row.timestamp}-${index}`}>
                  <td>{when(row.timestamp)}</td>
                  <td>{row.username || "-"}</td>
                  <td>{words(row.action)}</td>
                  <td><span className={`pill ${row.ok ? "ok" : "bad"}`}>{row.ok ? "OK" : "Blocked"}</span></td>
                  <td className="mono">{row.ip}</td>
                  <td>{row.detail || "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {log.length === 0 && <div className="empty">No events yet.</div>}
        </div>
      </section>
    </>
  );
}