// Arranges the map: takes the items, gives positions, lines, boxes and size.
// It uses nothing from the browser, so it can be tested without one.

export const CHARACTER = 6.7;
export const LINE = 15;
export const LABEL_TOP = 19;
const CELL = 92;
const CELL_HEIGHT = 106;
const ICON_Y = 50;
const BOX_Y = 40;
const BUS_Y = 150;
const GAP = 6;
const ROW_GAP = 24;
const SEGMENT_LIMIT = 900;
const BACKBONE_LIMIT = 2000;
// From the middle of a modem to the lines beside it, clear of the widest label.
const TRUNK = 52;
// Below this width, the drawing also gives up its margins and the space beside the gateway.
const NARROW = 760;
const LONGEST = 12;
const MOST_LINES = 3;

/** The start of a text, with an ellipsis if some is missing. */
export function shorten(text, length) {
  const characters = [...text];
  if (characters.length <= length) return text;
  return characters.slice(0, Math.max(0, length - 1)).join("") + "…";
}

/** The width a text is squeezed to under an icon, so that it stays in its cell. */
export function labelWidth(text) {
  return Math.min(CELL - 8, [...text].length * CHARACTER);
}

/** The lines written under an item's icon. */
export function labelLines(item) {
  const lines = [""];
  // Break after a separator where possible, and inside a long word where not.
  for (const word of item.name.match(/[^-\s:._]+[-\s:._]*|[-\s:._]+/g) ?? []) {
    const last = [...(lines.at(-1) + word).trimEnd()].length;
    if (last <= LONGEST) {
      lines[lines.length - 1] += word;
      continue;
    }
    if (lines.at(-1)) lines.push("");
    for (const character of word) {
      if ([...lines.at(-1)].length === LONGEST) lines.push("");
      lines[lines.length - 1] += character;
    }
  }
  const shown = lines.map((line) => line.trim()).filter(Boolean);
  const name = shown.slice(0, MOST_LINES);
  if (shown.length > MOST_LINES) {
    const last = [...name[MOST_LINES - 1]];
    name[MOST_LINES - 1] = last.slice(0, LONGEST - 1).join("") + "…";
  }
  return item.ip ? [...name, shorten(item.ip, LONGEST + 3)] : name;
}

function compare(first, second) {
  const keys = (item) => [item.port ?? Infinity, item.name, item.id];
  const [left, right] = [keys(first), keys(second)];
  for (let i = 0; i < left.length; i += 1) {
    if (left[i] < right[i]) return -1;
    if (left[i] > right[i]) return 1;
  }
  return 0;
}

// A block is a piece of drawing. `rects` are the places it occupies, as [left, top, right, bottom].
function emptyBlock() {
  return { rects: [], nodes: [], lines: [], boxes: [], texts: [], bars: [] };
}

/** Adds a copy of one block to another, moved by dx and dy. */
function add(target, block, dx, dy) {
  for (const [left, top, right, bottom] of block.rects) {
    target.rects.push([left + dx, top + dy, right + dx, bottom + dy]);
  }
  for (const name of ["nodes", "boxes", "texts", "bars"]) {
    for (const part of block[name]) {
      target[name].push({ ...part, x: part.x + dx, y: part.y + dy });
    }
  }
  for (const line of block.lines) {
    const points = line.points.map(([x, y]) => [x + dx, y + dy]);
    target.lines.push({ ...line, points });
  }
}

function addLine(block, points, dash) {
  block.lines.push({ points, dash });
  for (let i = 1; i < points.length; i += 1) {
    const [[x1, y1], [x2, y2]] = [points[i - 1], points[i]];
    block.rects.push([
      Math.min(x1, x2) - 1,
      Math.min(y1, y2) - 1,
      Math.max(x1, x2) + 1,
      Math.max(y1, y2) + 1,
    ]);
  }
}

function addText(block, x, y, text) {
  if (!text) return;
  block.texts.push({ x, y, text });
  block.rects.push([x - 2, y - 13, x + [...text].length * CHARACTER + 2, y + 4]);
}

function addNode(block, item, x, y) {
  const lines = labelLines(item);
  block.nodes.push({ id: item.id, x, y, lines });
  const bottom = y + LABEL_TOP + lines.length * LINE + 3;
  block.rects.push([x - CELL / 2, y - 20, x + CELL / 2, bottom]);
  return bottom;
}

const edge = (block, side) => {
  const values = block.rects.map((rect) => rect[side]);
  return side < 2
    ? values.reduce((a, b) => Math.min(a, b), Infinity)
    : values.reduce((a, b) => Math.max(a, b), -Infinity);
};

/** A framed grid of items that hangs from a line at 0, 0. */
function boxBlock(items, title, label, dash, limits) {
  const count = items.length;
  let columns = 1;
  if (count > 6) columns = Math.min(10, Math.max(4, Math.ceil(Math.sqrt(count))));
  else if (count > 4) columns = 3;
  else if (count > 1) columns = 2;
  columns = Math.max(1, Math.min(columns, Math.floor((limits.segment - 8) / CELL)));
  const width = columns * CELL + 8;
  const height = Math.ceil(count / columns) * CELL_HEIGHT + 34;
  const block = emptyBlock();
  addLine(
    block,
    [
      [0, 0],
      [0, BOX_Y],
    ],
    dash,
  );
  addText(block, 5, 16, label);
  const box = { x: -width / 2, y: BOX_Y, width, height, dash };
  block.boxes.push({ ...box, title: shorten(title, Math.floor((width - 16) / 7)) });
  items.forEach((item, i) => {
    const x = box.x + 4 + CELL * ((i % columns) + 0.5);
    addNode(block, item, x, BOX_Y + 46 + CELL_HEIGHT * Math.floor(i / columns));
  });
  block.rects.push([box.x - 1, box.y - 1, -box.x + 1, box.y + height + 1]);
  return block;
}

/** Puts blocks side by side in as many rows as the limit asks for. */
function pack(blocks, limit) {
  const rows = [];
  let row = null;
  for (const block of blocks) {
    let x = 0;
    if (row) {
      x = row.heads.at(-1) + CELL + GAP;
      for (const [, top, right, bottom] of row.rects) {
        for (const [left, blockTop, , blockBottom] of block.rects) {
          if (top < blockBottom + GAP && blockTop < bottom + GAP)
            x = Math.max(x, right + GAP - left);
        }
      }
      const left = Math.min(edge(row, 0), edge(block, 0) + x);
      if (Math.max(edge(row, 2), edge(block, 2) + x) - left > limit) row = null;
    }
    if (!row) {
      row = { ...emptyBlock(), heads: [] };
      rows.push(row);
      x = 0;
    }
    add(row, block, x, 0);
    row.heads.push(x);
  }
  return rows;
}

/**
 * Hangs groups of blocks from an item whose icon is at 0, ICON_Y.
 * Below the item, the first row hangs from a line straight down. Beside it, none does.
 */
function hang(target, groups, below, labelBottom, limits) {
  const rows = [];
  let y = below ? BUS_Y : ICON_Y;
  groups.forEach((group, index) => {
    for (const row of pack(group.blocks, limits.segment)) {
      const middle = (row.heads[0] + row.heads.at(-1)) / 2;
      const straight = below && rows.length === 0;
      rows.push({ row, y, dash: group.dash, index, straight, shift: -middle });
      y += edge(row, 3) + ROW_GAP;
    }
  });
  if (rows.length === 0) return;
  const trunkStep = 10;
  const lefts = rows.map(({ row, shift }) => edge(row, 0) + shift);
  const farLeft = Math.min(...lefts, below ? -CELL / 2 : Infinity);
  const extra = below
    ? 0
    : CELL / 2 + (limits.narrow ? 14 : 30) + trunkStep * groups.length - farLeft;
  const trunk = (index) => farLeft + extra - 12 - trunkStep * index;
  for (const { row, y: top, dash, index, straight, shift } of rows) {
    add(target, row, shift + extra, top);
    const first = row.heads[0] + shift + extra;
    const last = row.heads.at(-1) + shift + extra;
    const start = straight ? Math.min(first, 0) : trunk(index);
    if (start !== last)
      addLine(
        target,
        [
          [start, top],
          [last, top],
        ],
        dash,
      );
    if (straight)
      addLine(
        target,
        [
          [0, labelBottom],
          [0, top],
        ],
        dash,
      );
  }
  groups.forEach((group, index) => {
    const fed = rows.filter((row) => row.index === index && !row.straight);
    if (fed.length === 0) return;
    // Later groups leave higher on the left and lower on the right, so that no two trunks cross.
    const exit = ICON_Y + (below ? -8 : 8) * index;
    const x = trunk(index);
    const points = [
      [below ? -34 : 34, exit],
      [x, exit],
    ];
    if (fed.at(-1).y !== exit) points.push([x, fed.at(-1).y]);
    addLine(target, points, group.dash);
  });
}

/** What the cloud is called: the provider, if there is one modem and it knows. */
export function internetName(items) {
  const modems = items.filter((item) => item.kind === "modem");
  return (modems.length === 1 && modems[0].detail) || "Internet";
}

/**
 * Arranges the items for a window of some width. Every item gets exactly one place.
 * Rows are made shorter until the drawing fits. If it never does, the narrowest one is used.
 */
export function arrange(items, width = BACKBONE_LIMIT) {
  let narrowest = null;
  for (let limit = Math.max(width, CELL); limit >= CELL; limit *= 0.9) {
    const limits = {
      segment: Math.min(limit, SEGMENT_LIMIT),
      backbone: limit,
      narrow: width < NARROW,
    };
    const drawing = arrangeWithin(items, limits);
    if (drawing.width <= width) return drawing;
    if (!narrowest || drawing.width < narrowest.width) narrowest = drawing;
  }
  return narrowest;
}

/** One attempt, with rows no longer than the limits where the items allow it. */
function arrangeWithin(items, limits) {
  const children = new Map();
  for (const item of [...items].sort(compare)) {
    if (item.kind !== "gateway" && item.parent) {
      if (!children.has(item.parent)) children.set(item.parent, []);
      children.get(item.parent).push(item);
    }
  }
  const childrenOf = (item) => children.get(item.id) ?? [];

  // The blocks for some children of one item, on cable or on radio.
  function blocksFor(parent, some, dash, portName) {
    const shared = new Map();
    const units = [];
    for (const item of some) {
      const small = item.kind === "client" || item.icon === "box";
      const lone = small && childrenOf(item).length === 0;
      const port = item.port ?? null;
      if (lone && shared.has(port)) {
        shared.get(port).push(item);
        continue;
      }
      const unit = [item];
      units.push(unit);
      if (lone) shared.set(port, unit);
    }
    return units.map((unit) => {
      const port = unit[0].port;
      const unknown = dash || parent.kind === "client" ? "" : "?";
      const label = port == null ? unknown : `${portName}${port}`;
      if (unit.length === 1) return itemBlock(unit[0], label, dash);
      let title = `${parent.name} radio`;
      if (!dash)
        title = parent.kind === "client" ? `${parent.name} guests` : `port ${port ?? "not known"}`;
      return boxBlock(unit, title, label, dash, limits);
    });
  }

  function groupsFor(item, cable, radio) {
    return [
      { blocks: blocksFor(item, cable, false, ""), dash: false },
      { blocks: blocksFor(item, radio, true, ""), dash: true },
    ].filter((group) => group.blocks.length > 0);
  }

  // An item with everything below it, hanging from a line at 0, 0.
  function itemBlock(item, label, dash, below = childrenOf(item)) {
    const block = emptyBlock();
    addLine(
      block,
      [
        [0, 0],
        [0, ICON_Y - 7],
      ],
      dash,
    );
    addText(block, 5, 16, label);
    const labelBottom = addNode(block, item, 0, ICON_Y);
    const cable = below.filter((child) => !child.radio);
    const radio = below.filter((child) => child.radio);
    hang(block, groupsFor(item, cable, radio), true, labelBottom, limits);
    return block;
  }

  const drawing = emptyBlock();
  const gateway = items.find((item) => item.kind === "gateway");
  const modems = items.filter((item) => item.kind === "modem").sort(compare);
  const reached = new Set();
  if (gateway) {
    const waiting = [gateway];
    while (waiting.length > 0) {
      const item = waiting.pop();
      reached.add(item.id);
      waiting.push(...childrenOf(item));
    }
    for (const modem of modems) reached.add(modem.id);
    placeGateway();
  }

  function placeGateway() {
    const cable = childrenOf(gateway).filter((item) => !item.radio);
    const radio = childrenOf(gateway).filter((item) => item.radio);
    const devices = cable.filter((item) => item.kind === "device");
    const [only] = devices;
    const core =
      devices.length === 1 &&
      only.icon === "sw" &&
      childrenOf(only).some((item) => item.kind === "device")
        ? only
        : null;
    let hanging = blocksFor(
      core ?? gateway,
      core ? childrenOf(core).filter((item) => !item.radio) : cable,
      false,
      "port ",
    );
    if (core) {
      const coreBlock = itemBlock(
        core,
        "",
        false,
        childrenOf(core).filter((item) => item.radio),
      );
      const middle = Math.ceil(hanging.length / 2);
      hanging = [...hanging.slice(0, middle), coreBlock, ...hanging.slice(middle)];
    }
    const top = emptyBlock();
    const labelBottom = addNode(top, gateway, 0, ICON_Y);
    placeInternet(top);
    hang(
      top,
      groupsFor(gateway, core ? cable.filter((item) => item !== core) : [], radio),
      false,
      labelBottom,
      limits,
    );

    const rows = pack(hanging, limits.backbone);
    if (rows.length === 0) {
      add(drawing, top, 0, 0);
      return;
    }
    const left = Math.min(...rows.map((row) => edge(row, 0)));
    const start = left - 20;
    const middle = (rows[0].heads[0] + rows[0].heads.at(-1)) / 2;
    const gatewayX = Math.min(middle, left + 560);
    add(drawing, top, gatewayX, 0);
    let y = Math.max(BUS_Y + 10, edge(top, 3) + ROW_GAP);
    addLine(
      drawing,
      [
        [gatewayX, labelBottom],
        [gatewayX, y],
      ],
      false,
    );
    let firstEnd = gatewayX + 60;
    if (core) {
      const port = core.port == null ? "" : `port ${core.port}`;
      const words = [port, core.detail].filter(Boolean).join(", ");
      addText(drawing, gatewayX + 8, y - 12, words);
      // The end of the bar is taller than the bar, so it has to stay clear of these words.
      firstEnd = Math.max(firstEnd, gatewayX + 8 + [...words].length * CHARACTER + 8);
    }
    const firstY = y;
    rows.forEach((row, index) => {
      const end = Math.max(row.heads.at(-1) + 60, index === 0 ? firstEnd : -Infinity);
      drawing.bars.push({ x: start, y: y - 5, width: end - start, height: 10 });
      drawing.bars.push({ x: end, y: y - 13, width: 10, height: 26 });
      drawing.bars.push({ x: start - 10, y: y - 13, width: 10, height: 26 });
      drawing.rects.push([start - 10, y - 13, end + 10, y + 13]);
      add(drawing, row, 0, y + 5);
      if (index === rows.length - 1) {
        drawing.bars.push({ x: start - 10, y: firstY, width: 10, height: y - firstY });
      }
      y += edge(row, 3) + ROW_GAP + 13;
    });
  }

  // The internet to the left of the gateway, with any modems between them.
  function placeInternet(top) {
    const near = limits.narrow ? -CELL - 12 : -220;
    const cloudX = modems.length > 0 && !limits.narrow ? 2 * near : near;
    const cloud = { id: "internet", name: internetName(items), ip: "" };
    let bottom = addNode(top, cloud, cloudX, ICON_Y);
    if (modems.length === 0) {
      addLine(
        top,
        [
          [cloudX + 24, ICON_Y],
          [-34, ICON_Y],
        ],
        false,
      );
    }
    modems.forEach((modem, index) => {
      // In a narrow window, the modems go below the cloud. Further ones always go below the first.
      const y = index === 0 && !limits.narrow ? ICON_Y : bottom + 30;
      if (y === ICON_Y) {
        addLine(
          top,
          [
            [cloudX + 24, y],
            [near - 20, y],
          ],
          false,
        );
      } else if (index === 0) {
        addLine(
          top,
          [
            [near, bottom],
            [near, y - 7],
          ],
          false,
        );
      } else {
        const side = limits.narrow ? -24 : 24;
        const x = near - TRUNK;
        addLine(
          top,
          [
            [cloudX + side, ICON_Y],
            [x, ICON_Y],
            [x, y],
            [near - 20, y],
          ],
          false,
        );
      }
      bottom = addNode(top, modem, near, y);
      const x = near + TRUNK;
      const points = [
        [near + 20, y],
        [x, y],
        [x, ICON_Y],
        [-34, ICON_Y],
      ];
      addLine(top, y === ICON_Y ? [points[0], points[3]] : points, false);
    });
  }

  const lost = items.filter((item) => !reached.has(item.id)).sort(compare);
  if (lost.length > 0) {
    const box = boxBlock(lost, "not placed", "", false, limits);
    // This box hangs from nothing.
    box.lines = [];
    const started = drawing.rects.length > 0;
    add(
      drawing,
      box,
      started ? edge(drawing, 0) - edge(box, 0) : 0,
      started ? edge(drawing, 3) : 0,
    );
  }
  const legend = ["Solid line: cable", "Dashed line: radio", "Number on a line: switch port"];
  const started = drawing.rects.length > 0;
  const legendX = started ? edge(drawing, 0) + 2 : 0;
  const legendY = (started ? edge(drawing, 3) : 0) + 40;
  legend.forEach((text, i) => addText(drawing, legendX, legendY + 22 * i, text));

  const result = emptyBlock();
  const margin = limits.narrow ? 8 : 30;
  add(result, drawing, margin - edge(drawing, 0), 10 - Math.min(0, edge(drawing, 1)));
  return { ...result, width: edge(result, 2) + margin, height: edge(result, 3) + 20 };
}
