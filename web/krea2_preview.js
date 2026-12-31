// Krea2 Style LoRA - show the style's own example render inside the node.
//
// The examples are the images the original site shows for each style
// (images/ex_1..6.png upstream).  scripts/fetch_previews.py fetches them once
// into <models>/loras/krea2/previews/<style>/<n>.webp, served by two routes
// registered in krea2_styles.py:
//     GET /krea2/preview/info/<style>   -> {"count": n}
//     GET /krea2/preview/<style>/<n>    -> the webp
//
// It is a DOM widget, not a canvas drawing: under Nodes 2.0 (Vue renderer) the
// node body is real DOM and anything painted in onDrawForeground sits behind it,
// invisible.  A DOM widget with vueNodeRenderer "native" shows up in both
// renderers, so there is one implementation instead of two.
//
// Click the picture to cycle through the examples.  Nothing here touches the
// generated result - it is a preview, not an output.

import { app } from "../../scripts/app.js";

const PREVIEW_H = 210; // widget height in graph pixels (canvas mode)

const nodes = new WeakMap(); // node -> {style, idx, count, pending, root, img, badge}

function state(node) {
  let s = nodes.get(node);
  if (!s) {
    s = { style: null, idx: 1, count: 0, pending: 0 };
    nodes.set(node, s);
  }
  return s;
}

const styleWidget = (node) => node.widgets?.find((w) => w.name === "style");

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
  if (!s.img) return;
  const style = styleWidget(node)?.value;
  if (!style) return;
  if (s.style !== style) {
    s.style = style;
    s.idx = 1;
  }
  const token = ++s.pending;
  const count = await fetchCount(style);
  if (token !== s.pending) return; // a newer request won
  s.count = count;
  if (!count) {
    s.img.removeAttribute("src");
    s.img.style.display = "none";
    s.note.style.display = "";
    s.badge.style.display = "none";
    return;
  }
  if (s.idx > count) s.idx = 1;
  s.note.style.display = "none";
  s.img.style.display = "";
  s.badge.style.display = count > 1 ? "" : "none";
  s.badge.textContent = `${s.idx}/${count}`;
  s.img.src = `/krea2/preview/${encodeURIComponent(style)}/${s.idx}`;
}

function setup(node) {
  const s = state(node);
  if (s.img) return;

  const root = document.createElement("div");
  // A fixed box, not height:100%.  Under Nodes 2.0 the row is already PREVIEW_H
  // tall (computeSize -> widget sizing); a percentage height inside a flex/grid
  // chain resolves against an auto parent and the image pushes out of the node.
  root.style.cssText = [
    "position:relative", "display:flex", "align-items:center", "justify-content:center",
    `width:100%`, `height:${PREVIEW_H}px`, "flex:0 0 auto", "overflow:hidden",
    "border-radius:4px", "background:rgba(255,255,255,0.04)",
  ].join(";");

  const img = document.createElement("img");
  img.draggable = false;
  img.style.cssText = [
    "width:100%", "height:100%", "min-height:0", "object-fit:contain",
    "display:block", "border-radius:4px",
  ].join(";");
  img.alt = "";

  const note = document.createElement("div");
  note.textContent = "no preview - run scripts/fetch_previews.py";
  note.style.cssText =
    "color:rgba(160,160,160,.9);font:12px sans-serif;text-align:center;padding:0 8px;";

  const badge = document.createElement("div");
  badge.style.cssText = [
    "position:absolute", "right:4px", "bottom:4px", "padding:1px 5px", "border-radius:3px",
    "background:rgba(0,0,0,.6)", "color:rgba(255,255,255,.92)", "font:11px sans-serif",
    "pointer-events:none", "display:none",
  ].join(";");

  root.append(img, note, badge);
  s.root = root;
  s.img = img;
  s.note = note;
  s.badge = badge;

  root.addEventListener("click", () => {
    if (s.count > 1) {
      s.idx = (s.idx % s.count) + 1;
      load(node);
    }
  });

  const widget = node.addDOMWidget("preview", "img", root, {
    hideOnZoom: false,
    serialize: false,
    vueNodeRenderer: "native",
  });
  widget.serialize = false;
  widget.options.serialize = false;
  // canvas renderer: give the widget a real box, follow the node width
  widget.computeSize = (width) => [width, PREVIEW_H];
  widget.width = null;
  widget.computedHeight = PREVIEW_H + 2 * (widget.margin ?? 10);

  // A node created before the widget existed is too short for it: the picture
  // then hangs out of the bottom of the node.  Grow to computeSize (which now
  // includes the preview) without shrinking a node the user has sized himself.
  const needed = node.computeSize();
  if (node.size[1] < needed[1] - 1) node.setSize([node.size[0], needed[1]]);

  hookWidget(node);
  load(node);
}

function hookWidget(node) {
  const w = styleWidget(node);
  if (!w || w.__krea2Hooked) return;
  w.__krea2Hooked = true;
  const orig = w.callback;
  w.callback = function () {
    const r = orig?.apply(this, arguments);
    state(node).style = null; // force a reload for the new style
    load(node);
    return r;
  };
}

app.registerExtension({
  name: "gbruce.krea2.preview",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== "Krea2StyleLoader") return;

    const onNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const r = onNodeCreated?.apply(this, arguments);
      const node = this;
      queueMicrotask(() => setup(node));
      return r;
    };

    const onConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const r = onConfigure?.apply(this, arguments);
      const node = this;
      queueMicrotask(() => setup(node));
      return r;
    };
  },
});
