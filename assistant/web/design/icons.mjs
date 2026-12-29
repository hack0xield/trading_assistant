// Renders public/icons/icon.svg to the app's PNG icons (`A3-push` D-1). Run once after the SVG
// changes: node design/icons.mjs
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const icons = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "icons");
const svg = await readFile(join(icons, "icon.svg"), "utf8");
const browser = await chromium.launch();
// 180 is iPhone's Home Screen icon, 192 and 512 the manifest's.
for (const size of [180, 192, 512]) {
  const page = await browser.newPage({ viewport: { width: size, height: size } });
  await page.setContent(
    `<style>body { margin: 0 } svg { display: block; width: ${size}px; height: ${size}px }</style>${svg}`,
  );
  await page.screenshot({ path: join(icons, `icon-${size}.png`) });
  await page.close();
  console.log(`icon-${size}.png`);
}
await browser.close();
