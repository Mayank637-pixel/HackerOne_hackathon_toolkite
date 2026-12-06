(() => {
  const BLOCK_PATTERNS = [
    /visibility/i,
    /fullscreen/i,
    /^blur$/i,
    /^focusout$/i,
    /^pagehide$/i,
    /^freeze$/i,
    /^resume$/i,
    /pointerlock/i
  ];

  const isBlockedType = (type) =>
    typeof type === "string" && BLOCK_PATTERNS.some((rx) => rx.test(type));

  const origAdd = EventTarget.prototype.addEventListener;
  const origToString = Function.prototype.toString;

  const wrappedAdd = function (type, listener, options) {
    if (isBlockedType(type)) {
      return;
    }
    return origAdd.call(this, type, listener, options);
  };

  wrappedAdd.toString = () => origToString.call(origAdd);
  EventTarget.prototype.addEventListener = wrappedAdd;

  Object.defineProperty(Document.prototype, "hidden", {
    get: () => false,
    configurable: true
  });
  Object.defineProperty(Document.prototype, "visibilityState", {
    get: () => "visible",
    configurable: true
  });
  Object.defineProperty(Document.prototype, "fullscreenElement", {
    get: () => document.documentElement,
    configurable: true
  });
  Document.prototype.hasFocus = () => true;
})();
