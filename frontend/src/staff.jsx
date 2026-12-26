import { useState } from "react";
import { api } from "./api";
import { Badge, Card, Field, Select, Stat, Table, act, useApi, useForm } from "./ui";

const today = () => new Date().toLocaleDateString("en-CA");
const post = (path, body) => api(path, body, "POST");

export function Dashboard() {
  const [d] = useApi("/dashboard", 5000);
  if (!d) return <p className="muted">Loading…</p>;
  const max = Math.max(1, ...Object.values(d.by_group));
  return (
    <>
      <h1>Dashboard</h1>
      <div className="stats">
        <Stat value={d.available} label="Units in stock" />
        <Stat value={d.expiring} label="Expiring within 7 days" tone={d.expiring ? "hot" : ""} />
        <Stat value={d.expired} label="Units expired unused" />
        <Stat value={d.open_requests} label="Open requests" />
        <Stat value={d.avg_minutes} label="Average minutes to fulfil" />
      </div>
      {d.unmatched.length > 0 && (
        <Card className="alert" title="Urgent requests with no donor yet">
          {d.unmatched.map((r) => <p key={r.id}>#{r.id} {r.hospital}: {r.grp} {r.component.toLowerCase()}</p>)}
        </Card>
      )}
      <div className="two">
        <Card title="Red cell units by group">
          <div className="bars">{Object.entries(d.by_group).map(([g, n]) => (
            <div key={g}><i>{n}</i><div style={{ height: `${(n / max) * 150 + 2}px` }} /><span>{g}</span></div>
          ))}</div>
        </Card>
        <Card title="Likely shortages in the next 7 days">
          <Table head={["Blood bank", "Type", "Stock", "Forecast"]} empty="No shortages forecast"
            rows={d.low.map((x) => [x.bank, `${x.grp} ${x.component}`, x.stock, x.forecast])} />
        </Card>
      </div>
    </>
  );
}

export function Inventory({ meta, user }) {
  const [data, reload] = useApi("/inventory");
  const banks = meta.orgs.filter((o) => o.kind === "bank");
  const [f, bind] = useForm({ bank_id: user.org_id || banks[0]?.id, grp: "O+", component: "Red cells", collected: today(), qty: 1 });
  const [filter, setFilter] = useState("All");
  const submit = async (e) => {
    e.preventDefault();
    await act(() => api("/inventory", { ...f, bank_id: Number(f.bank_id), qty: Number(f.qty) }), "Stock added");
    reload();
  };
  const shown = data?.filter((u) => filter === "All" || u.grp === filter);
  return (
    <>
      <h1>Inventory</h1>
      <Card title="Add units">
        <form className="row end" onSubmit={submit}>
          {user.role === "admin" && <Field label="Blood bank"><Select options={banks.map((b) => [b.id, b.name])} {...bind("bank_id")} /></Field>}
          <Field label="Group"><Select options={meta.groups} {...bind("grp")} /></Field>
          <Field label="Component"><Select options={meta.components} {...bind("component")} /></Field>
          <Field label="Collected on"><input type="date" max={today()} required {...bind("collected")} /></Field>
          <Field label="Units"><input type="number" min="1" max="200" required {...bind("qty")} /></Field>
          <button>Add</button>
        </form>
      </Card>
      <Card title="Stock, earliest expiry first" side={<Select options={["All", ...meta.groups]} value={filter} onChange={(e) => setFilter(e.target.value)} />}>
        <Table head={["Blood bank", "Group", "Component", "Expires", "Units", ""]} rows={shown?.map((u) => {
          const days = Math.round((new Date(u.expires) - new Date(today())) / 864e5);
          return [u.bank, u.grp, u.component, <span className={days <= 7 ? "red" : ""}>{u.expires} ({days} d)</span>, u.qty,
            <button className="small ghost" onClick={async () => {
              if (!confirm(`Discard one ${u.grp} ${u.component} unit?`)) return;
              await act(() => post("/inventory/discard", u), "One unit discarded"); reload();
            }}>Discard 1</button>];
        })} />
      </Card>
    </>
  );
}

export function Requests({ meta, user }) {
  const [data, reload] = useApi("/requests", 4000);
  const hospitals = meta.orgs.filter((o) => o.kind === "hospital");
  const [f, bind] = useForm({ hospital_id: user.org_id || hospitals[0]?.id, grp: "B+", component: "Red cells", units: 2, urgency: "urgent", note: "" });
  const [selected, setSelected] = useState(null);
  const [donors] = useApi(selected ? `/requests/${selected}/donors` : null, 4000);
  const run = async (fn, msg) => { await act(fn, msg); reload(); };
  const canRaise = user.role !== "bank";
  const submit = (e) => {
    e.preventDefault();
    run(async () => {
      const r = await api("/requests", { ...f, units: Number(f.units), hospital_id: Number(f.hospital_id) });
      setSelected(r.id);
      return r;
    }, (r) => `Request #${r.id} raised. ${r.stock_nearby} compatible units nearby, ${r.alerted ? `${r.alerted} donors alerted.` : "Stock is enough, so no donors were disturbed."}`);
  };
  const actions = (r) => r.status !== "open" ? "" : user.role === "bank"
    ? <button className="small" disabled={!r.can_issue} onClick={() => run(() => post(`/requests/${r.id}/issue`), (x) => `${x.issued} units issued`)}>Issue {r.can_issue}</button>
    : <div className="actions">
        <button className="small" onClick={() => run(() => post(`/requests/${r.id}/alert`), (x) => `${x.alerted} more donors alerted`)}>Alert donors</button>
        <button className="small ghost" onClick={() => run(() => post(`/requests/${r.id}/close?status=fulfilled`), "Marked fulfilled")}>Fulfilled</button>
        <button className="small ghost" onClick={() => run(() => post(`/requests/${r.id}/close?status=cancelled`), "Cancelled")}>Cancel</button>
      </div>;
  return (
    <>
      <h1>{canRaise ? "Emergency requests" : "Requests from hospitals"}</h1>
      {canRaise && (
        <Card title="Raise a request">
          <form className="row end" onSubmit={submit}>
            {user.role === "admin" && <Field label="Hospital"><Select options={hospitals.map((h) => [h.id, h.name])} {...bind("hospital_id")} /></Field>}
            <Field label="Patient group"><Select options={meta.groups} {...bind("grp")} /></Field>
            <Field label="Component"><Select options={meta.components} {...bind("component")} /></Field>
            <Field label="Units"><input type="number" min="1" max="20" required {...bind("units")} /></Field>
            <Field label="Urgency"><Select options={["routine", "urgent", "critical"]} {...bind("urgency")} /></Field>
            <Field label="Note (no patient names)"><input maxLength="200" {...bind("note")} /></Field>
            <button>Raise request</button>
          </form>
        </Card>
      )}
      <Card title="Requests">
        <Table head={["#", "Hospital", "Need", "Urgency", "Issued", "Donors", "Status", ""]} rows={data?.map((r) => [
          r.id, r.hospital, `${r.grp} ${r.component}`, <Badge>{r.urgency}</Badge>, `${r.issued}/${r.units}`,
          canRaise ? <button className="small ghost" onClick={() => setSelected(r.id)}>{r.accepted} yes / {r.alerted} asked</button> : `${r.accepted} yes / ${r.alerted} asked`,
          <Badge>{r.status}</Badge>, actions(r),
        ])} />
      </Card>
      {canRaise && selected && (
        <Card title={`Donors for request #${selected}, ranked by the model`} side={<button className="small ghost" onClick={() => setSelected(null)}>Close</button>}>
          <p className="muted">Name and phone appear only after a donor accepts. SMS and push are simulated: alerts appear in the donor's account.</p>
          <Table head={["Donor", "Group", "Distance", "Response score", "Answer", "Phone"]} empty="No donors alerted"
            rows={donors?.map((d) => [d.name, d.grp, `${d.km} km`,
              <span className="score"><span style={{ width: `${d.score * 100}%` }} /><em>{Math.round(d.score * 100)}%</em></span>,
              <Badge>{d.status}</Badge>, d.phone || "hidden"])} />
        </Card>
      )}
    </>
  );
}

export function Forecast({ user }) {
  const [rows] = useApi("/forecast", 15000);
  const [moves, reload] = useApi("/transfers", 6000);
  const [models] = useApi("/models", 0);
  const [component, setComponent] = useState("Red cells");
  const run = async (fn, msg) => { await act(fn, msg); reload(); };
  const shown = rows?.filter((r) => r.component === component).sort((a, b) => (a.stock - a.forecast) - (b.stock - b.forecast));
  const mine = (t) => t.status === "proposed" && (user.role === "admin" || (t.from_bank === user.org_id ? !t.ok_from : !t.ok_to));
  return (
    <>
      <h1>Forecast and transfers</h1>
      <Card title="Suggested transfers" side={<button onClick={() => run(() => post("/transfers/plan"), (r) => `Planner found ${r.moves} moves`)}>Run planner</button>}>
        <p className="muted">Moves units expiring within 14 days to banks expected to run short. Both banks must approve.</p>
        <Table head={["From", "To", "Type", "Units", "Distance", "Approvals", ""]} empty="Press Run planner to get suggestions"
          rows={moves?.map((t) => [t.from_name, t.to_name, `${t.grp} ${t.component}`, t.qty, `${t.km} km`,
            t.status === "proposed" ? `${t.ok_from + t.ok_to} of 2` : <Badge>{t.status}</Badge>,
            mine(t) ? <div className="actions">
              <button className="small" onClick={() => run(() => post(`/transfers/${t.id}?action=approve`), "Approved")}>Approve</button>
              <button className="small ghost" onClick={() => run(() => post(`/transfers/${t.id}?action=reject`), "Rejected")}>Reject</button></div> : ""])} />
      </Card>
      <Card title="Demand forecast, next 7 days" side={<Select options={["Red cells", "Platelets", "Plasma"]} value={component} onChange={(e) => setComponent(e.target.value)} />}>
        <Table head={["Blood bank", "Group", "Forecast", "In stock", "Gap"]} rows={shown?.map((r) => {
          const gap = Math.round((r.stock - r.forecast) * 10) / 10;
          return [r.bank, r.grp, r.forecast, r.stock, <b className={gap < 0 ? "red" : "green"}>{gap > 0 ? "+" : ""}{gap}</b>];
        })} />
      </Card>
      {models && (
        <Card title="How good are the models?">
          <p><b>Donor response</b> (logistic regression, {models.donor.rows} rows, {models.donor.source}): ROC-AUC {models.donor.auc}.
            The top 20% of donors respond at {Math.round(models.donor.top20_rate * 100)}%, against {Math.round(models.donor.base_rate * 100)}% overall.</p>
          <p><b>Demand</b> (gradient boosting, {models.demand.source}): average error {models.demand.mae_model} units,
            against {models.demand.mae_baseline} for a 4-week moving average, over the last {models.demand.test_weeks} weeks.</p>
        </Card>
      )}
    </>
  );
}

export function Camps({ meta, user }) {
  const [camps, reload] = useApi("/camps");
  const banks = meta.orgs.filter((o) => o.kind === "bank");
  const [f, bind] = useForm({ bank_id: user.org_id || banks[0]?.id, title: "", date: today(), place: "", slots: 50 });
  const [open, setOpen] = useState(null);
  const [list, reloadList] = useApi(open ? `/camps/${open}/bookings` : null);
  const submit = async (e) => {
    e.preventDefault();
    await act(() => api("/camps", { ...f, bank_id: Number(f.bank_id), slots: Number(f.slots) }), "Camp scheduled");
    reload();
  };
  return (
    <>
      <h1>Donation camps</h1>
      <Card title="Schedule a camp">
        <form className="row end" onSubmit={submit}>
          {user.role === "admin" && <Field label="Blood bank"><Select options={banks.map((b) => [b.id, b.name])} {...bind("bank_id")} /></Field>}
          <Field label="Title"><input required minLength="3" {...bind("title")} /></Field>
          <Field label="Date"><input type="date" min={today()} required {...bind("date")} /></Field>
          <Field label="Place"><input required {...bind("place")} /></Field>
          <Field label="Slots"><input type="number" min="1" required {...bind("slots")} /></Field>
          <button>Schedule</button>
        </form>
      </Card>
      <Card title="Camps">
        <Table head={["Camp", "Date", "Place", "Blood bank", "Booked"]} rows={camps?.map((c) => [c.title, c.date, c.place, c.bank,
          user.role === "admin" || c.bank_id === user.org_id
            ? <button className="small ghost" onClick={() => setOpen(c.id)}>{c.booked} of {c.slots}</button> : `${c.booked} of ${c.slots}`])} />
      </Card>
      {open && (
        <Card title="Bookings">
          <Table head={["Donor", "Group", "Phone", ""]} empty="No bookings yet" rows={list?.map((a) => [a.name, a.grp, a.phone,
            a.status === "attended" ? <Badge>attended</Badge>
              : <button className="small" onClick={async () => { await act(() => post(`/appointments/${a.id}/attended`), "Donation recorded, one unit added"); reloadList(); }}>Mark donated</button>])} />
        </Card>
      )}
    </>
  );
}

export function Admin({ meta }) {
  const [log] = useApi("/audit");
  const [f, bind] = useForm({ name: "", email: "", password: "", org_id: meta.orgs[0]?.id });
  const submit = (e) => { e.preventDefault(); act(() => api("/staff", { ...f, org_id: Number(f.org_id) }), "Staff account created"); };
  return (
    <>
      <h1>Admin</h1>
      <Card title="Add a staff account">
        <form className="row end" onSubmit={submit}>
          <Field label="Organisation"><Select options={meta.orgs.map((o) => [o.id, o.name])} {...bind("org_id")} /></Field>
          <Field label="Name"><input required minLength="2" {...bind("name")} /></Field>
          <Field label="Email"><input type="email" required {...bind("email")} /></Field>
          <Field label="Password"><input type="password" required minLength="8" {...bind("password")} /></Field>
          <button>Create</button>
        </form>
      </Card>
      <Card title="Audit log">
        <Table head={["Time", "User", "Action", "Detail"]} rows={log?.map((a) => [a.ts.replace("T", " "), a.user, a.action, a.detail])} />
      </Card>
    </>
  );
}
