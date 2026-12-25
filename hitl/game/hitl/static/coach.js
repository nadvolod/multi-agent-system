// Coach marks: a ring around the one thing to do next, and a short instruction beside it.
//
// game.js decides the step; this draws it. A target is an element in the page, an
// element inside a framed page (the Temporal UI or VS Code: same origin, so its DOM is
// readable), or a plain rect. Iframe rects are offset by the frame's position, and a target scrolled
// away inside the frame is scrolled into view, a few times, then left alone.
"use strict";

const Coach = (() => {
  let ring, tip, on = true, lastText = null, scrolledFor = null, scrolls = 0, scrolledAt = 0;

  function rectOf(target, key) {
    if (!target) return null;
    let r = target.getBoundingClientRect ? target.getBoundingClientRect() : target;
    if (r.width === 0 && r.height === 0) return null;
    if (target.ownerDocument && target.ownerDocument !== document) {
      const frame = target.ownerDocument.defaultView && target.ownerDocument.defaultView.frameElement;
      if (!frame) return null;
      const f = frame.getBoundingClientRect();
      if (r.bottom < 0 || r.top > f.height || r.right < 0 || r.left > f.width) {
        const now = Date.now();
        if (scrolledFor !== key) { scrolledFor = key; scrolls = 0; scrolledAt = 0; }
        if (target.scrollIntoView && scrolls < 4 && now - scrolledAt > 700) { scrolls++; scrolledAt = now; target.scrollIntoView({ block: "center" }); }
        return null;
      }
      // Clip to the frame: a history row is wider than the frame and runs off its edge.
      r = { left: Math.max(r.left, 0) + f.left, top: Math.max(r.top, 0) + f.top,
            right: Math.min(r.right, f.width) + f.left, bottom: Math.min(r.bottom, f.height) + f.top };
    } else if (target.closest) {
      // On a short screen the left column scrolls: bring the target into it first.
      const app = target.closest("#app");
      if (app && scrolledFor !== key) {
        const a = app.getBoundingClientRect();
        if (r.top < a.top || r.bottom > a.bottom) { target.scrollIntoView({ block: "nearest" }); r = target.getBoundingClientRect(); }
      }
      const box = target.closest(".log, .CodeMirror-scroll");
      if (box) {
        const b = box.getBoundingClientRect();
        if ((r.top < b.top || r.bottom > b.bottom) && scrolledFor !== key) { scrolledFor = key; target.scrollIntoView({ block: "nearest" }); r = target.getBoundingClientRect(); }
      }
    }
    return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.right - r.left, height: r.bottom - r.top };
  }

  function show(target, text, key = text) {
    const r = on ? rectOf(target, key) : null;
    if (!r) return hide();
    const pad = 4;
    Object.assign(ring.style, { left: r.left - pad + "px", top: r.top - pad + "px", width: r.width + 2 * pad + "px", height: r.height + 2 * pad + "px" });
    ring.hidden = tip.hidden = false;
    if (lastText !== text) { tip.textContent = text; lastText = text; tip.classList.remove("pop"); void tip.offsetWidth; tip.classList.add("pop"); }
    const tw = tip.offsetWidth, th = tip.offsetHeight, gap = 14, W = innerWidth, H = innerHeight;
    const at = {
      right: [r.right + gap, r.top + r.height / 2 - th / 2], left: [r.left - gap - tw, r.top + r.height / 2 - th / 2],
      bottom: [r.left + r.width / 2 - tw / 2, r.bottom + gap], top: [r.left + r.width / 2 - tw / 2, r.top - gap - th],
    };
    // Never over the Mission bar (shown outside Instruqt): its buttons must stay readable.
    const bar = document.getElementById("mission-bar");
    const top0 = (bar && !bar.hidden ? bar.getBoundingClientRect().bottom : 0) + 6;
    const fits = ([x, y]) => x >= 6 && y >= top0 && x + tw <= W - 6 && y + th <= H - 6;
    const order = r.width > W * 0.3 ? ["top", "bottom", "right", "left"] : ["right", "left", "bottom", "top"];
    const side = order.find((s) => fits(at[s])) || "bottom";
    let [x, y] = at[side];
    x = Math.min(Math.max(6, x), W - tw - 6); y = Math.min(Math.max(top0, y), H - th - 6);
    tip.className = `coach-tip ${side}${tip.classList.contains("pop") ? " pop" : ""}`;
    Object.assign(tip.style, { left: x + "px", top: y + "px" });
  }

  function hide() { if (ring) ring.hidden = tip.hidden = true; }

  function init() {
    ring = Object.assign(document.createElement("div"), { className: "coach-ring", hidden: true });
    tip = Object.assign(document.createElement("div"), { className: "coach-tip", id: "coach-tip", hidden: true });
    tip.setAttribute("role", "status");
    document.body.append(ring, tip);
  }

  return { init, show, hide, toggle() { on = !on; if (!on) hide(); return on; } };
})();
