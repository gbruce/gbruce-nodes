// Krea2 Style LoRA - draw the style's own example render under the widgets.
//
// The examples are the images the original site shows for each style
// (images/ex_1..6.png upstream).  They are fetched once by
// scripts/fetch_previews.py into <models>/loras/krea2/previews/<style>/<n>.webp
// and served by two routes registered in krea2_styles.py:
//     GET /krea2/preview/info/<style>   -> {"count": n}
//     GET /krea2/preview/<style>/<n>    -> the webp
//
// Click the picture to cycle through the examples.  Nothing here touches the
// generated result - it is a canvas decoration, not an output.

import { app } from "../../scripts/app.js";

const PAD = 10;
const LABEL = 26; // height of the "no preview" note

const nodes = new WeakMap(); // node -> {style, idx, count, img, area, pending}

function state(node) {
  let s = nodes.get(node);
  if (!s) {
    s = { style: null, idx: 1, count: 0, img: null, area: null, pending: 0 };
    nodes.set(node, s);
  }
  return s;
}

const styleWidget = (node) => node.widgets?.find((w) => w.name === "style");

function redraw(node) {
  app.graph?.setDirtyCanvas(true, true);
}

function widgetBottom(node) {
  let y = 40;
  for (const w of node.widgets || []) {
    if (typeof w.last_y === "number") y = Math.max(y, w.last_y + 26);
  }
  return y;
}

async function fetchCount(style) {
  try {
    const r = await fetch(`/krea2/preview/info/${encodeURIComponent(style)}`);
    if (!r.ok) return 0;
    const j = await r.json();
    return j.count | 0;
  } catch {
    return 0;
  }
}

async function load(node) {
  const s = state(node);
  const style = styleWidget(node)?.value;
  if (!style) return;
  if (s.style !== style) {
    s.style = style;
    s.idx = 1;
    s.img = null;
  }
  const token = ++s.pending;
  const count = await fetchCount(style);
  if (token !== s.pending) return; // a newer style won
  s.count = count;
  if (!count) {
    s.img = null;
    redraw(node);
    return;
  }
  if (s.idx > count) s.idx = 1;
  const img = new Image();
  img.onload = () => {
    if (token !== s.pending) return;
    s.img = img;
    autosize(node, img);
    redraw(node);
  };
  img.onerror = () => {
    if (token !== s.pending) return;
    s.img = null;
    redraw(node);
  };
  img.src = `/krea2/preview/${encodeURIComponent(style)}/${s.idx}`;
}

function autosize(node, img) {
  const width = node.size[0] - PAD * 2;
  if (width <= 0) return;
  const want = widgetBottom(node) + PAD + (width * img.naturalHeight) / img.naturalWidth + PAD;
  if (node.size[1] < want - 1) node.setSize([node.size[0], Math.ceil(want)]);
}

function draw(node, ctx) {
  const s = state(node);
  const top = widgetBottom(node) + PAD;
  const width = node.size[0] - PAD * 2;
  const height = node.size[1] - top - PAD;
  if (width < 20 || height < 10) {
    s.area = null;
    return;
  }

  if (!s.img) {
    s.area = { x: PAD, y: top, w: width, h: LABEL };
    ctx.save();
    ctx.fillStyle = "rgba(255,255,255,0.05)";
    ctx.fillRect(PAD, top, width, LABEL);
    ctx.fillStyle = "rgba(255,255,255,0.55)";
    ctx.font = "12px sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("no preview - run scripts/fetch_previews.py", node.size[0] / 2, top + LABEL / 2);
    ctx.restore();
    return;
  }

  const ar = s.img.naturalWidth / s.img.naturalHeight;
  let dw = width;
  let dh = width / ar;
  if (dh > height) {
    dh = height;
    dw = height * ar;
  }
  const x = PAD + (width - dw) / 2;
  s.area = { x, y: top, w: dw, h: dh };

  ctx.save();
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(s.img, x, top, dw, dh);
  if (s.count > 1) {
    const tag = `${s.idx}/${s.count}`;
    ctx.font = "11px sans-serif";
    const tw = ctx.measureText(tag).width + 10;
    ctx.fillStyle = "rgba(0,0,0,0.55)";
    ctx.fillRect(x + dw - tw - 4, top + dh - 18, tw, 15);
    ctx.fillStyle = "rgba(255,255,255,0.9)";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(tag, x + dw - tw / 2 - 4, top + dh - 10);
  }
  ctx.restore();
}

app.registerExtension({
  name: "gbruce.krea2.preview",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== "Krea2StyleLoader") return;

    const onNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const r = onNodeCreated?.apply(this, arguments);
      const node = this;
      queueMicrotask(() => {
        hookWidget(node);
        load(node);
      });
      return r;
    };

    const onConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const r = onConfigure?.apply(this, arguments);
      const node = this;
      queueMicrotask(() => {
        hookWidget(node);
        load(node);
      });
      return r;
    };

    const onDrawForeground = nodeType.prototype.onDrawForeground;
    nodeType.prototype.onDrawForeground = function (ctx) {
      const r = onDrawForeground?.apply(this, arguments);
      if (!this.flags?.collapsed) draw(this, ctx);
      return r;
    };

    const onMouseDown = nodeType.prototype.onMouseDown;
    nodeType.prototype.onMouseDown = function (e, pos) {
      const s = state(this);
      const a = s.area;
      if (a && s.count > 1 && pos[0] >= a.x && pos[0] <= a.x + a.w && pos[1] >= a.y && pos[1] <= a.y + a.h) {
        s.idx = (s.idx % s.count) + 1;
        load(this);
        return true; // handled: don't start dragging the node
      }
      return onMouseDown?.apply(this, arguments);
    };
  },
});

function hookWidget(node) {
  const w = styleWidget(node);
  if (!w || w.__krea2Hooked) return;
  w.__krea2Hooked = true;
  const orig = w.callback;
  w.callback = function () {
    const r = orig?.apply(this, arguments);
    const s = state(node);
    s.style = null; // force a reload of the new style
    load(node);
    return r;
  };
}
