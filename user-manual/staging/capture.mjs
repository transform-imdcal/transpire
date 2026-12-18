// Capture current Contributor screens from the LOCAL app as the seeded test Contributor.
// Saves full-page PNGs (1600 px wide CSS, 2x) plus an inventory of headings, controls and their boxes.
// Usage: node capture.mjs <outDir> [only-name ...]
import { mkdirSync, writeFileSync, readFileSync, existsSync } from "node:fs";
import { launch } from "../../promo-video/scripts/howto-cdp.mjs";
import { signIn, TENANT } from "./client.mjs";

const OUT = process.argv[2] ?? "../shots";
const ONLY = process.argv.slice(3);
mkdirSync(OUT, { recursive: true });
const APP = `http://localhost:3000/t/${TENANT}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const manifestFile = OUT + "/manifest.json";
const manifest = existsSync(manifestFile) ? JSON.parse(readFileSync(manifestFile, "utf8")) : {};
const manifest0 = manifest;

// Sign in through the API, then hand the session cookies to the capture browser.
const api = await signIn("anita.desai");
const home = await api.get("/ideas/home-summary");
const session = await api.get("/auth/session").catch(() => null);
const byTitle = (t) => home.ideas.find((i) => i.title.startsWith(t))?.id;
const bank = await api.get("/ideas");
const bankId = (t) => bank.find((i) => i.title.startsWith(t))?.id;
const IDS = {
  purge: byTitle("Cut nitrogen"), methanol: byTitle("Recover methanol"), draft: byTitle("Colour-coded"),
  rejected: byTitle("Improve Vidicon"), delivery: byTitle("Material Utilisation"),
  project: home.ideas.find((i) => i.project_id)?.project_id,
  vikram: bankId("Quick changeover"),
  me: session?.user?.id,
};
console.log(IDS);

const page = await launch({ width: 1600, height: 900, scale: 2, profile: OUT + "-profile" });
await page.send("Network.enable");
await page.send("Network.clearBrowserCookies");
const signedOut = [["sign-in", "/sign-in"], ["forgot-password", "/forgot-password"]];
for (const [n, p] of signedOut) if (!ONLY.length || ONLY.includes(n)) {
  await page.goto(APP + p); await sleep(2000); await tidy();
  manifest0[n] = await inventory(); await page.shot(`${OUT}/${n}.png`); console.log("shot", n);
}
for (const [name, value] of api.cookies()) {
  await page.send("Network.setCookie", { name, value, domain: "localhost", path: "/" });
}

async function tidy() {
  await page.eval(`(() => {
    if (!document.getElementById("cap-style")) {
      const s = document.createElement("style"); s.id = "cap-style";
      s.textContent = "nextjs-portal{display:none!important} *{caret-color:transparent!important} *{animation-duration:0s!important;transition:none!important}";
      document.head.appendChild(s);
    }
    document.querySelectorAll("video").forEach((v) => { try { v.pause(); v.currentTime = 1.5; } catch {} });
    // Real people must never appear in the manual: show the seeded test MD instead.
    const swaps = [[/Krishna(kumar)? Parmar/g, "Rajesh Malhotra"], [/[\\w.+-]+@dishmangroup\\.com/gi, "rajesh.malhotra@transpire.example.com"], [/\\bKP\\b/g, "RM"]];
    const fix = (n) => { let t = n.nodeValue; for (const [a, b] of swaps) t = t.replace(a, b); if (t !== n.nodeValue) n.nodeValue = t; };
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n; while ((n = walk.nextNode())) fix(n);
    if (!window.__capObs) { window.__capObs = new MutationObserver((ms) => { for (const m of ms) { if (m.type === "characterData") fix(m.target); for (const a of m.addedNodes || []) { if (a.nodeType === 3) fix(a); else if (a.nodeType === 1) { const w = document.createTreeWalker(a, NodeFilter.SHOW_TEXT); let x; while ((x = w.nextNode())) fix(x); } } } }); window.__capObs.observe(document.body, { subtree: true, childList: true, characterData: true }); }
  })()`);
}

/** Inventory of visible headings and controls, with document-coordinate boxes. */
async function inventory() {
  return page.eval(`(() => {
    const vis = (el) => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el); return r.width > 2 && r.height > 2 && cs.visibility !== "hidden" && cs.display !== "none"; };
    const box = (el) => { const r = el.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y + scrollY), Math.round(r.width), Math.round(r.height)]; };
    const txt = (el) => (el.getAttribute("aria-label") || el.innerText || el.value || "").replace(/\\s+/g, " ").trim().slice(0, 90);
    const pick = (sel, kind) => [...document.querySelectorAll(sel)].filter(vis).map((el) => ({ kind, text: txt(el), box: box(el) })).filter((x) => x.text);
    return {
      url: location.pathname + location.search, height: document.documentElement.scrollHeight,
      items: [
        ...pick("h1,h2,h3", "heading"),
        ...pick("main button, header button, aside button, [role=dialog] button, [role=menuitem], [role=menu] a, [role=menu] button", "button"),...pick("[class*=status], [class*=badge], [class*=chip]", "chip"),
        ...pick("main a[href], header a[href]", "link"),
        ...pick("nav a[href], aside a[href]", "nav"),
        ...pick("[role=tab]", "tab"),
        ...pick("label", "label"),
        ...pick("main input:not([type=hidden]), main select, main textarea", "field"),
      ],
    };
  })()`);
}


async function cap(name, path, { before, after, full = true, wait = 2500 } = {}) {
  if (ONLY.length && !ONLY.includes(name)) return;
  try {
    if (path) await page.goto(APP + path);
    await sleep(wait);
    await tidy();
    if (before) { await before(); await sleep(900); await tidy(); }
    await page.eval("scrollTo(0,0)");
    await sleep(300);
    let inv = await inventory();
    if (full && inv.height > 900) {
      await page.send("Emulation.setDeviceMetricsOverride", { width: 1600, height: inv.height, deviceScaleFactor: 2, mobile: false });
      await sleep(700); await tidy();
      inv = await inventory();
      await page.shot(`${OUT}/${name}.png`);
      await page.send("Emulation.setDeviceMetricsOverride", { width: 1600, height: 900, deviceScaleFactor: 2, mobile: false });
      await sleep(300);
    } else await page.shot(`${OUT}/${name}.png`);
    manifest[name] = inv;
    writeFileSync(manifestFile, JSON.stringify(manifest, null, 1));
    console.log("shot", name, inv.url, inv.height);
    if (after) await after();
  } catch (e) { console.log("FAIL", name, e.message.slice(0, 200)); }
}

// ---- Getting started (signed out screens use a fresh tab without cookies later) ----
await cap("home", "/home");
await cap("home-usermenu", "/home", { full: false, before: () => page.clickText("aside button, header button", "Anita") });
await cap("idea-bank", "/ideas");
await cap("idea-bank-filter", "/ideas", { full: false, before: async () => { await page.click("input[type=search], main input"); await page.type("changeover"); } });
await cap("idea-mine-approval", `/ideas/${IDS.purge}`);
await cap("idea-mine-project", `/ideas/${IDS.methanol}`);
await cap("idea-rejected", `/ideas/${IDS.rejected}`);
await cap("idea-in-delivery", `/ideas/${IDS.delivery}`);
await cap("idea-colleague", `/ideas/${IDS.vikram}`);
await cap("submit-tour", "/ideas/new/v2", { full: false });
await cap("submit-step1", null, { wait: 300, before: () => page.clickText("button", "Skip tour").catch(() => {}) });
await cap("submit-howto-menu", "/ideas/new/v2", { full: false, before: () => page.clickText("button", "How to submit") });
await cap("submit-step3", `/ideas/new/v2?resume=${IDS.draft}`);
await cap("submit-step4", null, { wait: 2500, before: () => page.clickText("footer button", "Continue to") });
await cap("submit-step3b", null, { wait: 1500, before: () => page.clickText("footer button", "Back to") });
await cap("submit-step2", null, { wait: 1500, before: () => page.clickText("footer button", "Back to") });
await cap("inbox", "/notifications");
await cap("charters", "/charters");
await cap("projects", "/projects");
await cap("project", `/projects/${IDS.project}`);
await cap("project-charter", `/projects/${IDS.project}/charter`);
await cap("leaderboard", "/leaderboard");
await cap("profile", "/profile");
await cap("person", `/people/${IDS.me}`);
await cap("learn", "/learn");
await cap("learn-guide", "/learn/submit-an-idea");

await page.close();
console.log("done");
