export const session = {
  get: () => { try { return JSON.parse(localStorage.getItem("bb")); } catch { return null; } },
  set: (v) => { try { v ? localStorage.setItem("bb", JSON.stringify(v)) : localStorage.removeItem("bb"); } catch {} },
};

export async function api(path, body, method) {
  const user = session.get();
  const res = await fetch("/api" + path, {
    method: method || (body ? "POST" : "GET"),
    headers: { "Content-Type": "application/json", ...(user && { Authorization: "Bearer " + user.token }) },
    body: body && JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && user) { session.set(null); location.hash = "#/login"; location.reload(); }
    const d = data.detail;
    throw new Error(Array.isArray(d) ? d.map((x) => `${x.loc.at(-1)}: ${x.msg}`).join(", ") : d || "Something went wrong");
  }
  return data;
}
