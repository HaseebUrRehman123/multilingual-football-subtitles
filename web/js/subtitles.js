// Roll-up subtitle renderer: never more than two lines, committed text is never
// rewritten (only scrolls up), lines are paced for reading, and the paint time
// of each cue is reported back so end-to-end delay can be measured.
import { esc, nowSec } from "./ui.js";

export class Subtitles {
  constructor(el, { onShown, names = [] } = {}) {
    this.el = el;
    this.onShown = onShown || (() => {});
    this.queue = [];
    this.shown = [];
    this.lastShownAt = 0;
    this.lastActivity = 0;
    this.showSource = false;
    this.srcEl = null;
    this.setNames(names);
    this.timer = setInterval(() => this.tick(), 80);
  }

  setNames(names) {
    const uniq = [...new Set(names.filter((n) => n && n.length > 2))].sort((a, b) => b.length - a.length);
    this.nameRe = uniq.length
      ? new RegExp("(" + uniq.map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "g")
      : null;
  }

  highlight(text) {
    const safe = esc(text);
    return this.nameRe ? safe.replace(this.nameRe, '<span class="nm">$1</span>') : safe;
  }

  push(cue) {
    cue.lines.forEach((line, i) => this.queue.push({ html: this.highlight(line), id: cue.id, first: i === 0, src: cue.src, part: cue.part }));
  }

  /** seconds the newest line should stay on screen before the next pushes it up */
  gap(line) {
    const chars = line ? line.textLen : 0;
    return Math.min(2.2, Math.max(0.6, chars / 21));
  }

  tick() {
    const now = nowSec();
    if (this.queue.length) {
      const newest = this.shown[this.shown.length - 1];
      const due = !newest || now - this.lastShownAt >= this.gap(newest) || this.queue.length > 3;
      if (due) this.showNext(now);
    } else if (this.shown.length && now - this.lastActivity > 7) {
      this.clear();
    }
  }

  showNext(now) {
    const item = this.queue.shift();
    const ln = document.createElement("div");
    ln.className = "ln enter";
    ln.innerHTML = item.html;
    ln.textLen = ln.textContent.length;
    if (this.srcEl) this.srcEl.before(ln); else this.el.append(ln);
    this.shown.push(ln);
    // never more than two lines in total: with the original shown, English rolls one line at a time
    while (this.shown.length > (this.showSource ? 1 : 2)) {
      const old = this.shown.shift();
      old.classList.add("leave");
      setTimeout(() => old.remove(), 300);
    }
    requestAnimationFrame(() => {
      ln.classList.remove("enter");
      // second frame = the line has actually been painted
      requestAnimationFrame(() => { if (item.first) this.onShown(item.id, nowSec()); });
    });
    if (this.showSource && item.first && item.part === 0) this.setSource(item.src);
    this.lastShownAt = now;
    this.lastActivity = now;
  }

  setSource(text) {
    if (!this.srcEl) {
      this.srcEl = document.createElement("div");
      this.srcEl.className = "ln src";
      this.el.append(this.srcEl);
    }
    this.srcEl.textContent = text || "";
    this.srcEl.dir = "auto";
  }

  toggleSource(on) {
    this.showSource = on;
    if (!on && this.srcEl) { this.srcEl.remove(); this.srcEl = null; }
  }

  /** Replay mode (rewatching already-transcribed footage): show stored lines for time t. */
  showStatic(lines, src) {
    const key = lines.join("\n");
    if (this.staticKey === key) return;
    this.staticKey = key;
    this.queue = [];
    this.shown.forEach((l) => l.remove());
    this.shown = [];
    if (this.srcEl) { this.srcEl.remove(); this.srcEl = null; }
    lines.slice(this.showSource ? -1 : -2).forEach((t) => {
      const ln = document.createElement("div");
      ln.className = "ln";
      ln.innerHTML = this.highlight(t);
      ln.textLen = t.length;
      this.el.append(ln);
      this.shown.push(ln);
    });
    if (this.showSource && src && lines.length) this.setSource(src);
    this.lastActivity = nowSec();
  }

  clear() {
    this.staticKey = null;
    this.shown.forEach((l) => { l.classList.add("leave"); setTimeout(() => l.remove(), 300); });
    this.shown = [];
    if (this.srcEl) { this.srcEl.remove(); this.srcEl = null; }
  }

  destroy() { clearInterval(this.timer); }
}
