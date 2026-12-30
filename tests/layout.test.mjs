// Tests of the arrangement, without a browser. Run: node --test tests/layout.test.mjs
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { arrange, labelLines, labelWidth } from "../src/netmap/page/layout.js";

const script = fileURLToPath(new URL("networks.py", import.meta.url));
const cases = JSON.parse(execFileSync("python3", [script, "300"], { maxBuffer: 1 << 30 }));
const overlap = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];

/** The places of icons, labels and texts. */
function places(plan) {
  const found = [];
  for (const { id, x, y, lines } of plan.nodes) {
    const half = Math.max(0, ...lines.map(labelWidth)) / 2 + 3;
    found.push([x - 32, y - 20, x + 32, y + 18, `${id} icon`]);
    found.push([x - half, y + 19, x + half, y + 22 + lines.length * 15, `${id} label`]);
  }
  for (const { x, y, text } of plan.texts)
    found.push([x, y - 12, x + [...text].length * 6.7, y + 3, text]);
  return found;
}

test("every item once, nothing overlaps, everything inside, any order", () => {
  const widths = [2000, 340, 1400, 700, 1000];
  const tried = Object.entries(cases).flatMap(([name, { items }], index) =>
    (name.startsWith("random") ? [widths[index % widths.length]] : widths).map((width) => [
      `${name} at ${width}`,
      items,
      width,
    ]),
  );
  for (const [name, items, width] of tried) {
    const plan = arrange(items, width);
    const ids = plan.nodes.map((node) => node.id).filter((id) => id !== "internet");
    assert.deepEqual(ids.toSorted(), items.map((item) => item.id).toSorted(), name);
    const all = places(plan);
    for (let i = 0; i < all.length; i += 1) {
      const [left, top, right, bottom] = all[i];
      assert.ok(
        left >= 0 && top >= 0 && right <= plan.width && bottom <= plan.height,
        `${name}: ${all[i]} outside`,
      );
      for (let j = 0; j < i; j += 1)
        assert.ok(!overlap(all[i], all[j]), `${name}: ${all[i]} and ${all[j]}`);
    }
    const boxes = plan.boxes.map((box) => [
      box.x,
      box.y,
      box.x + box.width,
      box.y + box.height,
      box.title,
    ]);
    boxes.forEach((box, i) => {
      for (const other of boxes.slice(0, i))
        assert.ok(!overlap(box, other), `${name}: boxes ${box} and ${other}`);
      for (const place of all) {
        const inside =
          place[0] >= box[0] && place[2] <= box[2] && place[1] >= box[1] + 20 && place[3] <= box[3];
        assert.ok(inside || !overlap(box, place), `${name}: ${place} crosses box ${box}`);
      }
    });
    for (const { x, y, width: wide, height } of plan.bars) {
      const bar = [x, y, x + wide, y + height];
      for (const place of all) assert.ok(!overlap(bar, place), `${name}: ${place} under a bar`);
      for (const box of boxes) assert.ok(!overlap(bar, box), `${name}: ${box} under a bar`);
    }
    // A line may touch only what it ends at.
    for (const { points } of plan.lines) {
      for (let i = 1; i < points.length; i += 1) {
        const [[x1, y1], [x2, y2]] = [points[i - 1], points[i]];
        assert.ok(x1 === x2 || y1 === y2, `${name}: slanted line`);
        const line = [
          Math.min(x1, x2),
          Math.min(y1, y2),
          Math.max(x1, x2) + 0.1,
          Math.max(y1, y2) + 0.1,
        ];
        for (const box of boxes)
          assert.ok(
            !overlap(line, box) || Math.abs(line[3] - box[1]) < 1,
            `${name}: line ${line} in ${box}`,
          );
        for (const place of all) {
          if (!overlap(line, place)) continue;
          const [px1, py1, px2, py2] = place;
          const ends = [
            [x1, y1],
            [x2, y2],
          ].some(([x, y]) => x > px1 - 1 && x < px2 + 1 && y > py1 - 1 && y < py2 + 1);
          assert.ok(ends, `${name}: line ${line} crosses ${place}`);
        }
      }
    }
    assert.deepEqual(arrange([...items].reverse(), width), plan, `${name}: order matters`);
  }
});

test("what cannot be reached is in the box called not placed", () => {
  const { items } = cases.edited;
  const plan = arrange(items);
  const box = plan.boxes.find(({ title }) => title === "not placed");
  const inside = plan.nodes.filter(({ x, y }) => x > box.x && x < box.x + box.width && y > box.y);
  const names = inside.map(({ id }) => items.find((item) => item.id === id).name).toSorted();
  assert.deepEqual(names, ["boathouse-ap", "boathouse-switch", "lost", "weather-tuner"]);
  assert.equal(
    arrange(cases.home.items).boxes.some(({ title }) => title === "not placed"),
    false,
  );
});

test("modems are between the internet and the gateway", () => {
  for (const name of ["home", "one modem", "three modems"]) {
    for (const width of [340, 1400]) {
      const { items } = cases[name];
      const plan = arrange(items, width);
      const place = (kind) =>
        plan.nodes.filter(({ id }) => items.find((item) => item.id === id)?.kind === kind);
      const [gateway] = place("gateway");
      const cloud = plan.nodes.find(({ id }) => id === "internet");
      for (const modem of place("modem")) {
        assert.ok(modem.x < gateway.x && cloud.x <= modem.x, `${name} at ${width}`);
      }
      assert.ok(!plan.boxes.some(({ title }) => title === "not placed"));
    }
  }
  const cloud = arrange(cases.home.items).nodes.find(({ id }) => id === "internet");
  assert.deepEqual(cloud.lines, ["Paper Kite", "Cable"]);
});

test("labels", () => {
  const lines = (name, ip = "") => labelLines({ name, ip });
  assert.deepEqual(lines("guest-library-reading-lamp", "10.0.0.1"), [
    "guest-",
    "library-",
    "reading-lamp",
    "10.0.0.1",
  ]);
  assert.deepEqual(lines("x".repeat(40)), ["x".repeat(12), "x".repeat(12), "x".repeat(11) + "…"]);
  assert.deepEqual(lines("aa bbbbbbbbbbbb c dddddddddddd"), ["aa", "bbbbbbbbbbbb", "c…"]);
  for (const line of lines("😀".repeat(50), "fe80:1234:5678:9abc:def0::1"))
    assert.ok(labelWidth(line) <= 86);
});

test("the invented home fits every window from a phone to a large screen", () => {
  let last = 0;
  for (let width = 340; width <= 3000; width += 20) {
    const plan = arrange(cases.home.items, width);
    assert.ok(plan.width <= width, `${plan.width} in ${width}`);
    last = plan.height;
  }
  assert.ok(last < arrange(cases.home.items, 340).height);
});

test("the largest map is arranged quickly", () => {
  for (const width of [340, 900, 2000]) {
    const start = performance.now();
    const plan = arrange(cases.largest.items, width);
    const took = performance.now() - start;
    console.log(
      `# ${width}: ${Math.round(plan.width)} x ${Math.round(plan.height)}, ${Math.round(took)} ms`,
    );
    assert.ok(took < 2000);
  }
});
