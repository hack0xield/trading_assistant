// What a browser has and jsdom lacks: assistant-ui's thread watches sizes and scrolls.
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
if (typeof Element !== "undefined") Element.prototype.scrollTo ??= () => {};
