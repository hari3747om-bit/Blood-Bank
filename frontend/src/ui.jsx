import { useCallback, useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { api } from "./api";

/** Loads data from the API and refreshes it every few seconds. */
export function useApi(path, every = 8000) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const latest = useRef(path);
  latest.current = path;
  const load = useCallback(() => {
    if (!path) return;
    api(path).then((d) => { if (latest.current === path) { setData(d); setError(""); } })
      .catch((e) => setError(e.message));
  }, [path]);
  useEffect(() => {
    setData(null);
    load();
    const t = every && setInterval(load, every);
    return () => clearInterval(t);
  }, [load, every]);
  return [data, load, error];
}

let showToast = () => {};
export function Toast() {
  const [msg, setMsg] = useState(null);
  showToast = setMsg;
  useEffect(() => { if (!msg) return; const t = setTimeout(() => setMsg(null), 4500); return () => clearTimeout(t); }, [msg]);
  return msg && <div role="status" className={"toast " + (msg.bad ? "bad" : "")}>{msg.text}</div>;
}

/** Runs an action and reports the result in a toast. */
export async function act(fn, done) {
  try {
    const r = await fn();
    const text = typeof done === "function" ? done(r) : done;
    if (text) showToast({ text });
    return true;
  } catch (e) {
    showToast({ text: e.message, bad: true });
    return false;
  }
}

export const Card = ({ title, side, children, className = "" }) => (
  <section className={"card " + className}>
    {(title || side) && <header><h2>{title}</h2>{side}</header>}
    {children}
  </section>
);
export const Stat = ({ value, label, tone = "" }) => (
  <div className={"card stat " + tone}><b>{value ?? "–"}</b><span>{label}</span></div>
);
export const Badge = ({ children }) => <span className={"badge " + String(children).toLowerCase()}>{children}</span>;

export function Table({ head, rows, empty = "Nothing here yet" }) {
  if (!rows) return <p className="muted">Loading…</p>;
  if (!rows.length) return <p className="muted">{empty}</p>;
  return (
    <div className="scroll"><table>
      <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
    </table></div>
  );
}

export const Field = ({ label, children }) => <label className="field"><span>{label}</span>{children}</label>;
export const Select = ({ options, ...p }) => (
  <select {...p}>{options.map((o) => {
    const [v, t] = Array.isArray(o) ? o : [o, o];
    return <option key={v} value={v}>{t}</option>;
  })}</select>
);

/** Form state helper: const [f, bind] = useForm({a: ""}); <input {...bind("a")} /> */
export function useForm(initial) {
  const [f, set] = useState(initial);
  const bind = (k) => ({ value: f[k], onChange: (e) => set((old) => ({ ...old, [k]: e.target.value })) });
  return [f, bind, set];
}

export const AREAS = {
  "Jayanagar": [12.9299, 77.5826], "Banashankari": [12.9255, 77.5468], "Kengeri": [12.9081, 77.4872],
  "Vijayanagar": [12.9756, 77.5354], "Indiranagar": [12.9719, 77.6412], "BTM Layout": [12.9166, 77.6101],
  "RR Nagar": [12.9237, 77.5188],
};

export function Map({ points, center }) {
  const el = useRef();
  const map = useRef();
  const layer = useRef();
  useEffect(() => {
    map.current = L.map(el.current, { scrollWheelZoom: false }).setView(center, 12);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap contributors" })
      .addTo(map.current);
    layer.current = L.layerGroup().addTo(map.current);
    return () => map.current.remove();
  }, []);
  useEffect(() => {
    layer.current.clearLayers();
    L.circleMarker(center, { radius: 7, color: "#14284b", fillOpacity: 1 }).bindTooltip("You").addTo(layer.current);
    points.forEach((p) => {
      const tip = document.createElement("span");
      tip.textContent = `${p.name}: ${p.total} units`;
      L.circleMarker([p.lat, p.lng], { radius: 11, color: p.total ? "#b3202a" : "#8a93a5", fillOpacity: 0.75 })
        .bindTooltip(tip).addTo(layer.current);
    });
    if (points.length) map.current.fitBounds([center, ...points.map((p) => [p.lat, p.lng])], { padding: [30, 30] });
  }, [points.map((p) => `${p.id}:${p.total}`).join(), center]);
  return <div className="map" ref={el} />;
}
