// App mode: drop or paste a file onto an app widget.
//
// ComfyUI's own handling is graph-level: droppping a file onto a node works
// through the canvas (node.onDragOver / node.onDragDrop) and pasting through
// usePaste, which needs a canvas selection.  In app mode the app panel covers
// the graph, so neither fires: the only way to change an image input there is
// the "choose file to upload" button.  Dragging a picture in does nothing.
//
// Every node that takes a media upload exposes node.pasteFiles(files) - the
// same code path the file picker and the in-graph drop use (filter, upload,
// set the widget value, refresh the preview).  So the fix is to hand the
// dropped/pasted files to that function for the node owning the app row.

import { app } from "../../scripts/app.js";

const ROW = '[data-testid="app-mode-widget-item"]';

const inAppMode = () => !!document.querySelector(ROW);

// Widget keys are "<graphId>:<nodeId>:<widgetName>"; node ids can themselves
// contain a colon in a subgraph, so take everything between the first and last
// segment.
function nodeFromKey(key) {
  if (!key) return null;
  const parts = key.split(":");
  if (parts.length < 3) return null;
  const nodeId = parts.slice(1, -1).join(":");
  return (
    app.graph?.getNodeById?.(nodeId) ??
    app.rootGraph?.getNodeById?.(nodeId) ??
    null
  );
}

const canTakeFiles = (node) => typeof node?.pasteFiles === "function";

// Drop: the row under the pointer.  Paste: the row the user last touched, or
// the only media row in the app.
function targetNode(target) {
  const row = target?.closest?.(ROW);
  const fromRow = nodeFromKey(row?.getAttribute("data-widget-key"));
  if (canTakeFiles(fromRow)) return fromRow;

  const nodes = [
    ...new Set(
      [...document.querySelectorAll(ROW)]
        .map((r) => nodeFromKey(r.getAttribute("data-widget-key")))
        .filter(canTakeFiles)
    ),
  ];
  return nodes.length === 1 ? nodes[0] : null;
}

function filesFrom(dataTransfer) {
  if (!dataTransfer) return [];
  const files = Array.from(dataTransfer.files ?? []);
  if (files.length) return files;
  return Array.from(dataTransfer.items ?? [])
    .filter((item) => item.kind === "file")
    .map((item) => item.getAsFile())
    .filter(Boolean);
}

// Without preventDefault on dragover the browser never fires drop.
window.addEventListener(
  "dragover",
  (event) => {
    if (!inAppMode()) return;
    if (!filesFrom(event.dataTransfer).length) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  },
  true
);

window.addEventListener(
  "drop",
  (event) => {
    if (!inAppMode()) return;
    const files = filesFrom(event.dataTransfer);
    if (!files.length) return;
    const node = targetNode(event.target);
    if (!node) return;
    event.preventDefault();
    event.stopPropagation();
    node.pasteFiles(files);
  },
  true
);

window.addEventListener(
  "paste",
  (event) => {
    if (!inAppMode()) return;
    const files = filesFrom(event.clipboardData);
    if (!files.length) return;
    const node =
      targetNode(document.activeElement) ??
      targetNode(document.querySelector(`${ROW}:hover`)) ??
      targetNode(null);
    if (!node) return;
    event.preventDefault();
    event.stopPropagation();
    node.pasteFiles(files);
  },
  true
);
