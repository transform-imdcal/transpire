// Tiny API client for staging manual sample data in the LOCAL dev workspace only.
// Test people come from backend/scripts/seed_test_users.py / seed_test_org.py
// (reserved transpire.example.com domain, dev-only shared password).
export const API = "http://localhost:8000/api/v1";
export const TENANT = process.env.TENANT ?? "transpire-local";
export const PASSWORD = process.env.DEV_TEST_USER_PASSWORD ?? "Transpire-Test#2026";
export const DOMAIN = "transpire.example.com";

if (!/^http:\/\/localhost[:/]/.test(API)) throw new Error("Staging is for the local API only.");

export async function signIn(person) {
  const email = person.includes("@") ? person : `${person}@${DOMAIN}`;
  const jar = new Map();
  const keep = (res) => {
    for (const c of res.headers.getSetCookie?.() ?? []) {
      const [pair] = c.split(";"); const i = pair.indexOf("=");
      jar.set(pair.slice(0, i), pair.slice(i + 1));
    }
  };
  const cookie = () => [...jar].map(([k, v]) => `${k}=${v}`).join("; ");
  const res = await fetch(`${API}/auth/sign-in`, {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ email, password: PASSWORD, preferred_tenant_slug: TENANT }),
  });
  keep(res);
  const body = await res.json();
  if (!res.ok) throw new Error(`sign-in ${email}: ${res.status} ${JSON.stringify(body)}`);
  if (body.selection_required) {
    const t = body.workspaces.find((w) => w.slug === TENANT);
    const r2 = await fetch(`${API}/auth/select-workspace`, {
      method: "POST", headers: { "content-type": "application/json", cookie: cookie() },
      body: JSON.stringify({ selection_token: body.selection_token, tenant_id: t.id }),
    });
    keep(r2);
    if (!r2.ok) throw new Error(`select-workspace ${email}: ${r2.status} ${await r2.text()}`);
  }
  async function call(method, path, data) {
    const headers = { cookie: cookie(), "x-csrf-token": jar.get("transpire_csrf") ?? "" };
    if (data !== undefined) headers["content-type"] = "application/json";
    const r = await fetch(`${API}/t/${TENANT}${path}`, { method, headers, body: data === undefined ? undefined : JSON.stringify(data) });
    keep(r);
    const text = await r.text();
    let json; try { json = text ? JSON.parse(text) : null; } catch { json = text; }
    if (!r.ok) throw new Error(`${email} ${method} ${path}: ${r.status} ${typeof json === "string" ? json : JSON.stringify(json)}`);
    return json;
  }
  return {
    email,
    cookies: () => [...jar],
    get: (p) => call("GET", p), post: (p, d = {}) => call("POST", p, d),
    put: (p, d) => call("PUT", p, d), patch: (p, d) => call("PATCH", p, d), del: (p) => call("DELETE", p),
  };
}
