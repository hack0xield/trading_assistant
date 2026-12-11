// Renders the artboards listed in design/canvas/canvas.json to design/screens/<name>.png.
// Run: npm run design:screens [-- --all] (needs network for Google Fonts).
// Chromium's text raster is not byte-stable between runs, so an artboard is rendered again only
// when its inputs change (its source, the sources it imports, its frame size, the shim), as
// recorded in screens/sources.json. --all renders every artboard.
import { createHash } from "node:crypto";
import { existsSync } from "node:fs";
import { mkdir, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { dirname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const here = dirname(fileURLToPath(import.meta.url));
const canvasDir = join(here, "canvas");
const outDir = join(here, "screens");
const hashFile = join(outDir, "sources.json");
const origin = "http://design.local";
const host = `<!doctype html><html><head><meta charset="utf-8"><script src="/__shim.js"></script></head><body><div id="root"></div></body></html>`;
const all = process.argv.includes("--all");

const index = JSON.parse(await readFile(join(canvasDir, "canvas.json"), "utf8"));
const shim = await readFile(join(here, "dc-shim.js"), "utf8");
await mkdir(outDir, { recursive: true });
const oldHashes = existsSync(hashFile) ? JSON.parse(await readFile(hashFile, "utf8")) : {};

async function inputsHash(file) {
  const h = createHash("sha256").update(shim);
  const seen = new Set();
  const visit = async (f) => {
    if (seen.has(f)) return;
    seen.add(f);
    const src = await readFile(join(canvasDir, f), "utf8");
    h.update(f).update(src);
    for (const m of src.matchAll(/<dc-import\s+name="([^"]+)"/g)) await visit(`${m[1]}.dc.html`);
  };
  await visit(file);
  const { w, h: height } = index.boards[file];
  return h.update(`${w}x${height}`).digest("hex");
}

const names = new Set(index.order.map((f) => f.replace(/\.dc\.html$/, "")));
for (const f of await readdir(outDir)) {
  if (f.endsWith(".png") && !names.has(f.slice(0, -4))) {
    await rm(join(outDir, f));
    console.log(`gone ${f.slice(0, -4)}`);
  }
}

// Flags that make text and raster output as repeatable as Chromium allows.
const browser = await chromium.launch({
  args: [
    "--font-render-hinting=none",
    "--disable-lcd-text",
    "--disable-gpu-rasterization",
    "--disable-partial-raster",
    "--disable-skia-runtime-opts",
    "--force-color-profile=srgb",
  ],
});
const hashes = {};
let failed = 0;
for (const file of index.order) {
  const board = index.boards[file];
  const name = file.replace(/\.dc\.html$/, "");
  const png = join(outDir, `${name}.png`);
  const hash = await inputsHash(file);
  if (!all && oldHashes[name] === hash && existsSync(png)) {
    hashes[name] = hash;
    continue;
  }
  const page = await browser.newPage({ viewport: { width: board.w, height: board.h } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route(`${origin}/**`, async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/__host.html") return route.fulfill({ body: host, contentType: "text/html" });
    if (path === "/__shim.js") return route.fulfill({ body: shim, contentType: "text/javascript" });
    const target = normalize(join(canvasDir, decodeURIComponent(path)));
    if (!target.startsWith(canvasDir)) return route.fulfill({ status: 404 });
    return route.fulfill({ path: target, contentType: "text/html" });
  });
  await page.goto(`${origin}/__host.html`);
  try {
    await page.evaluate((f) => window.renderArtboard(f), file);
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: png, fullPage: true });
    hashes[name] = hash;
    const note = errors.length ? `  (page errors: ${errors.join("; ")})` : "";
    console.log(`new  ${name}  ${board.title ?? ""}${note}`);
  } catch (e) {
    failed += 1;
    console.error(`FAIL ${file}: ${e.message}`);
  }
  await page.close();
}
await browser.close();
await writeFile(hashFile, `${JSON.stringify(hashes, null, 2)}\n`);
console.log(`${Object.keys(hashes).length} of ${index.order.length} artboards up to date`);
process.exit(failed ? 1 : 0);
