// Fetches the map every minute, draws it, and keeps what the person chose.

import { arrange, CHARACTER, internetName, LABEL_TOP, labelWidth, LINE } from "./layout.js";

const REFRESH = 60000;
const SVG = "http://www.w3.org/2000/svg";
const STIPPLE = 'fill="url(#stipple)"';
// Fixed drawings, the only markup that is not made from text.
const ICONS = {
  cloud:
    '<path class="i" d="M-26 12a11 11 0 0 1 1-20a15 15 0 0 1 28-5a12 12 0 0 1 20 8a9 9 0 0 1 1 17z"/>',
  box: '<rect class="i" x="-20" y="-7" width="40" height="15"/><path class="ln" d="M-15 1H2"/><rect class="f" x="10" y="-2" width="5" height="5"/>',
  sw: `<rect class="i" x="-28" y="-9" width="56" height="19"/>${[-22, -13, -4, 5, 14].map((x) => `<rect class="f" x="${x}" y="-3" width="6" height="7"/>`).join("")}`,
  gw: '<rect class="i" x="-32" y="-15" width="64" height="30"/><path class="ln" d="M-24 -5H8M-24 5H8M2 -10l7 5l-7 5M-18 0l-7 5l7 5"/><rect class="f" x="17" y="-8" width="8" height="16"/>',
  ap: '<path class="ln" d="M0 14V-3M-9 -1a10 10 0 0 1 0 -13M9 -1a10 10 0 0 0 0 -13M-15 3a17 17 0 0 1 0 -21M15 3a17 17 0 0 0 0 -21"/><circle class="f" cx="0" cy="-7" r="4"/><rect class="i" x="-14" y="8" width="28" height="7"/>',
  ws: `<rect class="i" x="-17" y="-18" width="34" height="25"/><rect class="s" x="-12" y="-13" width="24" height="15" ${STIPPLE}/><rect class="i" x="-22" y="8" width="44" height="8"/>`,
  tv: `<rect class="i" x="-20" y="-15" width="40" height="26"/><rect x="-15" y="-10" width="30" height="16" ${STIPPLE}/><path class="ln" d="M-10 15H10"/>`,
  srv: `<rect class="i" x="-13" y="-19" width="26" height="36"/><path class="ln" d="M-8 -12H8M-8 -6H8"/><rect class="s" x="-8" y="1" width="16" height="11" ${STIPPLE}/>`,
  ph: `<rect class="i" x="-9" y="-18" width="18" height="34"/><rect x="-6" y="-13" width="12" height="21" ${STIPPLE}/><rect class="f" x="-2" y="10" width="4" height="3"/>`,
  spk: '<rect class="i" x="-13" y="-16" width="26" height="32" rx="8"/><circle class="ln" cx="0" cy="3" r="7"/><circle class="f" cx="0" cy="3" r="2"/>',
  sen: '<rect class="i" x="-16" y="-12" width="32" height="24"/><path class="ln" d="M-11 4l5 -9l5 11l5 -8l5 4"/>',
  cam: '<rect class="i" x="-10" y="-19" width="20" height="36"/><circle class="ln" cx="0" cy="-9" r="5"/><circle class="f" cx="0" cy="8" r="4"/>',
  q: '<rect class="f" x="-15" y="-18" width="30" height="34"/><text class="big" y="7">?</text>',
};
const PATTERN =
  '<defs><pattern id="stipple" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="4" fill="#fff"/><path d="M0 0h2v2H0zM2 2h2v2H2z"/></pattern></defs>';
const INTERNET = {
  id: "internet",
  kind: "internet",
  name: "Internet",
  icon: "cloud",
  type: "Outside",
  ip: "",
  vlan: null,
  parent: null,
  up: true,
};

const byId = (id) => document.getElementById(id);
const map = byId("map");
const frame = map.parentElement;
const buttons = byId("vlans");
let shown = "";
let drawnWidth = 0;
let items = new Map();
let vlans = [];
let chosenItem = null;
let chosenVlan = null;

function html(name, text, className) {
  const element = document.createElement(name);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function svg(name, attributes, text) {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  if (text !== undefined) element.textContent = text;
  return element;
}

/** Text squeezed or stretched to a fixed width for each character. */
function label(text, x, y, className, textLength = [...text].length * CHARACTER) {
  return svg(
    "text",
    { x, y, class: className, textLength, lengthAdjust: "spacingAndGlyphs" },
    text,
  );
}

function vlanName(id) {
  if (id === null) return "none";
  const name = vlans.find((vlan) => vlan.id === id)?.name;
  return name ? `${name} (${id})` : String(id);
}

function connection(item) {
  if (item.kind === "internet") return "nothing upstream";
  if (item.kind === "modem") return items.get(INTERNET.id).name;
  if (item.kind === "gateway") {
    const modems = [...items.values()].filter(({ kind }) => kind === "modem");
    if (modems.length === 0) return "Internet";
    if (modems.length > 1) return modems.map(({ name }) => name).join(" and ");
  }
  const parent = items.get(item.parent);
  if (!parent) return "not known";
  const place = item.port === null ? parent.name : `${parent.name} port ${item.port}`;
  return [place, item.detail].filter(Boolean).join(", ");
}

function showProperties() {
  const item = items.get(chosenItem);
  const list = byId("properties");
  list.replaceChildren();
  if (!item) return;
  let status = item.up ? "up" : "offline";
  if (item.kind === "client" && !item.ip) status = "up, needs checking";
  const rows = [
    ["Name", item.name],
    ["Type", item.type],
    ["Address", item.ip || "none shown"],
    ["VLAN", vlanName(item.vlan)],
    ["Connected to", connection(item)],
    ["Status", status],
  ];
  for (const [name, value] of rows) list.append(html("dt", name), html("dd", value));
}

function markChoices() {
  for (const node of map.querySelectorAll(".n")) {
    const item = items.get(node.dataset.id);
    const chosen = item.id === chosenItem;
    node.classList.toggle("sel", chosen);
    node.setAttribute("aria-pressed", chosen);
    node.classList.toggle("dim", chosenVlan !== null && item.vlan !== chosenVlan);
  }
  for (const button of buttons.children) {
    button.setAttribute("aria-pressed", button.dataset.vlan === String(chosenVlan ?? "all"));
  }
}

function choose(id) {
  chosenItem = id;
  markChoices();
  showProperties();
}

function drawButtons() {
  const all = [{ id: "all", text: "All VLANs" }];
  for (const vlan of vlans) all.push({ id: vlan.id, text: `${vlan.id} ${vlan.name}`.trim() });
  const made = all.map(({ id, text }) => {
    const button = html("button", text);
    button.type = "button";
    button.dataset.vlan = id;
    button.addEventListener("click", () => {
      chosenVlan = id === "all" ? null : id;
      markChoices();
    });
    return button;
  });
  buttons.replaceChildren(...made);
}

function drawNode({ id, x, y, lines }) {
  const item = items.get(id);
  const node = svg("g", {
    class: "n",
    "data-id": id,
    transform: `translate(${x} ${y})`,
    tabindex: 0,
    role: "button",
    "aria-label": item.up ? item.name : `${item.name}, offline`,
  });
  node.innerHTML = ICONS[item.icon] ?? ICONS.box;
  if (!item.up) node.append(svg("path", { class: "ln", d: "M-24 -18L24 16M-24 16L24 -18" }));
  const width = Math.max(0, ...lines.map(labelWidth)) + 6;
  node.append(
    svg("rect", {
      class: "hit",
      x: -width / 2,
      y: LABEL_TOP,
      width,
      height: lines.length * LINE + 3,
    }),
  );
  lines.forEach((line, i) =>
    node.append(label(line, 0, LABEL_TOP + 13 + i * LINE, "name", labelWidth(line))),
  );
  node.addEventListener("click", () => choose(id));
  node.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      choose(id);
    }
  });
  return node;
}

function drawMap() {
  drawnWidth = frame.clientWidth;
  const inside = [...items.values()].filter((item) => item.kind !== "internet");
  const plan = arrange(inside, drawnWidth);
  const focused = document.activeElement?.dataset?.id;
  map.setAttribute("viewBox", `0 0 ${plan.width} ${plan.height}`);
  map.setAttribute("width", plan.width);
  map.setAttribute("height", plan.height);
  map.innerHTML = PATTERN;
  for (const box of plan.boxes) {
    const { x, y, width, height, title, dash } = box;
    map.append(svg("rect", { class: dash ? "i ds" : "i", x, y, width, height }));
    const titleWidth = [...title].length * CHARACTER + 16;
    map.append(svg("rect", { class: "f", x, y, width: titleWidth, height: 20 }));
    map.append(label(title, x + 8, y + 15, "t"));
  }
  for (const { points, dash } of plan.lines) {
    map.append(svg("polyline", { class: dash ? "ln ds" : "ln", points: points.join(" ") }));
  }
  for (const { x, y, width, height } of plan.bars) {
    map.append(svg("rect", { class: "f", x, y, width, height }));
  }
  for (const { x, y, text } of plan.texts) map.append(label(text, x, y, "l"));
  for (const node of plan.nodes) map.append(drawNode(node));
  if (focused) {
    [...map.querySelectorAll(".n")]
      .find((node) => node.dataset.id === focused)
      ?.focus({ preventScroll: true });
  }
}

function dateText(seconds) {
  const date = new Date(seconds * 1000);
  const day = date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  return `${day}, ${date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
}

function showConsole(answer, problem) {
  const output = byId("console");
  output.replaceChildren();
  const command = (text) => output.append("netmap% ", html("b", text), "\n");
  if (problem) {
    const age = answer?.read
      ? `This map is from ${dateText(answer.read)}.`
      : "There is no map yet.";
    output.append(html("b", `Problem: ${problem}`), `\n${age}\n\n`);
  }
  if (answer?.map) {
    command("show warnings");
    output.append(
      answer.map.warnings.length ? `${answer.map.warnings.join("\n")}\n\n` : "none\n\n",
    );
    command("show down");
    const { down } = answer.map;
    const width = Math.min(24, Math.max(0, ...down.map(({ name }) => name.length))) + 2;
    const lines = down.map(({ name, ip, network }) =>
      `${name.padEnd(width)}${(ip || "no address").padEnd(17)}${network}`.trimEnd(),
    );
    output.append(lines.length ? `${lines.join("\n")}\n\n` : "none\n\n");
  }
  output.append("netmap% ", html("span", "", "cur"));
}

let latest = null;

async function refresh() {
  let problem = null;
  try {
    const response = await fetch("map.json");
    if (!response.ok) throw new Error(String(response.status));
    latest = await response.json();
    problem = latest.problem;
  } catch {
    problem = "netmap itself does not answer";
  }
  showConsole(latest, problem);
  if (!latest) return;
  const heading = [`netmap: ${latest.title}`, latest.read && dateText(latest.read)]
    .filter(Boolean)
    .join(", ");
  byId("title").textContent = heading;
  document.title = `netmap: ${latest.title}`;
  const content = JSON.stringify([latest.map?.items, latest.map?.vlans]);
  if (!latest.map || content === shown) return;
  shown = content;
  items = new Map(latest.map.items.map((item) => [item.id, item]));
  if (items.size > 0) items.set(INTERNET.id, { ...INTERNET, name: internetName(latest.map.items) });
  vlans = latest.map.vlans;
  if (!vlans.some((vlan) => vlan.id === chosenVlan)) chosenVlan = null;
  if (!items.has(chosenItem))
    chosenItem = latest.map.items.find((item) => item.kind === "gateway")?.id ?? null;
  drawButtons();
  drawMap();
  markChoices();
  showProperties();
}

// Waits until the window has stopped changing, because a large map takes a moment to arrange.
let waiting = 0;
new ResizeObserver(() => {
  clearTimeout(waiting);
  waiting = setTimeout(() => {
    if (items.size === 0 || frame.clientWidth === drawnWidth) return;
    drawMap();
    markChoices();
  }, 100);
}).observe(frame);

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh();
});
setInterval(() => {
  if (!document.hidden) refresh();
}, REFRESH);
refresh();
