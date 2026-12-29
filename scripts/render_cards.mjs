// Render share cards (docs/card.html) to 1080×1350 PNGs.
//
//   node scripts/render_cards.mjs out/ "a=Jannik Sinner&ca=Italy&g=M" \
//     "a=Jannik Sinner&ca=Italy&b=Carlos Alcaraz&cb=Spain&g=M&ev=Australian Open 2027"
//
// Each argument after the output folder is one card's query string (see card.html). Needs
// Playwright (`npm i -D playwright`) and a built docs/data/ (`match-charting-project site
// build-brackets`, or just insights.duckdb copied into docs/data/).
//
// --wasm-dir=<node_modules/@duckdb/duckdb-wasm> serves DuckDB-WASM from a local install
// instead of the CDN, for machines that can't reach jsDelivr. It also needs `npm i -D
// esbuild` to bundle the module the page imports.
import { createServer } from "node:http";
import { mkdirSync, readFileSync } from "node:fs";
import { extname, join, resolve } from "node:path";
import { chromium } from "playwright";

const DOCS = resolve(new URL("../docs/", import.meta.url).pathname);
const TYPES = {
  ".html": "text/html", ".js": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".svg": "image/svg+xml",
};

const args = process.argv.slice(2);
const wasmDir = args.find((a) => a.startsWith("--wasm-dir="))?.slice(11);
const [outDir, ...cards] = args.filter((a) => !a.startsWith("--"));
if (!outDir || !cards.length) {
  console.error("usage: render_cards.mjs <out-dir> <query> [<query> ...]");
  process.exit(2);
}
mkdirSync(outDir, { recursive: true });

const server = createServer((req, res) => {
  let p = decodeURIComponent(req.url.split("?")[0]);
  if (p.endsWith("/")) p += "index.html";
  const file = join(DOCS, p);
  if (!file.startsWith(DOCS)) { res.writeHead(403); return res.end(); }
  try {
    const body = readFileSync(file);
    res.writeHead(200, { "content-type": TYPES[extname(file)] || "application/octet-stream" });
    res.end(body);
  } catch { res.writeHead(404); res.end(); }
}).listen(0);
const base = `http://localhost:${server.address().port}`;

const browser = await chromium.launch();
// 600×750 CSS px at 1.8× is 1080×1350.
const ctx = await browser.newContext({ viewport: { width: 600, height: 750 }, deviceScaleFactor: 1.8 });
if (wasmDir) {
  const { buildSync } = await import("esbuild");
  const esm = buildSync({
    stdin: { contents: `export * from "${join(resolve(wasmDir), "dist/duckdb-browser.mjs")}";`, resolveDir: process.cwd() },
    bundle: true, format: "esm", write: false,
  }).outputFiles[0].contents;
  await ctx.route(/cdn\.jsdelivr\.net\/npm\/@duckdb\/duckdb-wasm/, (route) => {
    const url = route.request().url();
    const cors = { "access-control-allow-origin": "*" };
    if (url.endsWith("+esm")) return route.fulfill({ body: Buffer.from(esm), contentType: "text/javascript", headers: cors });
    const f = join(resolve(wasmDir), "dist", url.split("/dist/")[1]);
    return route.fulfill({ body: readFileSync(f), contentType: f.endsWith(".wasm") ? "application/wasm" : "text/javascript", headers: cors });
  });
}

let failed = 0;
for (const q of cards) {
  const params = new URLSearchParams(q);
  const slug = [params.get("a"), params.get("b")].filter(Boolean).join(" vs ")
    .toLowerCase().normalize("NFD").replace(/[^\w]+/g, "-").replace(/^-|-$/g, "");
  const page = await ctx.newPage();
  page.on("pageerror", (e) => console.error(`${slug}: ${e.message}`));
  await page.goto(`${base}/card.html?${params}`);
  await page.waitForFunction(() => document.documentElement.dataset.cardReady, null, { timeout: 60000 });
  if (await page.evaluate(() => document.documentElement.dataset.cardReady) !== "1") {
    console.error(`${slug}: card failed to build`);
    failed++;
  } else {
    // Content that runs past the frame is cut off silently, so say so.
    const over = await page.evaluate(() => {
      const b = document.querySelector(".scbody");
      return b.scrollHeight - b.clientHeight;
    });
    if (over > 1) console.warn(`${slug}: ${over}px of content runs past the card`);
    const out = join(outDir, `${slug}.png`);
    await page.locator("#card").screenshot({ path: out });
    console.log(out);
  }
  await page.close();
}
await browser.close();
server.close();
process.exit(failed ? 1 : 0);
