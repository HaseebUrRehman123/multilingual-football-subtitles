// Router + system status. Views live in ./views/*.js and return a cleanup function.
import { api } from "./api.js";
import { $, $$, esc, toast } from "./ui.js";
import { renderHome } from "./views/home.js";
import { renderSetup } from "./views/setup.js";
import { renderLive } from "./views/live.js";
import { renderGlossary } from "./views/glossary.js";
import { renderEval } from "./views/eval.js";

export const app = { status: null };
let cleanup = null;

const routes = [
  [/^#?\/?$/, "home", () => renderHome],
  [/^#\/new$/, "home", () => renderSetup],
  [/^#\/match\/(\w+)\/edit$/, "home", () => renderSetup],
  [/^#\/match\/(\w+)$/, "home", () => renderLive],
  [/^#\/glossary$/, "glossary", () => renderGlossary],
  [/^#\/evaluation$/, "evaluation", () => renderEval],
];

async function route() {
  const [hash, query] = (location.hash || "#/").split("?");
  const params = Object.fromEntries(new URLSearchParams(query || ""));
  if (cleanup) { try { cleanup(); } catch (e) { console.error(e); } cleanup = null; }
  const main = $("#view");
  main.innerHTML = "";
  for (const [re, nav, view] of routes) {
    const m = hash.match(re);
    if (m) {
      $$(".nav a").forEach((a) => { if (a.dataset.nav !== nav) a.removeAttribute("aria-current"); else a.setAttribute("aria-current", "page"); });
      try {
        cleanup = await view()(main, { id: m[1], ...params });
      } catch (e) {
        console.error(e);
        main.innerHTML = `<div class="empty"><h3>This page could not load</h3><p>${esc(e.message)}</p></div>`;
      }
      main.focus({ preventScroll: true });
      return;
    }
  }
  location.hash = "#/";
}

// ------------------------------------------------------------------ system status
export async function refreshStatus() {
  try {
    app.status = await api.status();
  } catch {
    $("#sysLabel").textContent = "Server offline";
    $("#sysDot").className = "sys-dot bad";
    return null;
  }
  const s = app.status;
  const mtOk = Object.values(s.mt).every(Boolean);
  const asrOk = s.asr.ready;
  const dot = $("#sysDot");
  if (asrOk && mtOk) {
    dot.className = "sys-dot ok";
    $("#sysLabel").textContent = s.llm.available ? "Ready · Q&A on" : "Ready · Q&A offline";
  } else {
    dot.className = "sys-dot warn";
    $("#sysLabel").textContent = !asrOk ? "Speech model missing" : "Translation models missing";
  }
  return s;
}

function sysDialog() {
  const s = app.status;
  const d = $("#sysDialog");
  const row = (label, ok, okText = "Ready", badText = "Missing") =>
    `<li><span>${label}</span><span class="chip ${ok ? "ok" : "warn"}">${ok ? okText : badText}</span></li>`;
  d.innerHTML = s ? `
    <form method="dialog" class="dialog-body" id="sysForm">
      <div><h2 id="sysTitle">System</h2>
      <p class="hint" style="margin-top:6px">Speech recognition and translation run on this computer. The question model (Gemini, or a local model through Ollama) is used only for questions and name spellings, never for subtitles.</p></div>
      <ul class="status-list">
        ${row(`Speech recognition (Whisper ${esc(s.asr.model)})`, s.asr.ready, "Ready", s.asr.available.length ? "Other sizes only" : "Not downloaded")}
        ${Object.entries(s.mt).map(([l, ok]) => row(`Translation ${esc(s.langs[l].name)} → English`, ok)).join("")}
        ${row("Transcript search embeddings", s.embeddings, "Ready", "Keyword search only")}
        ${s.llm.mode !== "ollama" ? row("Questions: Gemini", s.llm.gemini_key, "Key set", "No key") : ""}
        ${s.llm.mode !== "gemini" ? row(`Questions: local model (Ollama ${esc(s.llm.ollama.model)})`, s.llm.ollama.ready, s.llm.mode === "auto" && s.llm.gemini_key ? "Ready as backup" : "Ready", "Not running") : ""}
      </ul>
      ${s.llm.available ? `<p class="hint">Questions are answered by ${esc(s.llm.provider)} (${esc(s.llm.model)})${s.llm.local ? ". On this CPU a local answer takes about half a minute." : "."}</p>` : `<p class="note-box">No question model is reachable, so questions get rule-based answers. Add a Gemini key below, or start Ollama with <code>ollama pull ${esc(s.llm.ollama.model)}</code>.</p>`}
      ${!s.asr.ready ? `<p class="note-box">Download the speech model once with <code>python scripts/setup_models.py</code> (needs internet), then restart the server.</p>` : ""}
      <label class="field"><span>Gemini API key</span>
        <input class="input" id="keyInput" type="password" autocomplete="off" placeholder="${s.llm.gemini_key ? "A key is set — paste a new one to replace it" : "Paste your key"}">
      </label>
      <label style="display:flex;gap:8px;align-items:center;font-size:14px"><input type="checkbox" id="keyRemember" checked> Save the key in <code>.env</code> on this computer</label>
      <p id="keyResult" class="hint" aria-live="polite"></p>
    </form>
    <div class="dialog-foot">
      <button class="btn ghost" id="keyTest" type="button" ${s.llm.gemini_key ? "" : "disabled"}>Test key</button>
      <button class="btn" id="keySave" type="button">Save key</button>
      <button class="btn primary" id="sysClose" type="button">Done</button>
    </div>` : `<div class="dialog-body"><h2>Server offline</h2><p>Start it with <code>python -m touchline.server</code>.</p></div>
    <div class="dialog-foot"><button class="btn primary" id="sysClose">Close</button></div>`;
  d.showModal();
  $("#sysClose", d).onclick = () => d.close();
  const save = $("#keySave", d);
  if (save) {
    save.onclick = async () => {
      const key = $("#keyInput", d).value.trim();
      if (!key) { $("#keyResult", d).textContent = "Paste a key first."; return; }
      await api.setKey(key, $("#keyRemember", d).checked);
      $("#keyResult", d).textContent = "Key saved. Testing…";
      const t = await api.testKey();
      $("#keyResult", d).textContent = t.ok ? `Key works (${t.model}).` : `The key was saved, but the test failed: ${t.error}`;
      await refreshStatus();
      $("#keyTest", d).disabled = false;
    };
    $("#keyTest", d).onclick = async () => {
      $("#keyResult", d).textContent = "Testing…";
      const t = await api.testKey();
      $("#keyResult", d).textContent = t.ok ? `Key works (${t.model}).` : `Test failed: ${t.error}`;
    };
  }
}

// close open pop-over menus when clicking elsewhere
document.addEventListener("click", (e) => {
  document.querySelectorAll("details.menu[open]").forEach((d) => { if (!d.contains(e.target)) d.removeAttribute("open"); });
});
$("#sysBtn").addEventListener("click", async () => { await refreshStatus(); sysDialog(); });
window.addEventListener("hashchange", route);
refreshStatus().then(route);
export { toast };
