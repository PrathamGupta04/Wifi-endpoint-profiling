import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import "./App.css";
import { getJson, postJson } from "./api";
import { useAuth } from "./auth";
import { useTheme } from "./theme";
import ChangePassword from "./pages/ChangePassword";
import Login from "./pages/Login";
import Security from "./pages/Security";

/* ---------- settings ---------- */
const SHOW_LIVE_PANEL = true; // set to false to hide the Live Devices tab
const LIVE_REFRESH_MS = 5000;
const LIVE_WINDOW_SECONDS = 30;
const PAGE_SIZE = 10;
const UNCLASSIFIED = "Unclassified";
const PALETTE = ["#3b82f6", "#8b5cf6", "#06b6d4", "#ec4899", "#f97316", "#14b8a6", "#6366f1", "#84cc16", "#0ea5e9", "#a855f7"];

/* ---------- helpers ---------- */
const pct = (value, digits = 1) => `${(value * 100).toFixed(digits)}%`;

function colorFor(type) {
  if (type === UNCLASSIFIED || type === "Unknown device") return "#f59e0b";
  let hash = 0;
  for (const ch of String(type)) hash = (hash * 31 + ch.charCodeAt(0)) % 997;
  return PALETTE[hash % PALETTE.length];
}

function levelColor(confidence) {
  if (confidence < 0.5) return "#ef4444";
  if (confidence < 0.7) return "#f59e0b";
  if (confidence < 0.9) return "#3b82f6";
  return "#10b981";
}

function timeAgo(iso) {
  const seconds = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  return `${Math.floor(minutes / 60)}h ago`;
}

const isRandomMac = (mac) => ["2", "6", "a", "e"].includes((mac || "").charAt(1).toLowerCase());

function exportCsv(rows) {
  const columns = ["profile_id", "predicted_device_type", "best_guess", "confidence_score", "flow_count", "source", "timestamp"];
  const cell = (value) => `"${String(value ?? "").replace(/"/g, '""')}"`;
  const lines = [columns.join(",")].concat(rows.map((row) => columns.map((c) => cell(row[c])).join(",")));
  const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "device_profiles.csv";
  link.click();
  URL.revokeObjectURL(url);
}

/* ---------- small components ---------- */
const ICONS = {
  overview: "M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z",
  live: "M12 20h.01M8.5 16.4a5 5 0 0 1 7 0M5 12.9a10 10 0 0 1 14 0M1.4 9.4a15 15 0 0 1 21.2 0",
  profiles: "M4 6h16M4 12h16M4 18h16",
  classify: "M5 3l14 9-14 9V3z",
  security: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z",
  models: "M18 20V10M12 20V4M6 20v-6",
};

function Icon({ name }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={ICONS[name]} />
    </svg>
  );
}

function TypeBadge({ type }) {
  const color = colorFor(type);
  return (
    <span className="badge" style={{ background: `${color}22`, color }}>
      {type}
    </span>
  );
}

function Meter({ value }) {
  return (
    <div className="meter">
      <div className="meter-track">
        <div className="meter-fill" style={{ width: `${value * 100}%`, background: levelColor(value) }} />
      </div>
      <span>{pct(value)}</span>
    </div>
  );
}

function Kpi({ label, value, hint, color }) {
  return (
    <div className="kpi" style={{ borderLeftColor: color }}>
      <p className="label">{label}</p>
      <p className="value">{value}</p>
      <p className="hint">{hint}</p>
    </div>
  );
}

/* ---------- live devices hook ---------- */
function useLive(enabled) {
  const [devices, setDevices] = useState([]);
  const [error, setError] = useState(false);
  const [paused, setPaused] = useState(false);
  const [updated, setUpdated] = useState(null);

  useEffect(() => {
    if (!enabled || paused) return undefined;
    let cancelled = false;
    const tick = () =>
      getJson(`/api/live-devices?seconds=${LIVE_WINDOW_SECONDS}`)
        .then((list) => {
          if (cancelled) return;
          setDevices(list);
          setError(false);
          setUpdated(new Date());
        })
        .catch(() => {
          if (!cancelled) setError(true);
        });
    tick();
    const id = setInterval(tick, LIVE_REFRESH_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [enabled, paused]);

  return { devices, error, paused, setPaused, updated };
}

/* ---------- layout ---------- */
function Sidebar({ view, setView, liveCount, role }) {
  const items = [
    { id: "overview", label: "Overview" },
    ...(SHOW_LIVE_PANEL ? [{ id: "live", label: "Live Devices", badge: liveCount }] : []),
    { id: "profiles", label: "Device Profiles" },
    ...(role === "admin" ? [{ id: "classify", label: "Classify Device" }] : []),
    { id: "models", label: "Model Performance" },
    ...(role === "admin" ? [{ id: "security", label: "Security" }] : []),
  ];
  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand-mark">◉</span>
        <div>
          <strong>Endpoint Profiler</strong>
          <small>Agentless device profiling</small>
        </div>
      </div>
      <nav className="nav">
        {items.map((item) => (
          <button key={item.id} className={view === item.id ? "active" : ""} onClick={() => setView(item.id)}>
            <Icon name={item.id} />
            {item.label}
            {item.badge > 0 && <span className="count">{item.badge}</span>}
          </button>
        ))}
      </nav>
      <div className="sidebar-foot">
        Random Forest classifier
        <br />
        19 device types · 79 flow features
      </div>
    </aside>
  );
}

function Topbar({ title, subtitle, status, updated, onRefresh, user, theme, onToggleTheme, onChangePassword, onLogout }) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => {
      if (menuRef.current && !menuRef.current.contains(event.target)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const pill =
    status === "ok" ? (
      <span className="pill ok"><span className="dot" /> API connected</span>
    ) : status === "error" ? (
      <span className="pill bad"><span className="dot" /> API offline</span>
    ) : (
      <span className="pill wait"><span className="dot" /> Connecting</span>
    );

  return (
    <header className="topbar">
      <div>
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      <div className="topbar-right">
        {updated && <span className="updated">Updated {updated.toLocaleTimeString()}</span>}
        {pill}
        <button className="btn" onClick={onRefresh}>Refresh</button>
        <button className="btn icon" onClick={onToggleTheme} aria-label="Toggle dark mode" title="Toggle dark mode">
          {theme === "dark" ? "\u2600" : "\u263E"}
        </button>
        <div className="menu" ref={menuRef}>
          <button className="user-btn" onClick={() => setOpen(!open)} aria-haspopup="menu" aria-expanded={open}>
            <span className="avatar">{user.username.charAt(0).toUpperCase()}</span>
            <span className="user-name">{user.username}</span>
            <span className={`role-badge ${user.role}`}>{user.role}</span>
          </button>
          {open && (
            <div className="menu-list" role="menu">
              <div className="menu-info">
                Signed in as <strong>{user.username}</strong>
                <br />
                Session ends at {new Date(user.expires_at).toLocaleTimeString()}
              </div>
              <button role="menuitem" onClick={() => { setOpen(false); onChangePassword(); }}>Change password</button>
              <button role="menuitem" onClick={onLogout}>Sign out</button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

/* ---------- overview ---------- */
function Overview({ stats, profiles, liveCount, onTypeClick, onOpen }) {
  const typeData = Object.entries(stats.device_type_counts)
    .map(([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count);

  const bucketOrder = ["below 50%", "50-70%", "70-90%", "90-100%"];
  const bucketColors = ["#ef4444", "#f59e0b", "#3b82f6", "#10b981"];
  const confidenceData = bucketOrder.map((name) => ({ name, count: stats.confidence_buckets[name] }));

  const unclassified = stats.unclassified_count;
  const classified = stats.total_profiles - unclassified;
  const typesFound = typeData.filter((t) => t.name !== UNCLASSIFIED).length;
  const share = stats.total_profiles ? (unclassified / stats.total_profiles) * 100 : 0;

  const review = useMemo(
    () => [...profiles].filter((p) => p.confidence_score < 0.6).sort((a, b) => a.confidence_score - b.confidence_score).slice(0, 5),
    [profiles]
  );

  return (
    <>
      <div className="grid-kpi">
        <Kpi label="Total profiles" value={stats.total_profiles} hint="Saved in MongoDB" color="#3b82f6" />
        <Kpi label="Average confidence" value={pct(stats.average_confidence)} hint="Across all profiles" color="#10b981" />
        <Kpi label="Device types found" value={typesFound} hint="Out of 19 trained types" color="#8b5cf6" />
        <Kpi label="Unclassified" value={unclassified} hint={`${share.toFixed(1)}% need review`} color="#f59e0b" />
        {SHOW_LIVE_PANEL && <Kpi label="Live devices now" value={liveCount} hint="Seen in the last 30 s" color="#06b6d4" />}
      </div>

      <div className="grid-2">
        <section className="panel">
          <h2>Devices per type</h2>
          <p className="sub">Click a bar to open those profiles</p>
          <ResponsiveContainer width="100%" height={typeData.length * 28 + 40}>
            <BarChart data={typeData} layout="vertical" margin={{ left: 10, right: 20 }}>
              <CartesianGrid strokeDasharray="3 3" horizontal={false} />
              <XAxis type="number" allowDecimals={false} />
              <YAxis type="category" dataKey="name" width={115} tick={{ fontSize: 12 }} />
              <Tooltip cursor={{ fill: "#f1f5f9" }} />
              <Bar dataKey="count" radius={[0, 4, 4, 0]} cursor="pointer" onClick={(entry) => onTypeClick(entry.name ?? entry.payload?.name)}>
                {typeData.map((row) => (
                  <Cell key={row.name} fill={colorFor(row.name)} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </section>

        <div className="stack">
          <section className="panel">
            <h2>Classification outcome</h2>
            <p className="sub">Labelled vs. marked Unclassified</p>
            <div className="donut-wrap">
              <ResponsiveContainer width="100%" height={170}>
                <PieChart>
                  <Pie data={[{ name: "Classified", value: classified }, { name: UNCLASSIFIED, value: unclassified }]} dataKey="value" innerRadius={48} outerRadius={75} paddingAngle={2}>
                    <Cell fill="#10b981" />
                    <Cell fill="#f59e0b" />
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
              <div>
                <div className="legend-row"><span className="legend-dot" style={{ background: "#10b981" }} /> Classified: <strong>{classified}</strong></div>
                <div className="legend-row"><span className="legend-dot" style={{ background: "#f59e0b" }} /> Unclassified: <strong>{unclassified}</strong></div>
                <p className="sub" style={{ margin: "10px 0 0" }}>Threshold: confidence below 0.5 is not labelled</p>
              </div>
            </div>
          </section>

          <section className="panel">
            <h2>Confidence distribution</h2>
            <p className="sub">How sure the model is about each profile</p>
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={confidenceData} margin={{ left: -10, right: 10 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                <YAxis allowDecimals={false} />
                <Tooltip cursor={{ fill: "#f1f5f9" }} />
                <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                  {confidenceData.map((row, index) => (
                    <Cell key={row.name} fill={bucketColors[index]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </section>
        </div>
      </div>

      <section className="panel">
        <h2>Needs review</h2>
        <p className="sub">Lowest-confidence profiles (below 60%). Click a row for details.</p>
        {review.length === 0 ? (
          <div className="empty">Nothing to review. All profiles are 60% or above.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Device type</th><th>Confidence</th><th>Best guess</th><th>Flows</th><th>Time</th></tr>
              </thead>
              <tbody>
                {review.map((p) => (
                  <tr key={p.profile_id} className="clickable" onClick={() => onOpen(p)}>
                    <td><TypeBadge type={p.predicted_device_type} /></td>
                    <td><Meter value={p.confidence_score} /></td>
                    <td>{p.best_guess ?? "-"}</td>
                    <td>{p.flow_count ?? "-"}</td>
                    <td>{new Date(p.timestamp).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

/* ---------- live devices ---------- */
const ML_STALE_MS = 3 * 60 * 1000;

function mlState(d) {
  if (!d.ml_type) return { kind: "off" };
  if (!d.ml_updated || Date.now() - new Date(d.ml_updated).getTime() > ML_STALE_MS) return { kind: "stale" };
  if (d.ml_type === "Collecting") return { kind: "collecting" };
  if (d.ml_type === "Uncertain") return { kind: "uncertain" };
  return { kind: "ok" };
}

function MlCell({ d }) {
  const st = mlState(d);
  if (st.kind === "off") return <span className="muted">-</span>;
  if (st.kind === "stale") return <span className="muted">no recent traffic</span>;
  if (st.kind === "collecting") return <span className="muted">Collecting ({d.ml_flows} flows)</span>;
  const best = d.ml_top && d.ml_top[0] ? d.ml_top[0][0] : "-";
  if (st.kind === "uncertain") {
    return (
      <span className="pill" style={{ background: "#fef3c7", color: "#92400e" }}>
        Uncertain · best {best} {pct(d.ml_confidence)}
      </span>
    );
  }
  return (
    <span style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>
      <TypeBadge type={d.ml_type} />
      <span className="mono">{pct(d.ml_confidence)}</span>
    </span>
  );
}

function MlDetail({ d }) {
  const st = mlState(d);
  return (
    <div style={{ marginTop: 16 }}>
      <h3 style={{ fontSize: 14, margin: "0 0 6px" }}>ML prediction (from traffic)</h3>
      {st.kind === "off" ? (
        <p className="note">The ML watcher is not running. Start ml_watcher.py as Administrator.</p>
      ) : (
        <>
          <p className="note">
            Random Forest trained on traffic recorded on this hotspot. It averages the flows of the last 5 minutes.
            Below 50% confidence the device is shown as Uncertain.
          </p>
          <dl className="details">
            <div><dt>Prediction</dt><dd><MlCell d={d} /></dd></div>
            <div><dt>Flows used</dt><dd>{d.ml_flows}</dd></div>
            <div><dt>Updated</dt><dd>{d.ml_updated ? timeAgo(d.ml_updated) : "-"}</dd></div>
            {(d.ml_top || []).map(([name, p]) => (
              <div key={name}><dt>{name}</dt><dd>{pct(p)}</dd></div>
            ))}
          </dl>
        </>
      )}
    </div>
  );
}

function LiveDetail({ device, onClose }) {
  useEffect(() => {
    const onKey = (event) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <TypeBadge type={device.device_type} />
            <p className="big" style={{ fontSize: 22 }}>{device.hostname || "No hostname"}</p>
          </div>
          <button className="close" onClick={onClose} aria-label="Close">×</button>
        </div>
        <p className="note">
          <strong>Final type: {device.final_type || "unknown"}</strong> ({device.final_source || "-"}).
          DHCP rule that matched: <strong>{device.reason || "none"}</strong>. The ML prediction below comes from the
          device's traffic.
        </p>
        <dl className="details">
          <div><dt>IP address</dt><dd className="mono">{device.ip}</dd></div>
          <div><dt>MAC address</dt><dd className="mono">{device.mac}{isRandomMac(device.mac) ? " (randomized)" : ""}</dd></div>
          <div><dt>Vendor class</dt><dd className="mono">{device.vendor_class || "-"}</dd></div>
          <div><dt>Hostname</dt><dd>{device.hostname || "-"}</dd></div>
          <div><dt>First seen</dt><dd>{new Date(device.first_seen).toLocaleString()}</dd></div>
          <div><dt>Last seen</dt><dd>{timeAgo(device.last_seen)}</dd></div>
        </dl>
        <MlDetail d={device} />
      </div>
    </div>
  );
}

const ML_CLASSES = ["smartphone", "laptop", "tablet"];

function FinalBadge({ d }) {
  if (d.final_type === "conflict") return <span className="pill bad">Conflict</span>;
  if (!d.final_type || d.final_type === "unknown") return <span className="pill">Unknown</span>;
  return <TypeBadge type={d.final_type} />;
}

function LabelSelect({ d, isAdmin, onSaved }) {
  const [busy, setBusy] = useState(false);
  if (!isAdmin) return <span>{d.label || <span className="muted">-</span>}</span>;
  const change = (event) => {
    const label = event.target.value;
    setBusy(true);
    postJson("/api/device-labels", { mac: d.mac, label })
      .then(() => onSaved(d, label))
      .catch((error) => onSaved(d, null, error.message))
      .finally(() => setBusy(false));
  };
  return (
    <select className="select" style={{ minWidth: 120, padding: "4px 8px" }} value={d.label || ""} disabled={busy}
      onClick={(e) => e.stopPropagation()} onChange={change} aria-label={`Label for ${d.ip}`}>
      <option value="">{d.dhcp_class ? `(DHCP: ${d.dhcp_class})` : "(not labelled)"}</option>
      {ML_CLASSES.map((c) => <option key={c} value={c}>{c}</option>)}
    </select>
  );
}

function LiveDevices({ live, isAdmin, notify }) {
  const { devices: rawDevices, error, paused, setPaused, updated } = live;
  const [selected, setSelected] = useState(null);
  const [reviewOnly, setReviewOnly] = useState(false);
  const [labelOverride, setLabelOverride] = useState({});

  // show a label change at once, before the next refresh brings it from the API
  const devices = useMemo(() => rawDevices.map((d) => (d.mac in labelOverride && labelOverride[d.mac] !== (d.label || "")
    ? { ...d, label: labelOverride[d.mac] || null, final_type: labelOverride[d.mac] || d.final_type,
        final_source: labelOverride[d.mac] ? "confirmed by admin" : d.final_source,
        needs_review: labelOverride[d.mac] ? false : d.needs_review }
    : d)), [rawDevices, labelOverride]);

  const onSaved = (d, label, err) => {
    if (err) { notify(`Could not save the label: ${err}`, "bad"); return; }
    setLabelOverride((o) => ({ ...o, [d.mac]: label }));
    notify(label ? `${d.ip} labelled as ${label}` : `Label removed for ${d.ip}`, "good");
  };

  const counts = useMemo(() => {
    const out = {};
    devices.forEach((d) => { const k = d.final_type === "conflict" ? "Conflict" : (d.final_type || "unknown"); out[k] = (out[k] || 0) + 1; });
    return Object.entries(out);
  }, [devices]);
  const reviewCount = devices.filter((d) => d.needs_review).length;
  const shown = reviewOnly ? devices.filter((d) => d.needs_review) : devices;

  return (
    <>
      <div className="banner">
        <span>
          Devices on the hotspot in the last {LIVE_WINDOW_SECONDS} seconds. <strong>Final type</strong> combines the DHCP
          rules and the ML prediction from the device's traffic. {isAdmin && "Use Label to confirm what a device really is."}
        </span>
        <span style={{ display: "flex", gap: 10, alignItems: "center" }}>
          {updated && <span>Updated {updated.toLocaleTimeString()}</span>}
          <button className="btn" onClick={() => setPaused(!paused)}>{paused ? "Resume" : "Pause"}</button>
        </span>
      </div>

      {error && (
        <div className="banner warn">Cannot reach /api/live-devices. Check that the Flask server is running.</div>
      )}

      {(counts.length > 0 || reviewCount > 0) && (
        <div className="chips">
          {counts.map(([type, count]) => (
            <span key={type} className="chip">
              <span className="legend-dot" style={{ background: type === "Conflict" ? "#ef4444" : colorFor(type) }} />
              {type}: <strong>{count}</strong>
            </span>
          ))}
          <button className={`chip ${reviewOnly ? "active" : ""}`} onClick={() => setReviewOnly(!reviewOnly)}
            style={{ cursor: "pointer", borderColor: reviewCount ? "#f59e0b" : undefined }}>
            Needs review: <strong>{reviewCount}</strong> {reviewOnly ? "(showing only these)" : ""}
          </button>
        </div>
      )}

      <section className="panel">
        <h2>Connected devices ({shown.length})</h2>
        <p className="sub">
          {paused ? "Auto-refresh paused" : `Refreshes every ${LIVE_REFRESH_MS / 1000} seconds`}. Click a row for details.
        </p>
        {shown.length === 0 ? (
          <div className="empty">
            {reviewOnly ? "Nothing needs review." : (<>No devices connected right now.<br />
              Turn on the Mobile hotspot, run watcher.py and ml_watcher.py as Administrator, then connect a device.</>)}
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Status</th><th>Final type</th><th>DHCP type</th><th>ML prediction</th><th>Label</th>
                  <th>IP address</th><th>MAC address</th><th>Hostname</th><th>Last seen</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((d) => (
                  <tr key={d.mac} className="clickable" onClick={() => setSelected(d)}>
                    <td><span className="pill ok"><span className="dot live" /> Online</span></td>
                    <td>
                      <FinalBadge d={d} />
                      <div className="muted" style={{ fontSize: 11, marginTop: 4 }}>{d.final_source}</div>
                    </td>
                    <td><TypeBadge type={d.device_type} /></td>
                    <td><MlCell d={d} /></td>
                    <td><LabelSelect d={d} isAdmin={isAdmin} onSaved={onSaved} /></td>
                    <td className="mono">{d.ip}</td>
                    <td className="mono">
                      {d.mac}
                      {isRandomMac(d.mac) && <span className="tag">randomized</span>}
                    </td>
                    <td>{d.hostname || "-"}</td>
                    <td>{timeAgo(d.last_seen)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <LiveMlPanel isAdmin={isAdmin} notify={notify} />
      {selected && <LiveDetail device={selected} onClose={() => setSelected(null)} />}
    </>
  );
}

function LiveMlPanel({ isAdmin, notify }) {
  const [st, setSt] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const running = st?.training?.state === "running";
  const lastState = useRef(null);

  const load = useCallback(() => {
    getJson("/api/ml/status").then((data) => { setSt(data); setErr(null); }).catch((e) => setErr(e.message));
  }, []);
  useEffect(() => {
    load();
    const id = setInterval(load, running ? 3000 : 15000);
    return () => clearInterval(id);
  }, [load, running]);
  useEffect(() => {
    const now = st?.training?.state;
    if (lastState.current === "running" && now && now !== "running") {
      const r = st.training.result;
      if (now === "done" && r) notify(r.deployed ? `New model ${r.version} is now in use` : `New model saved but NOT used: ${r.reason}`, r.deployed ? "good" : "info");
      else notify("Training failed. See the log below.", "bad");
    }
    lastState.current = now;
  }, [st, notify]);

  const act = (path, body, done) => {
    setBusy(true);
    postJson(path, body).then((r) => { if (done) notify(done(r), "good"); load(); })
      .catch((e) => notify(e.message, "bad")).finally(() => setBusy(false));
  };

  if (err) return <section className="panel" style={{ marginTop: 16 }}><h2>Live ML model</h2><div className="banner warn">{err}</div></section>;
  if (!st) return null;
  const m = st.model, s = st.settings, t = st.training, a = st.auto_data;
  const ht = m.honest_test || {};
  const fmt = (v) => (v === null || v === undefined ? "-" : pct(v));

  return (
    <section className="panel" style={{ marginTop: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
        <div>
          <h2>Live ML model</h2>
          <p className="sub">
            ml_watcher.py saves every device's traffic (numbers only) as training data. Labels come from the admin
            {s.mode === "deployment" ? " and, in deployment mode, from DHCP when it recognised the device." : " (learning mode)."}
          </p>
        </div>
        {isAdmin && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <select className="select" value={s.mode} disabled={busy}
              onChange={(e) => act("/api/ml/settings", { mode: e.target.value }, (r) => `Mode: ${r.mode}`)}>
              <option value="learning">Learning mode (admin labels)</option>
              <option value="deployment">Deployment mode (admin + DHCP labels)</option>
            </select>
            <button className="btn primary" disabled={busy || running} onClick={() => act("/api/ml/retrain", {}, () => "Training started")}>
              {running ? "Training..." : "Retrain"}
            </button>
            <button className="btn" disabled={busy || running || !m.can_restore}
              onClick={() => act("/api/ml/restore", {}, (r) => `Restored model ${r.active_version}`)}>Restore previous</button>
          </div>
        )}
      </div>

      <div className="grid-kpi" style={{ marginTop: 12 }}>
        <div className="kpi"><span className="label">Model in use</span><span className="value" style={{ fontSize: 18 }}>{m.active_version || "none yet"}</span>
          <span className="hint">{(m.classes || []).join(", ") || "train a model first"}</span></div>
        <div className="kpi"><span className="label">Unseen-device test</span>
          <span className="value">{ht.score === null || ht.score === undefined ? "-" : pct(ht.score, 0)}</span>
          <span className="hint">{ht.unseen_device_correct ?? 0} of {ht.unseen_devices_tested ?? 0} devices correct</span></div>
        <div className="kpi"><span className="label">Data collected</span><span className="value" style={{ fontSize: 22 }}>{a.total_flows.toLocaleString()} flows</span>
          <span className="hint">{a.devices.length} devices, {a.labelled_devices} with a label</span></div>
        <div className="kpi"><span className="label">Last training</span>
          <span className="value" style={{ fontSize: 22 }}>{t.state === "never" ? "never" : t.state}</span>
          <span className="hint">{t.finished ? timeAgo(t.finished) : t.started ? `started ${timeAgo(t.started)}` : "-"}</span></div>
      </div>
      {ht.score_basis && <p className="note">Test basis: {ht.score_basis}. Each device is tested by a model that never saw it.</p>}

      <div className="grid-2" style={{ marginTop: 12 }}>
        <div>
          <h3 style={{ fontSize: 14, margin: "6px 0" }}>Collected data</h3>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Device</th><th>Flows</th><th>Training label</th><th>From</th></tr></thead>
              <tbody>
                {a.devices.length === 0 && <tr><td colSpan={4} className="muted">Nothing yet. Start ml_watcher.py.</td></tr>}
                {a.devices.map((d) => (
                  <tr key={d.device_id}>
                    <td>{d.hostname || <span className="mono">{d.device_id}</span>}</td>
                    <td>{d.flows.toLocaleString()}</td>
                    <td>{d.training_label || <span className="muted">not used</span>}</td>
                    <td>{d.label_source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div>
          <h3 style={{ fontSize: 14, margin: "6px 0" }}>Model versions</h3>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Version</th><th>Test</th><th>Used?</th>{isAdmin && <th />}</tr></thead>
              <tbody>
                {m.versions.length === 0 && <tr><td colSpan={4} className="muted">No versions yet.</td></tr>}
                {[...m.versions].reverse().map((v) => (
                  <tr key={v.version}>
                    <td className="mono">{v.version}{v.version === m.active_version && <span className="tag">in use</span>}</td>
                    <td>{fmt(v.score)}<div className="muted" style={{ fontSize: 11 }}>{v.devices_tested ? `${v.devices_tested} devices` : ""}</div></td>
                    <td title={v.deploy_reason || ""}>{v.deployed ? "yes" : "no"}<div className="muted" style={{ fontSize: 11 }}>{v.deploy_reason}</div></td>
                    {isAdmin && (
                      <td>
                        {v.version !== m.active_version && (
                          <button className="btn small" disabled={busy || running}
                            onClick={() => act("/api/ml/activate", { version: v.version }, (r) => `Model ${r.active_version} is now in use`)}>
                            Use
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      {t.state === "failed" && t.log_tail && (
        <pre className="banner danger" style={{ whiteSpace: "pre-wrap", marginTop: 12, fontSize: 12 }}>{t.log_tail.slice(-600)}</pre>
      )}
    </section>
  );
}

/* ---------- profiles ---------- */
function Profiles({ profiles, typeFilter, setTypeFilter, onOpen }) {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [sortKey, setSortKey] = useState("timestamp");
  const [sortDir, setSortDir] = useState("desc");
  const [page, setPage] = useState(1);

  const types = useMemo(() => [...new Set(profiles.map((p) => p.predicted_device_type))].sort(), [profiles]);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = profiles.filter((p) => {
      if (typeFilter !== "all" && p.predicted_device_type !== typeFilter) return false;
      if (status === "classified" && p.predicted_device_type === UNCLASSIFIED) return false;
      if (status === "unclassified" && p.predicted_device_type !== UNCLASSIFIED) return false;
      if (!q) return true;
      return [p.predicted_device_type, p.best_guess, p.profile_id, p.mac_address].some((v) =>
        String(v ?? "").toLowerCase().includes(q)
      );
    });
    return filtered.sort((a, b) => {
      const av = a[sortKey] ?? "";
      const bv = b[sortKey] ?? "";
      const cmp = typeof av === "number" && typeof bv === "number" ? av - bv : String(av).localeCompare(String(bv));
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [profiles, typeFilter, status, query, sortKey, sortDir]);

  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const current = Math.min(page, pages);
  const visible = rows.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);
  const filtersActive = query || status !== "all" || typeFilter !== "all";

  const toggleSort = (key) => {
    if (key === sortKey) {
      setSortDir(sortDir === "asc" ? "desc" : "asc");
    } else {
      setSortKey(key);
      setSortDir(key === "predicted_device_type" ? "asc" : "desc");
    }
    setPage(1);
  };
  const arrow = (key) => (key === sortKey ? (sortDir === "asc" ? " ▲" : " ▼") : "");

  const clear = () => {
    setQuery("");
    setStatus("all");
    setTypeFilter("all");
    setPage(1);
  };

  return (
    <section className="panel">
      <div className="toolbar">
        <input className="input" placeholder="Search type, ID or MAC..." value={query} onChange={(e) => { setQuery(e.target.value); setPage(1); }} />
        <select className="select" value={typeFilter} onChange={(e) => { setTypeFilter(e.target.value); setPage(1); }}>
          <option value="all">All device types</option>
          {types.map((t) => (<option key={t} value={t}>{t}</option>))}
        </select>
        <select className="select" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="all">All results</option>
          <option value="classified">Classified only</option>
          <option value="unclassified">Unclassified only</option>
        </select>
        {filtersActive && <button className="btn" onClick={clear}>Clear filters</button>}
        <span className="spacer" />
        <button className="btn primary" onClick={() => exportCsv(rows)} disabled={rows.length === 0}>Export CSV ({rows.length})</button>
      </div>

      {rows.length === 0 ? (
        <div className="empty">No profiles match these filters.</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th className="sortable" onClick={() => toggleSort("predicted_device_type")}>Device type{arrow("predicted_device_type")}</th>
                <th className="sortable" onClick={() => toggleSort("confidence_score")}>Confidence{arrow("confidence_score")}</th>
                <th>Best guess</th>
                <th className="sortable" onClick={() => toggleSort("flow_count")}>Flows{arrow("flow_count")}</th>
                <th>Source</th>
                <th className="sortable" onClick={() => toggleSort("timestamp")}>Time{arrow("timestamp")}</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((p) => (
                <tr key={p.profile_id} className="clickable" onClick={() => onOpen(p)}>
                  <td><TypeBadge type={p.predicted_device_type} /></td>
                  <td><Meter value={p.confidence_score} /></td>
                  <td>{p.best_guess ?? "-"}</td>
                  <td>{p.flow_count ?? "-"}</td>
                  <td>{p.source ?? "-"}</td>
                  <td>{new Date(p.timestamp).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="pager">
        <span>
          {rows.length === 0 ? "0 profiles" : `Showing ${(current - 1) * PAGE_SIZE + 1}-${Math.min(current * PAGE_SIZE, rows.length)} of ${rows.length}`}
        </span>
        <span className="buttons">
          <button className="btn" disabled={current <= 1} onClick={() => setPage(current - 1)}>Previous</button>
          Page {current} of {pages}
          <button className="btn" disabled={current >= pages} onClick={() => setPage(current + 1)}>Next</button>
        </span>
      </div>
    </section>
  );
}

function DetailModal({ profile, onClose }) {
  useEffect(() => {
    const onKey = (event) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const top = Object.entries(profile.class_probabilities || {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, 5);
  const unclassified = profile.predicted_device_type === UNCLASSIFIED;

  return (
    <div className="backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <TypeBadge type={profile.predicted_device_type} />
            <p className="big">{pct(profile.confidence_score)}</p>
            <span className="updated">confidence</span>
          </div>
          <button className="close" onClick={onClose} aria-label="Close">×</button>
        </div>

        <p className="note">
          {unclassified
            ? `Confidence is below the 0.5 threshold, so the system did not commit to a label. Its best guess was ${profile.best_guess ?? "unknown"}.`
            : `Predicted by the Random Forest model from ${profile.flow_count ?? "?"} network flow(s).`}
        </p>

        <dl className="details">
          <div><dt>Best guess</dt><dd>{profile.best_guess ?? "-"}</dd></div>
          <div><dt>Flows used</dt><dd>{profile.flow_count ?? "-"}</dd></div>
          <div><dt>Source</dt><dd>{profile.source ?? "-"}</dd></div>
          <div><dt>Time</dt><dd>{new Date(profile.timestamp).toLocaleString()}</dd></div>
          <div><dt>MAC (reference only)</dt><dd>{profile.mac_address ?? "-"}</dd></div>
          <div><dt>Profile ID</dt><dd className="mono">{profile.profile_id}</dd></div>
        </dl>

        <h2 style={{ fontSize: 15, margin: "18px 0 4px" }}>Top 5 class probabilities</h2>
        {top.map(([name, value]) => (
          <div className="prob" key={name}>
            <span>{name}</span>
            <div className="prob-track"><div className="prob-fill" style={{ width: `${value * 100}%`, background: colorFor(name) }} /></div>
            <span>{pct(value)}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ---------- classify a device ---------- */
function verdictFor(entry) {
  if (entry.predicted_device_type === entry.expected) return ["good", "Correct: matches the sample type"];
  if (entry.predicted_device_type === UNCLASSIFIED) {
    return entry.best_guess === entry.expected
      ? ["warn", `Unclassified, but the best guess (${entry.best_guess}) matches the sample type`]
      : ["warn", `Unclassified: confidence below 0.5 (best guess ${entry.best_guess})`];
  }
  return ["bad", `Different from the sample type (${entry.expected})`];
}

function Classify({ onDone }) {
  const [types, setTypes] = useState([]);
  const [type, setType] = useState("");
  const [count, setCount] = useState(20);
  const [save, setSave] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [history, setHistory] = useState([]);

  useEffect(() => {
    getJson("/api/device-types")
      .then((list) => {
        setTypes(list);
        setType((current) => current || list[0] || "");
      })
      .catch(() => setError("Cannot load device types. Check that Flask is running with the latest app.py."));
  }, []);

  const run = async () => {
    setBusy(true);
    setError("");
    try {
      const sample = await getJson(`/api/sample-flows?type=${encodeURIComponent(type)}&count=${count}`);
      const profile = await postJson("/api/classify-device", { flows: sample.flows, source: "simulated", save });
      const entry = { ...profile, expected: type, saved: save };
      setResult(entry);
      setHistory((list) => [entry, ...list].slice(0, 6));
      if (save) onDone();
    } catch (err) {
      setError(err.message || "Something went wrong");
    } finally {
      setBusy(false);
    }
  };

  const top = result ? Object.entries(result.class_probabilities).sort((a, b) => b[1] - a[1]).slice(0, 5) : [];
  const [tone, message] = result ? verdictFor(result) : [];

  return (
    <div className="grid-2">
      <section className="panel">
        <h2>Simulate a device</h2>
        <p className="sub">Pick a device type. The system takes real flows of that type from the test data and classifies them as one device.</p>

        <div className="form-row">
          <label htmlFor="device-type">Device type to simulate</label>
          <select id="device-type" className="select" value={type} onChange={(e) => setType(e.target.value)}>
            {types.map((t) => (<option key={t} value={t}>{t}</option>))}
          </select>
        </div>

        <div className="form-row">
          <label htmlFor="flow-count">Number of flows: {count}</label>
          <input id="flow-count" type="range" min="5" max="50" step="5" value={count} onChange={(e) => setCount(Number(e.target.value))} />
        </div>

        <label className="check-row">
          <input type="checkbox" checked={save} onChange={(e) => setSave(e.target.checked)} />
          Save the profile to the database
        </label>

        <button className="btn primary" onClick={run} disabled={busy || !type}>
          {busy ? "Classifying..." : "Run classification"}
        </button>

        {error && <div className="banner warn" style={{ marginTop: 14 }}>{error}</div>}

        <p className="note">
          These flows come from the held-out test set. Averaging many flows is easier than classifying a single one,
          so this shows how the system decides. It is not the accuracy measure. The model was tested on devices it
          had already seen; on completely new devices it is much weaker (see Model Performance).
        </p>
      </section>

      <div className="stack">
        <section className="panel">
          <h2>Result</h2>
          {!result ? (
            <div className="empty">Run a classification to see the model's decision.</div>
          ) : (
            <>
              <div className="result-head">
                <TypeBadge type={result.predicted_device_type} />
                <span className={`verdict ${tone}`}>{message}</span>
              </div>
              <p className="big-number">{pct(result.confidence_score)}</p>
              <p className="sub" style={{ margin: 0 }}>
                confidence from {result.flow_count} flows · {result.saved ? "saved to the database" : "not saved"}
              </p>
              <h2 style={{ fontSize: 15, margin: "18px 0 4px" }}>Top 5 class probabilities</h2>
              {top.map(([name, value]) => (
                <div className="prob" key={name}>
                  <span>{name}</span>
                  <div className="prob-track"><div className="prob-fill" style={{ width: `${value * 100}%`, background: colorFor(name) }} /></div>
                  <span>{pct(value)}</span>
                </div>
              ))}
            </>
          )}
        </section>

        {history.length > 1 && (
          <section className="panel">
            <h2>Recent runs</h2>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Sample type</th><th>Result</th><th>Confidence</th></tr></thead>
                <tbody>
                  {history.map((h) => (
                    <tr key={h.profile_id}>
                      <td>{h.expected}</td>
                      <td><TypeBadge type={h.predicted_device_type} /></td>
                      <td>{pct(h.confidence_score)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}

/* ---------- model performance ---------- */
function Models({ comparison }) {
  const best = comparison.models.reduce((a, b) => (b.f1 > a.f1 ? b : a));
  const chartData = comparison.models.map((m) => ({
    name: m.name,
    Accuracy: Number((m.accuracy * 100).toFixed(1)),
    Precision: Number((m.precision * 100).toFixed(1)),
    Recall: Number((m.recall * 100).toFixed(1)),
    "F1-score": Number((m.f1 * 100).toFixed(1)),
  }));

  return (
    <>
      <section className="panel" style={{ marginBottom: 16 }}>
        <h2>Model comparison</h2>
        <p className="sub">{comparison.dataset}</p>
        <ResponsiveContainer width="100%" height={320}>
          <BarChart data={chartData} margin={{ left: 0, right: 20 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="name" />
            <YAxis domain={[0, 100]} unit="%" />
            <Tooltip cursor={{ fill: "#f1f5f9" }} />
            <Legend />
            <Bar dataKey="Accuracy" fill="#3b82f6" radius={[4, 4, 0, 0]} />
            <Bar dataKey="Precision" fill="#10b981" radius={[4, 4, 0, 0]} />
            <Bar dataKey="Recall" fill="#f59e0b" radius={[4, 4, 0, 0]} />
            <Bar dataKey="F1-score" fill="#8b5cf6" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </section>

      <section className="panel">
        <h2>Metrics table</h2>
        <p className="sub">Macro-averaged over all device classes on the held-out test set</p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Model</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>F1-score</th><th /></tr>
            </thead>
            <tbody>
              {comparison.models.map((m) => (
                <tr key={m.name}>
                  <td><strong>{m.name}</strong></td>
                  <td>{pct(m.accuracy)}</td>
                  <td>{pct(m.precision)}</td>
                  <td>{pct(m.recall)}</td>
                  <td>{pct(m.f1)}</td>
                  <td>{m.name === best.name && <span className="badge" style={{ background: "#dcfce7", color: "#166534" }}>Selected model</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <GeneralisationPanel />
    </>
  );
}

/* Measured with device_level_eval.py and device_level_eval2.py (130,299 flows, 100 devices, 19 classes). */
const GENERALISATION = [
  ["A. Random split of flows", "Same devices appear in train and test", "86.4%", "-"],
  ["B. Later flows of known devices", "Same devices, flows from the end of the capture", "79.0%", "96.0%"],
  ["C. Completely unseen devices", "Whole devices held out (10 classes with 2+ devices)", "42.7%", "58.2%"],
];
const UNSEEN_BY_CLASS = [
  ["Plug", 12, 100], ["smartphone", 3, 100], ["Audio", 13, 77], ["VideoDoorbell", 3, 67], ["PC", 11, 64],
  ["Camera", 27, 56], ["Lighting", 9, 33], ["Hub", 7, 14], ["router", 3, 0], ["PowerOutlet", 3, 0],
];

function GeneralisationPanel() {
  return (
    <section className="panel" style={{ marginTop: 16 }}>
      <h2>How well does it work on new devices?</h2>
      <p className="sub">
        The accuracy above comes from a random split, so the same physical devices are in both training and test data.
        A harder and more honest test keeps whole devices out of training.
      </p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>Test</th><th>What it means</th><th>Flow accuracy</th><th>Per-device accuracy</th></tr>
          </thead>
          <tbody>
            {GENERALISATION.map((row) => (
              <tr key={row[0]}>
                <td><strong>{row[0]}</strong></td><td>{row[1]}</td><td>{row[2]}</td><td>{row[3]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3 style={{ marginTop: 22, fontSize: 14 }}>Unseen-device accuracy per class (device level)</h3>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Class</th><th>Devices tested</th><th>Correct</th></tr></thead>
          <tbody>
            {UNSEEN_BY_CLASS.map(([name, n, acc]) => (
              <tr key={name}>
                <td><strong>{name}</strong></td>
                <td>{n}</td>
                <td>
                  <span style={{ display: "inline-block", width: 120, height: 8, background: "var(--border)", borderRadius: 4, verticalAlign: "middle", marginRight: 10 }}>
                    <span style={{ display: "block", width: acc + "%", height: 8, borderRadius: 4, background: acc >= 60 ? "#10b981" : acc >= 30 ? "#f59e0b" : "#ef4444" }} />
                  </span>
                  {acc}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">
        Nine classes (AirPurifier, Fan, Humidifer, SmartBoard, TV, Vacuum_Cleaner, Weather, coffee_maker, printer) come
        from a single device each, so they cannot be tested on an unseen device. Classes with only 3 devices give rough
        numbers (one device is 33%). The live Wi-Fi panel uses DHCP rules, which also work on new devices when they send
        a hostname or vendor class.
      </p>
    </section>
  );
}

/* ---------- app ---------- */
const TITLES = {
  overview: ["Overview", "Fleet summary and classification quality"],
  live: ["Live Devices", "Devices currently connected to the hotspot"],
  profiles: ["Device Profiles", "Every classification result stored in the database"],
  classify: ["Classify a Device", "Simulate a device and see how the model decides"],
  models: ["Model Performance", "Random Forest compared with KNN and Logistic Regression"],
  security: ["Security", "Users, roles and the audit log"],
};

function Skeleton() {
  return (
    <>
      <div className="grid-kpi">
        {[0, 1, 2, 3].map((i) => (<div key={i} className="kpi skeleton" style={{ height: 104 }} />))}
      </div>
      <div className="panel skeleton" style={{ height: 340 }} />
    </>
  );
}

function Dashboard({ user }) {
  const { logout } = useAuth();
  const [theme, toggleTheme] = useTheme();
  const [view, setView] = useState("overview");
  const [data, setData] = useState(null);
  const [status, setStatus] = useState("loading");
  const [updated, setUpdated] = useState(null);
  const [typeFilter, setTypeFilter] = useState("all");
  const [selected, setSelected] = useState(null);
  const [showPassword, setShowPassword] = useState(false);
  const [toasts, setToasts] = useState([]);
  const live = useLive(SHOW_LIVE_PANEL);
  const seen = useRef(null);
  const isAdmin = user.role === "admin";

  const pushToast = useCallback((text, tone = "info") => {
    const id = Date.now() + Math.random();
    setToasts((list) => [...list, { id, text, tone }]);
    setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), 6000);
  }, []);

  // tell the user when a new device joins the hotspot
  useEffect(() => {
    const macs = new Set(live.devices.map((d) => d.mac));
    if (seen.current === null) {
      if (live.updated) seen.current = macs;
      return;
    }
    live.devices.forEach((d) => {
      if (!seen.current.has(d.mac)) pushToast(`New device connected: ${d.device_type} (${d.ip})`, "good");
    });
    seen.current = macs;
  }, [live.devices, live.updated, pushToast]);

  const load = useCallback(() => {
    Promise.all([getJson("/api/stats"), getJson("/api/profiles?limit=1000"), getJson("/api/model-comparison")])
      .then(([stats, profiles, comparison]) => {
        setData({ stats, profiles, comparison });
        setStatus("ok");
        setUpdated(new Date());
      })
      .catch(() => setStatus("error"));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const closeModal = useCallback(() => setSelected(null), []);
  const openType = (type) => {
    if (!type) return;
    setTypeFilter(type);
    setView("profiles");
  };

  const allowed = ["overview", ...(SHOW_LIVE_PANEL ? ["live"] : []), "profiles", "models", ...(isAdmin ? ["classify", "security"] : [])];
  const current = allowed.includes(view) ? view : "overview";
  const [title, subtitle] = TITLES[current];
  const needsData = !["live", "classify", "security"].includes(current);

  let body;
  if (needsData && !data) {
    body =
      status === "error" ? (
        <div className="error-box">
          Cannot load data. Check that the Flask server (app.py) is running.
          <br />
          <br />
          <button className="btn primary" onClick={load}>Retry</button>
        </div>
      ) : (
        <Skeleton />
      );
  } else if (current === "overview") {
    body = <Overview stats={data.stats} profiles={data.profiles} liveCount={live.devices.length} onTypeClick={openType} onOpen={setSelected} />;
  } else if (current === "live") {
    body = <LiveDevices live={live} isAdmin={isAdmin} notify={pushToast} />;
  } else if (current === "classify") {
    body = <Classify onDone={load} />;
  } else if (current === "profiles") {
    body = <Profiles profiles={data.profiles} typeFilter={typeFilter} setTypeFilter={setTypeFilter} onOpen={setSelected} />;
  } else if (current === "security") {
    body = <Security currentUser={user} />;
  } else {
    body = <Models comparison={data.comparison} />;
  }

  return (
    <div className="app">
      <Sidebar view={current} setView={setView} liveCount={live.devices.length} role={user.role} />
      <div className="main">
        <Topbar
          title={title} subtitle={subtitle} status={status} updated={updated} onRefresh={load}
          user={user} theme={theme} onToggleTheme={toggleTheme}
          onChangePassword={() => setShowPassword(true)} onLogout={logout}
        />
        <main className="content">{body}</main>
      </div>
      {selected && <DetailModal profile={selected} onClose={closeModal} />}
      {showPassword && <ChangePassword onClose={() => setShowPassword(false)} onDone={logout} />}
      <div className="toasts" aria-live="polite">
        {toasts.map((t) => (<div key={t.id} className={`toast ${t.tone}`}>{t.text}</div>))}
      </div>
    </div>
  );
}

export default function App() {
  const { user, checking } = useAuth();
  if (checking) {
    return (
      <div className="login-page">
        <p className="loading">Checking your session...</p>
      </div>
    );
  }
  if (!user) return <Login />;
  return <Dashboard user={user} />;
}