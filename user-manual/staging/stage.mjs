// Stage sample Contributor data in the LOCAL transpire-local workspace for manual screenshots.
// No approvals are performed. Idempotent: an idea whose title already exists for its author is skipped.
// Run with the backend started as "backend-no-email" so nothing is emailed.
import { signIn } from "./client.mjs";

const U = {
  anita: "f4e4ae31-be65-4d3d-b2b3-e5b3dfcb8fcd",
  vikram: "fdad002a-7196-48af-97fd-e2090bce9554",
  aarti: "22243149-d662-481f-8a51-5af6f1a28bcc",
  abhishek: "58e4ec78-b397-40c7-b647-d17eb6b3f257",
};

const sessions = {};
const as = async (who) => (sessions[who] ??= await signIn(who));

async function catalogIds(s, catName, subName) {
  const c = await s.get("/ideas/submission-catalog");
  const cat = c.categories.find((x) => x.name === catName);
  const sub = c.subcategories.find((x) => x.name === subName && x.parent_id === cat?.id);
  if (!cat || !sub) throw new Error(`catalog: ${catName} / ${subName} not found`);
  return { site_id: c.default_site_id, department_id: c.default_department_id, category_id: cat.id, subcategory_id: sub.id };
}

async function mine(s) {
  const h = await s.get("/ideas/home-summary");
  return h.ideas;
}

async function createIdea(who, spec, { submit }) {
  const s = await as(who);
  const ids = await catalogIds(s, spec.category, spec.subcategory);
  const { category, subcategory, ...fields } = spec;
  const body = { ...ids, financial_currency: "INR", ...fields };
  const existing = (await mine(s)).find((i) => i.title === spec.title);
  if (existing && !(submit && existing.status === "draft")) { console.log(`skip  ${who}: ${spec.title} (${existing.status})`); return existing.id; }
  const rec = existing ?? await s.post("/ideas", body);
  if (submit) await s.post(`/ideas/${rec.id}/submit`, { ...body, draft_step: 4 });
  console.log(`made  ${who}: ${spec.title} -> ${submit ? "submitted" : `draft step ${spec.draft_step}`}`);
  return rec.id;
}

// ---------- Anita's ideas ----------
const purge = await createIdea("anita.desai", {
  idea_type: "kaizen", draft_step: 4,
  category: "Lead Time & Flow", subcategory: "Changeover & Cleaning Time",
  title: "Cut nitrogen purging time in reactor R-204 from 45 to 25 minutes",
  problem_statement: "What: nitrogen purging before each charge in R-204 takes about 45 minutes. When: every batch, about 60 batches a month. Where: Block B, reactor R-204. Who: shift operators and the next batch waiting. How: purging is timed by habit, not by an oxygen reading, so it runs long every time.",
  business_case: "Fit an inline oxygen analyser and stop purging once O2 is below 2%. Update the batch record and train the three shifts. This saves about 20 minutes a batch, frees 20 hours of reactor time a month and uses less nitrogen.",
  measure_name: "Purging time per batch", current_state: "45", baseline_uom: "min", target_state: "25", target_uom: "min",
  impacts: ["delivery", "productivity", "cost"],
  estimated_annual_saving: 180000, cost_avoidance: 0, investment_required: 95000,
  impact_comment: "About 20 reactor hours a month freed for extra batches.",
  financial_comment: "Nitrogen and utility saving. Investment is one inline O2 analyser.",
}, { submit: true });

const solvent = await createIdea("anita.desai", {
  idea_type: "project", project_category: "Lean Six Sigma", project_subtype: "Green Belt", draft_step: 4,
  category: "Material", subcategory: "Raw Material Yield Improvement",
  title: "Recover methanol from mother liquor in Block B",
  problem_statement: "What: methanol mother liquor from crystallisation is sent for incineration. When: every batch of the two main APIs. Where: Block B crystallisation and the ETP. Who: production and EHS. How: there is no recovery step, so about 1,800 litres a month is lost and incineration costs keep rising.",
  business_case: "Run a Green Belt project to add a distillation step, test recovered methanol against the specification and qualify it for reuse in the first wash. Target: recover at least 70% of the methanol.",
  measure_name: "Methanol recovered", current_state: "0", baseline_uom: "%", target_state: "70", target_uom: "%",
  impacts: ["cost", "safety", "quality"],
  estimated_annual_saving: 1450000, cost_avoidance: 320000, investment_required: 2200000,
  impact_comment: "Less solvent to incinerate and fewer tanker movements.",
  financial_comment: "Saving on fresh methanol and incineration. Investment covers the column and QC testing.",
}, { submit: true });

await createIdea("anita.desai", {
  idea_type: "kaizen", draft_step: 2,
  category: "Customer Quality", subcategory: "Packing & Labelling Errors",
  title: "Colour-coded scoops to stop raw material mix-ups at dispensing",
  problem_statement: "What: the same steel scoops are used for different raw materials at the dispensing booth. When: two near-misses in the last quarter. Where: the RM dispensing area.",
  business_case: "",
}, { submit: false });

// ---------- Colleagues' ideas (for the Idea Bank) ----------
const changeover = await createIdea("vikram.rao", {
  idea_type: "kaizen", draft_step: 4,
  category: "Lead Time & Flow", subcategory: "Changeover & Cleaning Time",
  title: "Quick changeover kit for blister packing line 2",
  problem_statement: "What: format changeover on blister line 2 takes about 3 hours. When: 12 changeovers a month. Where: packing hall, line 2. Who: packing operators and engineering. How: tools and change parts are fetched from the store during the changeover.",
  business_case: "Prepare a changeover trolley with every change part and tool, pre-set the forming station off line and use a checklist. Target: under 90 minutes.",
  measure_name: "Changeover time", current_state: "180", baseline_uom: "min", target_state: "90", target_uom: "min",
  impacts: ["delivery", "productivity"],
  estimated_annual_saving: 420000, cost_avoidance: 0, investment_required: 60000,
  impact_comment: "18 more packing hours a month.", financial_comment: "Overtime and idle time saving.",
}, { submit: true });

await createIdea("aarti.sinha", {
  idea_type: "project", project_category: "Improvement Project", draft_step: 4,
  category: "ESG / ENCON", subcategory: "Energy Conservation (Power / Fuel)",
  title: "Replace failed steam traps in the utility block",
  problem_statement: "What: a steam trap survey found 38 of 120 traps failed open. When: continuous loss, all year. Where: utility block and Block A headers. Who: utilities team. How: no planned trap testing, so failures go unnoticed.",
  business_case: "Replace the failed traps, start quarterly ultrasonic testing and log every trap in the maintenance system. Expected 8% cut in boiler fuel.",
  measure_name: "Boiler fuel use", current_state: "100", baseline_uom: "% of today", target_state: "92", target_uom: "% of today",
  impacts: ["cost", "safety"],
  estimated_annual_saving: 2600000, cost_avoidance: 0, investment_required: 750000,
  impact_comment: "Lower fuel use and fewer steam leaks near walkways.", financial_comment: "Fuel saving on the briquette boiler.",
}, { submit: true });

await createIdea("rahul.mehta", {
  idea_type: "kaizen", draft_step: 4,
  category: "Logistics & Dispatch", subcategory: "Warehouse Picking Accuracy",
  title: "Scan the lot barcode before issuing raw material",
  problem_statement: "What: the wrong lot was issued to production three times this year. When: mostly at night shift handover. Where: RM warehouse issue counter. Who: warehouse staff and production. How: lot numbers are read and typed by hand.",
  business_case: "Use the existing handheld scanners to scan the lot label against the issue slip before release. The system blocks a mismatch.",
  measure_name: "Wrong-lot issues", current_state: "3", baseline_uom: "per year", target_state: "0", target_uom: "per year",
  impacts: ["quality", "safety"],
  estimated_annual_saving: 0, cost_avoidance: 500000, investment_required: 0,
  impact_comment: "Removes a GMP deviation risk.", financial_comment: "Avoids investigation and rework cost.",
}, { submit: true });

// ---------- Endorsements ----------
async function askEndorse(ownerWho, ideaId, userIds, message) {
  const s = await as(ownerWho);
  try { const r = await s.post(`/ideas/${ideaId}/endorsements`, { user_ids: userIds, message }); console.log(`endorse ask ${ownerWho}: ${r.asked}`); }
  catch (e) { console.log(`endorse ask skipped: ${e.message.slice(0, 160)}`); }
}
async function answer(who, ideaId, decision, comment) {
  const s = await as(who);
  const req = (await s.get("/ideas/home-summary")).endorsement_requests.find((e) => e.idea_id === ideaId);
  if (!req) { console.log(`no open request for ${who}`); return; }
  await s.post(`/ideas/${ideaId}/endorsements/${req.id}/respond`, { decision, comment });
  console.log(`${who} ${decision}d`);
}

await askEndorse("anita.desai", purge, [U.vikram, U.aarti, U.abhishek], "We tried a manual O2 check on two batches and purging finished in 24 minutes. Would you back this?");
await answer("vikram.rao", purge, "endorse", "We see the same wait on R-206. Happy to trial it there too.");
await answer("aarti.sinha", purge, "endorse", "Good catch. Nitrogen use is one of our biggest utility costs.");
// Abhishek's request stays open, so the "waiting" state shows.

// Vikram asks Anita to endorse his idea: left open so it shows on Anita's Home.
await askEndorse("vikram.rao", changeover, [U.anita], "You run line 2 on B shift. Does this match what you see?");

// ---------- A review comment (no decision) ----------
try {
  const rahul = await as("rahul.mehta");
  const t = await rahul.get(`/ideas/${purge}/comments`);
  if (!(t.comments ?? []).length) {
    await rahul.post(`/ideas/${purge}/comments`, { body: "Can you attach the purge log for the last three months, so the OE team can see the 45 minutes?" });
    console.log("rahul commented");
  } else console.log("comment exists");
} catch (e) { console.log(`comment skipped: ${e.message.slice(0, 200)}`); }

console.log("done");
