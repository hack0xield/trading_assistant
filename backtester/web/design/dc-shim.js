// Stand-in for the Design canvas runtime: renders one .dc.html artboard to static DOM in its
// initial state, so render.mjs can screenshot it. Supports what design/canvas uses: dotted
// {{holes}}, <sc-if>, <sc-for>, <dc-import> and a DCLogic class with props and state.
// Events, timers and lifecycle methods are ignored.

class DCLogic {
  constructor(props) {
    this.props = props || {};
    this.state = {};
  }
  setState(patch) {
    const p = typeof patch === "function" ? patch(this.state, this.props) : patch;
    this.state = { ...this.state, ...p };
  }
  forceUpdate() {}
}

const HOLE = /\{\{\s*([^}]*?)\s*\}\}/g;
const WHOLE = /^\s*\{\{\s*([^}]*?)\s*\}\}\s*$/;
const BOOL_ATTRS = new Set(["checked", "disabled", "selected", "readonly", "required", "hidden"]);
const loaded = new Map();

function lookup(expr, scope) {
  if (expr === "true") return true;
  if (expr === "false") return false;
  if (expr === "null") return null;
  if (expr !== "" && !Number.isNaN(Number(expr))) return Number(expr);
  const q = expr.match(/^(['"])(.*)\1$/);
  if (q) return q[2];
  let v = scope;
  for (const key of expr.split(".")) {
    if (v == null) return undefined;
    v = v[key];
  }
  return v;
}

function interpolate(text, scope) {
  return text.replace(HOLE, (_, e) => {
    const v = lookup(e, scope);
    return v == null || typeof v === "function" ? "" : String(v);
  });
}

function styleString(v) {
  if (v == null) return "";
  if (typeof v === "string") return v;
  return Object.entries(v)
    .map(
      ([k, val]) =>
        `${k.startsWith("--") ? k : k.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}:${val}`,
    )
    .join(";");
}

function load(name) {
  if (loaded.has(name)) return loaded.get(name);
  const xhr = new XMLHttpRequest();
  xhr.open("GET", name, false);
  xhr.send();
  if (xhr.status !== 200) throw new Error(`cannot load ${name}: ${xhr.status}`);
  // <template> survives the parser inside <table> and <select>, where <sc-*> would be moved out.
  const src = xhr.responseText
    .replace(/<sc-(for|if)\b/g, '<template data-sc="$1"')
    .replace(/<\/sc-(for|if)>/g, "</template>");
  const doc = new DOMParser().parseFromString(src, "text/html");
  const script = doc.querySelector("script[data-dc-script]");
  const Component = new Function("DCLogic", `${script.textContent}\nreturn Component;`)(DCLogic);
  const dc = doc.querySelector("x-dc");
  const helmet = dc.querySelector("helmet");
  const parts = { Component, helmet, nodes: [...dc.childNodes].filter((n) => n !== helmet) };
  loaded.set(name, parts);
  return parts;
}

const helmetSeen = new Set();

function applyHelmet(helmet, scope) {
  if (!helmet) return;
  for (const el of helmet.children) {
    const copy = document.importNode(el, true);
    if (copy.tagName === "STYLE") copy.textContent = interpolate(copy.textContent, scope);
    if (helmetSeen.has(copy.outerHTML)) continue;
    helmetSeen.add(copy.outerHTML);
    document.head.appendChild(copy);
  }
}

function mount(name, props, out) {
  const { Component, helmet, nodes } = load(name);
  const inst = new Component(props);
  const vals = inst.renderVals() || {};
  applyHelmet(helmet, vals);
  for (const n of nodes) renderNode(n, vals, out);
}

function importProps(el, scope) {
  const props = {};
  for (const a of el.attributes) {
    if (a.name === "name" || a.name.startsWith("hint-")) continue;
    const key = a.name.replace(/-([a-z])/g, (_, c) => c.toUpperCase());
    const whole = a.value.match(WHOLE);
    props[key] = whole ? lookup(whole[1], scope) : interpolate(a.value, scope);
  }
  return props;
}

function renderChildren(parent, scope, out) {
  for (const c of parent.childNodes) renderNode(c, scope, out);
}

function renderNode(node, scope, out) {
  if (node.nodeType === Node.TEXT_NODE) {
    out.appendChild(document.createTextNode(interpolate(node.textContent, scope)));
    return;
  }
  if (node.nodeType !== Node.ELEMENT_NODE) return;
  const tag = node.localName;
  const kind = tag === "template" ? node.getAttribute("data-sc") : null;
  if (kind === "if") {
    const m = (node.getAttribute("value") || "").match(WHOLE);
    if (m && lookup(m[1], scope)) renderChildren(node.content ?? node, scope, out);
    return;
  }
  if (kind === "for") {
    const m = (node.getAttribute("list") || "").match(WHOLE);
    const list = (m && lookup(m[1], scope)) || [];
    const as = node.getAttribute("as") || "item";
    list.forEach((item, i) => {
      renderChildren(node.content ?? node, { ...scope, [as]: item, $index: i }, out);
    });
    return;
  }
  if (tag === "dc-import") {
    mount(`${node.getAttribute("name")}.dc.html`, importProps(node, scope), out);
    return;
  }
  const el = document.importNode(node, false);
  let selectValue;
  for (const a of [...el.attributes]) {
    if (a.name.startsWith("hint-") || /^on[a-z]/i.test(a.name)) {
      el.removeAttribute(a.name);
      continue;
    }
    if (!a.value.includes("{{")) continue;
    const whole = a.value.match(WHOLE);
    const v = whole ? lookup(whole[1], scope) : interpolate(a.value, scope);
    if (a.name === "style") el.setAttribute("style", styleString(v));
    else if (BOOL_ATTRS.has(a.name) || typeof v === "boolean") {
      if (v && v !== "false") el.setAttribute(a.name, a.name.startsWith("aria-") ? "true" : "");
      else if (a.name.startsWith("aria-")) el.setAttribute(a.name, "false");
      else el.removeAttribute(a.name);
    } else if (v == null || typeof v === "function" || typeof v === "object")
      el.removeAttribute(a.name);
    else el.setAttribute(a.name, String(v));
    if (a.name === "value" && tag === "select") selectValue = v;
  }
  renderChildren(node.content ?? node, scope, el);
  if (tag === "textarea" && el.hasAttribute("value")) el.textContent = el.getAttribute("value");
  out.appendChild(el);
  if (selectValue != null) el.value = String(selectValue);
}

// Resolves once every stylesheet and font face has loaded, so screenshots never catch a fallback font.
window.renderArtboard = async (name) => {
  mount(name, {}, document.getElementById("root"));
  const links = [...document.querySelectorAll('link[rel="stylesheet"]')];
  await Promise.all(
    links.map((l) =>
      l.sheet ? null : new Promise((ok) => l.addEventListener("load", ok, { once: true })),
    ),
  );
  await Promise.all([...document.fonts].map((f) => f.load().catch(() => null)));
  await document.fonts.ready;
  return true;
};
