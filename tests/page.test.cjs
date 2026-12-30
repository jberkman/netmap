// Tests of the page in real browsers. Run: node --test tests/page.test.cjs (needs Playwright)
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { readFileSync } = require("node:fs");
const { createServer } = require("node:http");
const path = require("node:path");
const { after, before, test } = require("node:test");
const { chromium } = require("playwright");

const folder = path.join(__dirname, "..", "src", "netmap", "page");
const cases = JSON.parse(
  execFileSync("python3", [path.join(__dirname, "networks.py"), "12"], { maxBuffer: 1 << 30 }),
);
const kinds = { html: "text/html", css: "text/css", js: "text/javascript", woff2: "font/woff2" };
let answer, browser, server, address;

before(async () => {
  server = createServer((request, response) => {
    if (request.url === "/map.json") {
      if (answer === null) return response.writeHead(500).end();
      return response.end(JSON.stringify(answer));
    }
    const name = request.url === "/" ? "page.html" : request.url.slice(1);
    response.setHeader("Content-Type", kinds[name.split(".").at(-1)] ?? "text/plain");
    response.setHeader("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'");
    try {
      response.end(readFileSync(path.join(folder, path.basename(name))));
    } catch {
      response.writeHead(404).end();
    }
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  address = `http://127.0.0.1:${server.address().port}/`;
  browser = await chromium.launch();
});
after(async () => {
  await browser.close();
  server.close();
});

const shown = (name) => ({ title: "test", read: 1798650000, problem: null, map: cases[name] });
async function open(name, options = {}) {
  answer = typeof name === "string" ? shown(name) : name;
  const page = await browser.newPage({ viewport: { width: 1500, height: 900 }, ...options });
  page.problems = [];
  page.outside = [];
  page.on("console", (message) => message.type() === "error" && page.problems.push(message.text()));
  page.on("pageerror", (error) => page.problems.push(String(error)));
  page.on("dialog", () => page.problems.push("dialog"));
  page.on(
    "request",
    (request) => request.url().startsWith(address) || page.outside.push(request.url()),
  );
  await page.clock.install();
  await page.goto(address);
  await page.waitForFunction(() => document.querySelector("#console .cur"));
  await page.evaluate(() => document.fonts.ready);
  return page;
}
const minute = async (page) => {
  const arrived = page.waitForResponse("**/map.json");
  await page.clock.runFor(60000);
  await arrived;
  await page.waitForTimeout(50);
};
const property = (page, name) => page.locator(`dt:text-is("${name}") + dd`).textContent();
const node = (page, name) => page.getByRole("button", { name, exact: true });

test("no overlap as drawn, in every network", async () => {
  for (const name of Object.keys(cases)) {
    const page = await open(name);
    const result = await page.evaluate(() => {
      const found = [];
      for (const part of document.querySelectorAll(".n text.name, text.l, text.t, .n rect.hit")) {
        const { left, top, right, bottom } = part.getBoundingClientRect();
        found.push([
          left,
          top,
          right,
          bottom,
          part.closest(".n")?.dataset.id ?? "",
          part.textContent,
        ]);
      }
      // Lines of text in one label are apart by design, but their boxes include room above and below.
      const bad = [];
      const slack = 2;
      for (let i = 0; i < found.length; i += 1) {
        for (let j = 0; j < i; j += 1) {
          const [a, b] = [found[i], found[j]];
          if (a[4] && a[4] === b[4]) continue;
          if (
            a[0] + slack < b[2] &&
            b[0] + slack < a[2] &&
            a[1] + slack < b[3] &&
            b[1] + slack < a[3]
          )
            bad.push([a, b]);
        }
      }
      return { bad: bad.slice(0, 3), nodes: document.querySelectorAll(".n").length };
    });
    assert.deepEqual(result.bad, [], name);
    const count = cases[name].items.length;
    assert.ok(result.nodes === count || result.nodes === count + 1, name);
    assert.deepEqual([page.problems, page.outside], [[], []], name);
    await page.close();
  }
});

test("names are text, never markup", async () => {
  const page = await open("edited");
  assert.equal(await page.locator("img, svg script").count(), 0);
  await node(page, "<img src=x onerror=alert(1)>").first().click();
  assert.equal(await property(page, "Name"), "<img src=x onerror=alert(1)>");
  assert.deepEqual(page.problems, []);
  await page.close();
});

test("choosing by mouse, keyboard and touch", async () => {
  const page = await open("home");
  assert.equal(await property(page, "Name"), "lobby-gateway");
  await node(page, "weather-tuner").click();
  assert.equal(await property(page, "Connected to"), "boathouse-switch port 2, GbE");
  assert.equal(await property(page, "VLAN"), "Media (48)");
  assert.equal(await property(page, "Type"), "Box 5");
  await node(page, "library").focus();
  await page.keyboard.press("Enter");
  assert.equal(await property(page, "Connected to"), "oak-server, GbE");
  await node(page, "tower-battery, offline").focus();
  await page.keyboard.press("Space");
  assert.equal(await property(page, "Status"), "offline");
  assert.equal(await page.locator(".n.sel").count(), 1);
  await page.close();
  const phone = await open("home", {
    viewport: { width: 390, height: 800 },
    hasTouch: true,
    isMobile: true,
  });
  await node(phone, "Kiln").tap();
  assert.equal(await property(phone, "Name"), "Kiln");
  assert.equal(
    await phone.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    true,
  );
  await phone.close();
});

test("each VLAN button dims exactly the rest", async () => {
  const page = await open("home");
  for (const vlan of cases.home.vlans) {
    await page.getByRole("button", { name: `${vlan.id} ${vlan.name}`, exact: true }).click();
    const bright = await page
      .locator(".n:not(.dim)")
      .evaluateAll((all) => all.map((each) => each.dataset.id).sort());
    assert.deepEqual(
      bright,
      cases.home.items
        .filter((item) => item.vlan === vlan.id)
        .map((item) => item.id)
        .sort(),
    );
  }
  await page.getByRole("button", { name: "All VLANs" }).click();
  assert.equal(await page.locator(".dim").count(), 0);
  await page.close();
});

test("a refresh keeps the choices, and draws only when something changed", async () => {
  const page = await open("home");
  await page.getByRole("button", { name: "48 Media" }).click();
  await node(page, "weather-tuner").click();
  await page.evaluate(() => {
    document.querySelector(".n").marked = true;
    scrollTo(0, 120);
  });
  const marked = () => page.evaluate(() => document.querySelector(".n").marked === true);
  answer = { ...shown("home"), read: 1798650060 };
  await minute(page);
  assert.equal(await marked(), true);
  const items = cases.home.items.filter((item) => item.name !== "Kiln");
  answer = { ...shown("home"), map: { ...cases.home, items } };
  await minute(page);
  assert.equal(await marked(), false);
  assert.equal(await node(page, "Kiln").count(), 0);
  assert.equal(await property(page, "Name"), "weather-tuner");
  assert.equal(await page.evaluate(() => document.activeElement.dataset.id), "00:bb:00:00:00:09");
  assert.equal(await page.evaluate(() => scrollY), 120);
  assert.equal(await page.locator('.pan [aria-pressed="true"]').textContent(), "48 Media");
  await page.close();
});

test("the map follows the width of the window", async () => {
  const page = await open("home");
  await node(page, "weather-tuner").click();
  const sizes = [];
  for (const width of [375, 390, 768, 1024, 1500, 1900]) {
    await page.setViewportSize({ width, height: 900 });
    await page.clock.runFor(200);
    await page.waitForTimeout(100);
    await page.clock.runFor(200);
    const size = await page.evaluate(() => {
      const frame = document.querySelector(".map");
      return {
        inside: frame.scrollWidth,
        room: frame.clientWidth,
        page: document.documentElement.scrollWidth,
      };
    });
    assert.ok(size.inside <= size.room, `${JSON.stringify(size)} at ${width}`);
    assert.ok(size.page <= width, `${JSON.stringify(size)} at ${width}`);
    sizes.push(await page.locator("#map").getAttribute("height"));
    assert.equal(await property(page, "Name"), "weather-tuner");
    assert.equal(await page.locator(".n.sel").count(), 1);
  }
  assert.ok(Number(sizes[0]) > Number(sizes.at(-1)));
  await page.close();
});

test("problems keep the last map and say so", async () => {
  const page = await open({ title: "test", read: null, problem: "cannot reach it", map: null });
  assert.match(
    await page.locator("#console").textContent(),
    /Problem: cannot reach it\nThere is no map yet/,
  );
  answer = shown("home");
  await minute(page);
  assert.equal(await page.locator(".n").count(), 57);
  answer = { ...shown("home"), problem: "the gateway answered 500" };
  await minute(page);
  assert.match(await page.locator("#console").textContent(), /answered 500\nThis map is from/);
  answer = null;
  await minute(page);
  assert.match(await page.locator("#console").textContent(), /netmap itself does not answer/);
  assert.equal(await page.locator(".n").count(), 57);
  answer = shown("home");
  await minute(page);
  assert.doesNotMatch(await page.locator("#console").textContent(), /Problem/);
  await page.close();
});
