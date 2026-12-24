// Looks at a started application and reports facts. run_app.py decides what they mean.
//   node check.mjs '{"kind":"web","port":3000,"open":"/","wait":120}'
//   kind: web (browser), api (one request) or extension (load /extension into the browser)
import { writeFileSync, readFileSync } from "node:fs";
import { chromium } from "playwright";

const args = JSON.parse(process.argv[2]);
const save = (facts) => writeFileSync("/out/check.json", JSON.stringify(facts));
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
const [method, path] = (args.open ?? "/").includes(" ") ? args.open.split(" ") : ["GET", args.open ?? "/"];
// Servers may listen on IPv4, on IPv6 or on one of them only.
const origins = [`http://localhost:${args.port}`, `http://127.0.0.1:${args.port}`, `http://[::1]:${args.port}`];

async function firstAnswer() {
  let last = "no answer";
  const end = Date.now() + args.wait * 1000;
  while (Date.now() < end) {
    for (const origin of origins) {
      try {
        const response = await fetch(origin + path, {
          method, redirect: "manual", signal: AbortSignal.timeout(20000),
          headers: args.body ? { "content-type": "application/json", accept: "*/*" } : { accept: "*/*" },
          body: args.body && method !== "GET" ? args.body : undefined,
        });
        const text = (await response.text()).slice(0, 2000);
        // Servers often answer 502 or 503 while they are still starting.
        if (![502, 503, 504].includes(response.status)) {
          return { origin, status: response.status, type: response.headers.get("content-type"), text };
        }
        last = `HTTP ${response.status}`;
      } catch (error) {
        last = String(error.cause?.code ?? error.name);
      }
    }
    await sleep(1000);
  }
  return { error: last };
}

async function look(page, facts) {
  facts.title = (await page.title()).slice(0, 200);
  facts.text = await page.evaluate(() => (document.body?.innerText ?? "").slice(0, 3000));
  facts.elements = await page.evaluate(() => [...document.querySelectorAll("canvas,img,svg,input,button,a,video")]
    .filter((item) => { const box = item.getBoundingClientRect(); return box.width > 0 && box.height > 0; }).length);
  await page.screenshot({ path: "/out/screenshot.jpg", type: "jpeg", quality: 70 });
}

if (args.kind === "extension") {
  const manifest = JSON.parse(readFileSync("/extension/manifest.json", "utf8").replace(/^\uFEFF/, ""));
  const facts = { manifest_version: manifest.manifest_version, errors: [] };
  const context = await chromium.launchPersistentContext("/tmp/profile", {
    channel: "chromium", viewport: { width: 1000, height: 700 },
    args: ["--no-sandbox", "--disable-extensions-except=/extension", "--load-extension=/extension"],
  });
  const page = await context.newPage();
  await page.goto("chrome://extensions");
  await sleep(3000);
  const items = await page.evaluate(async () =>
    (await chrome.developerPrivate.getExtensionsInfo({ includeDisabled: true }))
      .map(({ id, name, state, manifestErrors, runtimeErrors }) => ({ id, name, state,
        errors: [...manifestErrors, ...runtimeErrors].filter((item) => item.severity !== "WARN").map((item) => item.message ?? String(item.error)) })));
  facts.loaded = items.length === 1 && items[0].state === "ENABLED";
  if (facts.loaded) {
    facts.errors = items[0].errors.slice(0, 5).map((text) => String(text).slice(0, 300));
    const popup = manifest.action?.default_popup ?? manifest.browser_action?.default_popup ?? manifest.options_page ??
      manifest.options_ui?.page ?? manifest.chrome_url_overrides?.newtab ?? manifest.side_panel?.default_path;
    if (popup) {
      facts.page = popup;
      page.on("pageerror", (error) => facts.errors.push(String(error.message).slice(0, 300)));
      await page.goto(`chrome-extension://${items[0].id}/${popup.replace(/^\.?\//, "")}`);
      await sleep(3000);
      await look(page, facts);
    }
  }
  save(facts);
  await context.close();
} else {
  const facts = await firstAnswer();
  if (args.kind === "web" && facts.origin) {
    Object.assign(facts, { page_errors: [], blocked_hosts: [], failed_local: [] });
    const browser = await chromium.launch({ args: ["--no-sandbox"] });
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    page.on("pageerror", (error) => { if (facts.page_errors.length < 5) facts.page_errors.push(String(error.message).slice(0, 300)); });
    page.on("requestfailed", (request) => {
      const url = new URL(request.url());
      const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
      const list = local ? facts.failed_local : facts.blocked_hosts;
      const value = local ? url.pathname.slice(0, 150) : url.hostname;
      if (!list.includes(value) && list.length < 10) list.push(value);
    });
    try {
      // External files can never load here, and waiting for them would only cost time.
      const response = await page.goto(facts.origin + path, { waitUntil: "domcontentloaded", timeout: 90000 });
      await page.waitForLoadState("load", { timeout: 30000 }).catch(() => {});
      await sleep(args.settle ?? 4000);
      facts.status = response?.status() ?? facts.status;
      facts.url = page.url();
      await look(page, facts);
    } catch (error) {
      facts.error = String(error.message).slice(0, 300);
    }
    await browser.close();
  }
  save(facts);
}
