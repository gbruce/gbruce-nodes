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
// App mode (the App Builder / "View app" screen) renders a node's widgets as
// rows of *its own*: it takes this widget's element away from the node body.  A
// single element cannot be in two places, so when the row is left empty this
// file puts a copy of the picture into it (see watchAppRow).
//
// Click the picture to cycle through the examples.  Nothing here touches the
// generated result - it is a preview, not an output.

import { app } from "../../scripts/app.js";

const PREVIEW_H = 210; // widget height in graph pixels (canvas mode)

const nodes = new WeakMap(); // node -> {style, idx, count, pending, root, img, note, badge, mirror}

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

// One picture box: the node's own element, or a copy shown in app mode.
function createBox(node, inAppRow) {
  const root = document.createElement("div");
  // In the node: a fixed box, not height:100%.  Under Nodes 2.0 the row is
  // already PREVIEW_H tall (computeSize -> widget sizing); a percentage height
  // inside a flex/grid chain resolves against an auto parent and the image
  // pushes out of the node.  In an app-mode row the row owns the height, so
  // there it fills instead.
  root.style.cssText = inAppRow
    ? [
        "position:relative", "display:flex", "align-items:center", "justify-content:center",
        "width:100%", "height:100%", "min-height:160px", "flex:1 1 auto", "overflow:hidden",
        "border-radius:4px", "background:rgba(255,255,255,0.04)",
      ].join(";")
    : [
        "position:relative", "display:flex", "align-items:center", "justify-content:center",
        "width:100%", `height:${PREVIEW_H}px`, "flex:0 0 auto", "overflow:hidden",
        "border-radius:4px", "background:rgba(255,255,255,0.04)",
      ].join(";");

  const img = document.createElement("img");
  img.draggable = false;
  img.alt = "";
  img.style.cssText = [
    "width:100%", "height:100%", "min-height:0", "object-fit:contain",
    "display:block", "border-radius:4px",
  ].join(";");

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
  root.addEventListener("click", () => {
    const s = state(node);
    if (s.count > 1) {
      s.idx = (s.idx % s.count) + 1;
      load(node);
    }
  });
  return { root, img, note, badge };
}

// Paint one box from the current state.
function paint(s, box) {
  if (!box) return;
  if (!s.count) {
    box.img.removeAttribute("src");
    box.img.style.display = "none";
    box.note.style.display = "";
    box.badge.style.display = "none";
    return;
  }
  box.note.style.display = "none";
  box.img.style.display = "";
  box.badge.style.display = s.count > 1 ? "" : "none";
  box.badge.textContent = `${s.idx}/${s.count}`;
  const src = `/krea2/preview/${encodeURIComponent(s.style)}/${s.idx}`;
  if (box.img.getAttribute("src") !== src) box.img.src = src;
}

async function load(node) {
  const s = state(node);
  if (!s.root) return;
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
  if (count && s.idx > count) s.idx = 1;
  paint(s, s);
  paint(s, s.mirror);
}

// App mode gives this widget's element to the app row.  If the hand-off does not
// happen the row is left blank, so mirror the picture into it instead.  Poll
// rather than guess: the row mount order differs between renderers.
function watchAppRow(node, widget) {
  const id = widget.widgetId;
  if (!id) return;
  const selector = `[data-testid="app-mode-widget-item"][data-widget-key="${id}"]`;
  const tick = () => {
    const s = state(node);
    if (!s.root) return;
    const row = document.querySelector(selector);
    if (!row || row.contains(s.root)) {
      if (s.mirror) {
        s.mirror.root.remove();
        s.mirror = null;
      }
      return;
    }
    if (s.mirror && row.contains(s.mirror.root)) return;
    if (row.querySelector("img")) return; // the real element is already showing
    const host = row.querySelector('.flex.flex-col') || row;
    if (!s.mirror) s.mirror = createBox(node, true);
    host.append(s.mirror.root);
    paint(s, s.mirror);
  };
  setInterval(tick, 700);
}

function setup(node) {
  const s = state(node);
  if (s.root) return;

  const box = createBox(node, false);
  Object.assign(s, box);

  const widget = node.addDOMWidget("preview", "img", box.root, {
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
  watchAppRow(node, widget);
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
