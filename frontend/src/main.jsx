import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, session } from "./api";
import Donor from "./donor";
import { Login, Register, Search } from "./public";
import { Admin, Camps, Dashboard, Forecast, Inventory, Requests } from "./staff";
import { Toast, useApi } from "./ui";
import "./style.css";

const PAGES = {
  admin: [["dashboard", "Dashboard", Dashboard], ["requests", "Requests", Requests], ["inventory", "Inventory", Inventory],
    ["forecast", "Forecast", Forecast], ["camps", "Camps", Camps], ["admin", "Admin", Admin]],
  bank: [["dashboard", "Dashboard", Dashboard], ["requests", "Requests", Requests], ["inventory", "Inventory", Inventory],
    ["forecast", "Forecast", Forecast], ["camps", "Camps", Camps]],
  hospital: [["requests", "Requests", Requests]],
  donor: [["home", "My page", Donor]],
};

function App() {
  const [user, setUser] = useState(session.get());
  const [route, setRoute] = useState(location.hash.slice(2));
  const [meta] = useApi("/meta", 0);
  useEffect(() => {
    const on = () => setRoute(location.hash.slice(2));
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  const login = (u) => { session.set(u); setUser(u); location.hash = "#/" + PAGES[u.role][0][0]; };
  const logout = async () => { await api("/logout", null, "POST").catch(() => {}); session.set(null); setUser(null); location.hash = "#/search"; };

  const pages = user ? PAGES[user.role] : [];
  const Page = pages.find((p) => p[0] === route)?.[2];
  const link = (to, label) => <a key={to} href={"#/" + to} className={route === to ? "on" : ""}>{label}</a>;
  return (
    <>
      <nav>
        <a className="brand" href="#/search"><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" d="M12 2s7 7.6 7 12.5a7 7 0 0 1-14 0C5 9.600 12 2 12 2z" /></svg> Smart Blood Bank</a>
        {link("search", "Find blood")}
        {pages.map(([to, label]) => link(to, label))}
        <span className="grow" />
        {user ? <><span className="who">{user.name}</span><button className="ghost small" onClick={logout}>Sign out</button></>
          : <>{link("register", "Donate")}{link("login", "Sign in")}</>}
      </nav>
      <main>
        {!meta ? <p className="muted">Connecting to the server…</p>
          : Page ? <Page key={route} meta={meta} user={user} />
          : route === "login" ? <Login onLogin={login} />
          : route === "register" ? <Register meta={meta} onLogin={login} />
          : <Search meta={meta} />}
      </main>
      <footer>Student project demo. All organisations and people are made up. Not for real medical use.</footer>
      <Toast />
    </>
  );
}

createRoot(document.getElementById("root")).render(<StrictMode><App /></StrictMode>);
