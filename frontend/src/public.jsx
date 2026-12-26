import { useMemo, useState } from "react";
import { api } from "./api";
import { AREAS, Card, Field, Map, Select, Table, act, useApi, useForm } from "./ui";

export function Search({ meta }) {
  const [f, bind] = useForm({ grp: "B+", component: "Red cells", area: "RR Nagar" });
  const center = useMemo(() => AREAS[f.area], [f.area]);
  const [data] = useApi(`/search?grp=${encodeURIComponent(f.grp)}&component=${encodeURIComponent(f.component)}&lat=${center[0]}&lng=${center[1]}`);
  return (
    <>
      <h1>Find blood near you</h1>
      <p className="muted">Live compatible stock across blood banks. A hospital must still cross-match before transfusion.</p>
      <Card>
        <div className="row">
          <Field label="Patient's blood group"><Select options={meta.groups} {...bind("grp")} /></Field>
          <Field label="Component"><Select options={meta.components} {...bind("component")} /></Field>
          <Field label="Your area"><Select options={Object.keys(AREAS)} {...bind("area")} /></Field>
        </div>
      </Card>
      <div className="two">
        <Card title="Blood banks">
          <Table head={["Blood bank", "Distance", "Same group", "All compatible"]} rows={data?.map((b) => [
            b.name, `${b.km} km`, b.exact,
            <span title={Object.entries(b.by_group).map(([g, n]) => `${g}: ${n}`).join(", ")}><b className={b.total ? "" : "red"}>{b.total}</b></span>,
          ])} />
        </Card>
        <Card title="Map"><Map points={data || []} center={center} /></Card>
      </div>
    </>
  );
}

export function Login({ onLogin }) {
  const [f, bind, set] = useForm({ email: "", password: "" });
  const submit = (e) => { e.preventDefault(); act(async () => onLogin(await api("/login", f))); };
  return (
    <div className="narrow">
      <h1>Sign in</h1>
      <Card>
        <form onSubmit={submit}>
          <Field label="Email"><input type="email" required {...bind("email")} /></Field>
          <Field label="Password"><input type="password" required {...bind("password")} /></Field>
          <button>Sign in</button> <a href="#/register">Register as a donor</a>
        </form>
      </Card>
      <Card title="Demo accounts">
        <p className="muted">Password for all: demo1234</p>
        <div className="row">
          {["admin", "bank", "hospital", "donor"].map((r) => (
            <button key={r} className="ghost" onClick={() => set({ email: `${r}@demo.in`, password: "demo1234" })}>{r}</button>
          ))}
        </div>
      </Card>
    </div>
  );
}

export function Register({ meta, onLogin }) {
  const [f, bind] = useForm({ name: "", email: "", password: "", grp: "O+", dob: "", sex: "M", weight: "", phone: "", area: "RR Nagar" });
  const [consent, setConsent] = useState(false);
  const submit = (e) => {
    e.preventDefault();
    const [lat, lng] = AREAS[f.area];
    act(async () => onLogin(await api("/register", { ...f, weight: Number(f.weight), lat, lng, consent })), "Welcome, donor");
  };
  return (
    <div className="narrow">
      <h1>Become a donor</h1>
      <Card>
        <form onSubmit={submit}>
          <Field label="Full name"><input required minLength="2" {...bind("name")} /></Field>
          <div className="row">
            <Field label="Email"><input type="email" required {...bind("email")} /></Field>
            <Field label="Password (8 or more)"><input type="password" required minLength="8" {...bind("password")} /></Field>
          </div>
          <div className="row">
            <Field label="Blood group"><Select options={meta.groups} {...bind("grp")} /></Field>
            <Field label="Date of birth"><input type="date" required {...bind("dob")} /></Field>
            <Field label="Sex"><Select options={[["M", "Male"], ["F", "Female"]]} {...bind("sex")} /></Field>
          </div>
          <div className="row">
            <Field label="Weight (kg)"><input type="number" required min="30" max="200" {...bind("weight")} /></Field>
            <Field label="Phone (10 digits)"><input required pattern="\d{10}" {...bind("phone")} /></Field>
            <Field label="Area"><Select options={Object.keys(AREAS)} {...bind("area")} /></Field>
          </div>
          <label className="check"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            I agree to be contacted for emergency requests. My contact details are shared only if I accept one.</label>
          <button disabled={!consent}>Create account</button>
        </form>
      </Card>
    </div>
  );
}
