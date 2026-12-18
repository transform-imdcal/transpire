import { signIn } from "./client.mjs";
const s = await signIn("anita.desai");
const c = await s.get("/ideas/submission-catalog");
console.log("keys", Object.keys(c));
const short = (a) => (a||[]).map(x => `${x.name}|${x.id}|parent=${x.parent_id ?? ""}`);
for (const k of Object.keys(c)) if (Array.isArray(c[k]) && !["sites","departments"].includes(k)) { console.log("==",k); console.log(short(c[k]).slice(0,40).join("\n")); }
const d = await s.get("/ideas/1c78e2cd-fd01-45f2-8f34-af3660ba897b");
console.log("detail keys", Object.keys(d));
console.log(JSON.stringify(d.approval ?? d.approvals ?? d.route ?? d.stages, null, 1)?.slice(0,2500));
