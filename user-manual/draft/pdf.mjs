// Render the draft manual (index.html) to an A4 PDF with headless Chrome.
// Usage: node pdf.mjs [out.pdf]
import { writeFileSync } from "node:fs";
import path from "node:path";
import { launch } from "../../promo-video/scripts/howto-cdp.mjs";
import { META } from "./content.mjs";

const out = process.argv[2] ?? "TRANSPIRE-Contributor-Manual-draft.pdf";
const file = "file://" + path.resolve("index.html");
const page = await launch({ width: 1200, height: 900, scale: 1 });
await page.send("Emulation.setEmulatedMedia", { media: "print", features: [{ name: "prefers-color-scheme", value: "light" }] });
await page.goto(file);
await page.eval(`Promise.all([...document.images].map(i => i.complete ? 0 : new Promise(r => { i.onload = i.onerror = r; })))`);
await new Promise((r) => setTimeout(r, 800));
async function render(hide, footer) {
  await page.eval(`document.querySelector('.coverband').style.display=${hide==='cover'?"'none'":"''"}; document.querySelector('main').style.display=${hide==='main'?"'none'":"''"}; 1`);
  const { data } = await page.send("Page.printToPDF", { printBackground: true, preferCSSPageSize: true, displayHeaderFooter: footer, headerTemplate: "<span></span>", footerTemplate: foot });
  return Buffer.from(data, "base64");
}
const foot = `<div style="font:8px Aptos,'Segoe UI',sans-serif;color:#667382;width:100%;padding:0 15mm;display:flex;justify-content:space-between"><span>TRANSPIRE Contributor Guide · ${META.version}</span><span class="pageNumber"></span></div>`;
writeFileSync(out + ".cover.pdf", await render("main", false));
writeFileSync(out + ".body.pdf", await render("cover", true));

await page.close();
console.log("wrote", out);
