import { signIn } from "./client.mjs";
const s = await signIn("anita.desai");
const c = await s.get("/ideas/submission-catalog");
console.log("contract", JSON.stringify(c.approval_contract, null, 1).slice(0,1500));
const d = await s.get("/ideas/1c78e2cd-fd01-45f2-8f34-af3660ba897b");
const rest = Object.keys(d).slice(29); console.log(rest);
for (const k of rest) { const v = d[k]; const j = JSON.stringify(v); console.log("--", k, j && j.length > 600 ? j.slice(0,600)+"…" : j); }
