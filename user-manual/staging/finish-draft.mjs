// Complete the staged "colour-coded scoops" draft up to step 3 (still a draft), so the
// Value and Review steps of the form can be captured. Local test data only.
import { signIn } from "./client.mjs";
const s = await signIn("anita.desai");
const d = (await s.get("/ideas/home-summary")).ideas.find((i) => i.title.startsWith("Colour-coded"));
const cur = await s.get(`/ideas/${d.id}/edit`);
await s.put(`/ideas/${d.id}`, {
  ...cur,
  draft_step: 3,
  impacts: ["safety", "quality"],
  problem_statement: "What: the same steel scoops are used for different raw materials at the dispensing booth. When: two near-misses in the last quarter. Where: the RM dispensing area. Who: dispensing operators and QA. How: scoops are cleaned and reused, and look identical, so a wrong scoop can carry traces between materials.",
  business_case: "Give each material class its own colour of scoop and a matching shadow board, and add a scoop-colour check to the dispensing record. Low cost, and it removes a cross-contamination risk.",
  measure_name: "Dispensing near-misses",
  current_state: "2", baseline_uom: "per quarter", target_state: "0", target_uom: "per quarter",
});
console.log("draft ready at step 3:", d.reference);
