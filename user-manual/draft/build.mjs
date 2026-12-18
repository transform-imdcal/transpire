// Build the draft manual page from content.mjs + captured screens (../shots).
// Usage: node build.mjs   → index.html + img/*.jpg
import { readFileSync, writeFileSync, mkdirSync, existsSync, copyFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { META, CONTENTS, SECTIONS } from "./content.mjs";

const SHOTS = "../shots";
const manifest = JSON.parse(readFileSync(`${SHOTS}/manifest.json`, "utf8"));
mkdirSync("img", { recursive: true });
for (const f of ["dishman.png", "cgam.jpg", "transpire.png"]) copyFileSync(`../covers/img/${f}`, `img/${f}`);

const used = new Set();
const missing = [];
function find(shot, match) {
  if (Array.isArray(match)) return { box: match };
  const [kind, text] = match.includes(":") && /^(heading|button|link|nav|tab|label|field|chip):/.test(match) ? match.split(/:(.*)/s) : [null, match];
  const items = manifest[shot]?.items ?? [];
  return items.find((i) => (!kind || i.kind === kind) && i.text.startsWith(text)) ?? items.find((i) => (!kind || i.kind === kind) && i.text.includes(text));
}

let figNo = {};
function figure(b, secId) {
  const m = manifest[b.fig];
  if (!m) { missing.push(`${secId}: no screen ${b.fig}`); return `<p class="miss">Screen “${b.fig}” not captured yet.</p>`; }
  used.add(b.fig);
  const H = m.height;
  const marks = (b.marks ?? []).map(([match, label]) => {
    const it = find(b.fig, match);
    if (!it) missing.push(`${secId} ${b.fig}: “${match}”`);
    return { label, box: it?.box };
  });
  const boxes = marks.filter((x) => x.box).map((x) => x.box);
  let [y0, y1] = b.crop ?? (boxes.length ? [Math.min(...boxes.map((x) => x[1])) - 90, Math.max(...boxes.map((x) => x[1] + x[3])) + 90] : [0, Math.min(H, 1100)]);
  y0 = Math.max(0, y0); y1 = Math.min(H, y1);
  const h = y1 - y0;
  const n = (figNo[secId.split(".")[0]] = (figNo[secId.split(".")[0]] ?? 0) + 1);
  const label = `Figure ${secId.split(".")[0]}.${n}`;
  let k = 0;
  const mk = marks.map((x) => {
    if (!x.box) return "";
    k++;
    const [bx, by, bw, bh] = x.box;
    return `<div class="mk" style="left:${bx / 16}%;top:${(by - y0) / h * 100}%;width:${bw / 16}%;height:${bh / h * 100}%"><i>${k}</i></div>`;
  }).join("");
  let j = 0;
  const legend = marks.filter((x) => x.box).map((x) => `<li><b>${++j}</b><span>${x.label}</span></li>`).join("");
  return `<figure><div class="shot" style="aspect-ratio:1600/${h};--h:${h}"><img src="img/${b.fig}.jpg" alt="" style="top:${-y0 / h * 100}%">${mk}</div>
<figcaption><b>${label}</b> ${b.cap}</figcaption>${legend ? `<ol class="legend">${legend}</ol>` : ""}</figure>`;
}

function block(b, secId) {
  if (b.p) return `<p>${b.p}</p>`;
  if (b.fig) return figure(b, secId);
  if (b.tip) return `<p class="tip"><b>Tip.</b> ${b.tip}</p>`;
  if (b.note) return `<p class="note"><b>Note.</b> ${b.note}</p>`;
  if (b.steps) return `<ol class="steps">${b.steps.map((s) => `<li>${s}</li>`).join("")}</ol>`;
  if (b.table) { const [hd, ...rows] = b.table; return `<div class="scroll"><table class="stack"><thead><tr>${hd.map((c) => `<th>${c}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`; }
  return "";
}

const written = new Set(SECTIONS.map((s) => s.id));
const toc = CONTENTS.map(([n, t, subs]) => `<li><div class="ch"><span>${n}</span>${t}</div><ol>${subs.map(([id, st]) => written.has(id) ? `<li><a href="#s${id.replace(".", "-")}"><span>${id}</span>${st}</a></li>` : `<li class="todo"><span>${id}</span>${st}<em>to write</em></li>`).join("")}</ol></li>`).join("");

let body = "";
for (const [n, t] of CONTENTS) {
  const secs = SECTIONS.filter((s) => s.id.split(".")[0] === n);
  if (!secs.length) continue;
  body += `<section class="chapter" id="c${n}"><div class="chead"><span>${n}</span><h2>${t}</h2></div>`;
  for (const s of secs) body += `<article class="sec" id="s${s.id.replace(".", "-")}"><h3><span>${s.id}</span>${s.h}</h3>${s.blocks.map((b) => block(b, s.id)).join("\n")}</article>`;
  body += `</section>`;
}

for (const f of used) {
  const out = `img/${f}.jpg`;
  execFileSync("sips", ["-s", "format", "jpeg", "-s", "formatOptions", "78", "--resampleWidth", "1600", `${SHOTS}/${f}.png`, "--out", out], { stdio: "ignore" });
}

const tpl = readFileSync("template.html", "utf8");
const html = tpl
  .replaceAll("{{TITLE}}", META.title).replaceAll("{{EDITION}}", META.edition).replaceAll("{{SUB}}", META.sub).replaceAll("{{VERSION}}", META.version)
  .replace("{{TOC}}", toc).replace("{{BODY}}", body)
  .replace("{{CHAPNAV}}", CONTENTS.filter(([n]) => SECTIONS.some((s) => s.id.startsWith(n + "."))).map(([n, t]) => `<a href="#c${n}">${n} ${t}</a>`).join(""));
writeFileSync("index.html", html);
console.log("built. screens used:", [...used].join(", "));
if (missing.length) console.log("MISSING:\n" + missing.join("\n"));
