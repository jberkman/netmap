// Makes the pictures in the README, from invented networks. Run: node docs/pictures.cjs (needs Playwright)
const { execFileSync } = require("node:child_process");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const root = path.join(__dirname, "..");
const cases = JSON.parse(
  execFileSync("python3", [path.join(root, "tests", "networks.py")], { maxBuffer: 1 << 30 }),
);
const kinds = { html: "text/html", css: "text/css", js: "text/javascript", woff2: "font/woff2" };
const pictures = [
  {
    file: "arts-centre.png",
    network: "home",
    title: "arts centre",
    width: 1840,
    choose: "oak-server",
  },
  {
    file: "vlan.png",
    network: "home",
    title: "arts centre",
    width: 1840,
    vlan: "36 Sensors",
    choose: "Lantern 5",
    window: true,
  },
  { file: "cottage.png", network: "cottage", title: "cottage", width: 900, choose: "cottage" },
  {
    file: "phone.png",
    network: "home",
    title: "arts centre",
    width: 390,
    choose: "lobby-gateway",
    window: true,
  },
];

async function main() {
  const browser = await chromium.launch();
  for (const { file, network, title, width, vlan, choose, window } of pictures) {
    const page = await browser.newPage({ viewport: { width, height: 844 }, deviceScaleFactor: 2 });
    await page.route("**/*", (route) => {
      const name = new URL(route.request().url()).pathname.slice(1) || "page.html";
      if (name === "map.json") {
        const read = Date.UTC(2026, 11, 30, 12) / 1000;
        return route.fulfill({ json: { title, read, problem: null, map: cases[network] } });
      }
      const contentType = kinds[name.split(".").at(-1)];
      return route.fulfill({
        contentType,
        body: readFileSync(path.join(root, "src/netmap/page", name)),
      });
    });
    await page.goto("http://netmap.invalid/");
    await page.getByRole("button", { name: choose, exact: true }).click();
    if (vlan) await page.getByRole("button", { name: vlan, exact: true }).click();
    await page.mouse.move(0, 0);
    await page.evaluate(() => document.activeElement.blur());
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(200);
    await page.screenshot({ path: path.join(__dirname, file), fullPage: !window });
    await page.close();
  }
  await browser.close();
}
main();
