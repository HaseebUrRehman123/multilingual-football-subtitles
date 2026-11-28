import { api } from "../api.js";
import { $, $$, esc } from "../ui.js";

const LANGS = [["es", "Spanish"], ["fr", "French"], ["de", "German"], ["it", "Italian"], ["ar", "Arabic"]];
const CAT = { goal: "Goal", yellow: "Yellow card", red: "Red card", penalty: "Penalty", sub: "Substitution", offside: "Offside",
  var: "VAR", save: "Save", corner: "Corner", freekick: "Free kick", foul: "Foul", chance: "Chance", injury: "Injury",
  halftime: "Half-time", fulltime: "Full-time", kickoff: "Kick-off", general: "Term" };

export async function renderGlossary(main) {
  let lang = "es", rows = [], q = "";
  main.innerHTML = `
    <div class="page-head">
      <div><h1 style="font-size:clamp(30px,3.6vw,44px)">Football glossary</h1>
      <p class="lede">Terms and slang that general translators get wrong. Touchline recognises them in the commentary before translation and puts the right English in the subtitle. Moments such as goals and cards also feed the match timeline.</p></div>
      <div class="seg" role="group" aria-label="Language" id="langSeg">${LANGS.map(([c, n]) => `<button type="button" data-l="${c}">${n}</button>`).join("")}</div>
    </div>
    <label class="field" style="max-width:420px;margin-bottom:16px"><span>Search</span><input class="input" id="gq" placeholder="Search a term or its English meaning"></label>
    <div id="gt"></div>`;

  async function load() {
    $$("#langSeg button", main).forEach((b) => b.setAttribute("aria-pressed", b.dataset.l === lang));
    rows = await api.glossary(lang);
    draw();
  }
  function draw() {
    const f = q.toLowerCase();
    const list = rows.filter((r) => !f || r.en.toLowerCase().includes(f) || r.terms.some((t) => t.toLowerCase().includes(f)));
    $("#gt", main).innerHTML = `<p class="hint" style="margin-bottom:8px">${list.length} of ${rows.length} entries</p>
      <table class="gloss"><thead><tr><th>Commentator says</th><th>Subtitle says</th><th>Kind</th></tr></thead>
      <tbody>${list.map((r) => `<tr><td class="terms" dir="auto" lang="${lang}">${r.terms.map((t) => `<span>${esc(t)}</span>`).join("")}${r.note ? `<div class="hint">${esc(r.note)}</div>` : ""}</td>
        <td>${esc(r.en)}</td><td><span class="cat ${r.cat}">${CAT[r.cat] || r.cat}</span></td></tr>`).join("")}</tbody></table>`;
  }
  $("#langSeg", main).addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { lang = b.dataset.l; load(); } });
  $("#gq", main).addEventListener("input", (e) => { q = e.target.value; draw(); });
  await load();
}
