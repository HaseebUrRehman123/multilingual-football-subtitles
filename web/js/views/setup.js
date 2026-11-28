// Match setup: language -> teams & lineups (type / paste / upload / built-in shortcut) -> audio source.
import { api } from "../api.js";
import { $, $$, esc, icons, inkOn, shortName, toast } from "../ui.js";

const LANGS = [
  { code: "es", native: "Español", en: "Spanish" },
  { code: "fr", native: "Français", en: "French" },
  { code: "de", native: "Deutsch", en: "German" },
  { code: "it", native: "Italiano", en: "Italian" },
  { code: "ar", native: "العربية", en: "Arabic", note: "Dialect commentary is the hardest case; expect more recognition errors." },
];
const POS = ["", "GK", "DF", "MF", "FW"];
const SOURCES = [
  { id: "file", icon: icons.file, title: "Recorded match", text: "Play a video or audio file in Touchline. Subtitles stay in sync, and rewinding replays them." },
  { id: "tab", icon: icons.tab, title: "Stream in another tab", text: "Share a browser tab that is playing the match. Tick “Share tab audio” when Chrome asks." },
  { id: "mic", icon: icons.mic, title: "Microphone", text: "Listen to a TV or radio in the room. Works with any source, but room noise lowers accuracy." },
];

const blankTeam = () => ({ name: "", short: "", color: "", accent: "", coach: "", aliases: [], players: [] });

export async function renderSetup(main, params) {
  const editing = !!params.id;
  const st = { step: 1, lang: null, home: blankTeam(), away: blankTeam(), referee: "", competition: "", source: "file", title: "", terms: "" };
  let builtins = [];
  try { builtins = await api.teams(); } catch { /* shortcut list is optional */ }
  if (editing) {
    const m = await api.match(params.id);
    st.lang = m.lang;
    st.source = m.source || "file";
    for (const side of ["home", "away"]) Object.assign(st[side], blankTeam(), m.setup[side] || {});
    st.referee = m.setup.referee || "";
    st.competition = m.setup.competition || "";
    st.terms = (m.setup.terms || []).map((t) => `${t.term} = ${t.en}`).join("\n");
    st.step = 2;
  }
  st.home.color ||= "#EEF2EA";
  st.away.color ||= "#E5383B";

  main.innerHTML = `
    <div class="setup">
      <div class="page-head" style="margin-bottom:0">
        <div><h1 style="font-size:clamp(30px,3.6vw,44px)">${editing ? "Edit match setup" : "Set up a match"}</h1>
        <p class="lede">Names you enter here are what the system listens for. Players, nicknames and the referee all help.</p></div>
      </div>
      <nav class="steps" aria-label="Setup steps">
        <button type="button" data-step="1"><span class="n">1</span>Commentary language</button>
        <button type="button" data-step="2"><span class="n">2</span>Teams and lineups</button>
        <button type="button" data-step="3"><span class="n">3</span>Audio source</button>
      </nav>
      <section id="stepBody"></section>
      <div class="setup-foot">
        <button class="btn ghost" id="back" type="button">Back</button>
        <div class="summary" id="summary"></div>
        <button class="btn primary" id="next" type="button">Continue</button>
      </div>
    </div>`;

  const body = $("#stepBody", main);

  function header() {
    $$(".steps button", main).forEach((b) => {
      const n = +b.dataset.step;
      b.toggleAttribute("aria-current", false);
      if (n === st.step) b.setAttribute("aria-current", "step");
      b.classList.toggle("done", n < st.step);
    });
    $("#back", main).style.visibility = st.step > 1 ? "visible" : "hidden";
    $("#next", main).textContent = st.step === 3 ? (editing ? "Save and open match" : "Create match") : "Continue";
    const nPlayers = st.home.players.length + st.away.players.length;
    $("#summary", main).innerHTML = [
      st.lang ? `<span class="chip">${LANGS.find((l) => l.code === st.lang).en} commentary</span>` : "",
      st.home.name || st.away.name ? `<span class="chip">${esc(st.home.name || "Home")} v ${esc(st.away.name || "Away")}</span>` : "",
      nPlayers ? `<span class="chip">${nPlayers} names</span>` : "",
    ].join("");
  }

  // ---------------------------------------------------------------- step 1
  function step1() {
    body.innerHTML = `<div class="panel-pad">
      <h2>Which language is the commentary in?</h2>
      <div class="langs" role="group" aria-label="Commentary language">
        ${LANGS.map((l) => `
          <button type="button" class="lang" data-lang="${l.code}" aria-pressed="${st.lang === l.code}">
            <span class="native" lang="${l.code}" ${l.code === "ar" ? 'dir="rtl"' : ""}>${l.native}</span>
            <span><span class="en">${l.en}</span>${l.note ? `<br><span class="note">${l.note}</span>` : ""}</span>
          </button>`).join("")}
      </div></div>`;
    $$(".lang", body).forEach((b) => b.addEventListener("click", () => {
      st.lang = b.dataset.lang;
      $$(".lang", body).forEach((x) => x.setAttribute("aria-pressed", x === b));
      header();
    }));
  }

  // ---------------------------------------------------------------- step 2
  function step2() {
    body.innerHTML = `<div class="panel-pad">
      <div class="drop" id="fileDrop" tabindex="0" role="button" aria-label="Upload a lineup file for both teams">
        ${icons.upload} <strong>Upload a lineup file</strong> for both teams (CSV, JSON or text), or fill in each team below.
        <span class="hint" style="display:block;margin-top:4px">CSV columns: team, number, name, position, role, aliases.
        <a href="#" id="tplLink">Download a template</a></span>
        <input type="file" id="fileInput" accept=".csv,.json,.txt" hidden>
      </div>
      <div class="teams">${["home", "away"].map(teamCard).join("")}</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:20px">
        <label class="field"><span>Referee (optional)</span><input class="input" id="referee" value="${esc(st.referee)}" placeholder="e.g. Felix Brych"></label>
        <label class="field"><span>Competition (optional)</span><input class="input" id="competition" value="${esc(st.competition)}" placeholder="e.g. LaLiga, matchday 12"></label>
      </div>
      <details class="terms-box" ${st.terms ? "open" : ""}>
        <summary>Words this commentator uses (optional)</summary>
        <p class="hint">Local nicknames or slang the built-in glossary may not know, one per line as <code>term = English</code>.
        They are recognised and protected through translation for this match only.</p>
        <textarea class="textarea" id="terms" dir="auto" placeholder="el Pistolero = the Gunslinger&#10;la Pulga = the Flea&#10;الفرعون المصري = the Egyptian King">${esc(st.terms)}</textarea>
      </details></div>`;
    for (const side of ["home", "away"]) wireTeam(side);
    $("#referee", body).oninput = (e) => { st.referee = e.target.value; };
    $("#competition", body).oninput = (e) => { st.competition = e.target.value; };
    $("#terms", body).oninput = (e) => { st.terms = e.target.value; };
    const drop = $("#fileDrop", body), input = $("#fileInput", body);
    drop.addEventListener("click", (e) => { if (e.target.id !== "tplLink") input.click(); });
    drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
    drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("over"));
    drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); if (e.dataTransfer.files[0]) loadFile(e.dataTransfer.files[0]); });
    input.addEventListener("change", () => input.files[0] && loadFile(input.files[0]));
    $("#tplLink", body).addEventListener("click", (e) => {
      e.preventDefault(); e.stopPropagation();
      const csv = "team,number,name,position,role,aliases\nReal Madrid,1,Thibaut Courtois,GK,player,\nReal Madrid,10,Kylian Mbappé,FW,player,KM10\nReal Madrid,,Xabi Alonso,,coach,\nFC Barcelona,10,Lamine Yamal,FW,player,Yamal\nFC Barcelona,8,Pedri,MF,bench,\n,,Felix Brych,,referee,\n";
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      a.download = "lineup-template.csv"; a.click();
    });
  }

  async function loadFile(file) {
    try {
      const res = await api.parseUpload(file);
      for (const side of ["home", "away"]) {
        if (res[side]) {
          const t = res[side];
          st[side].name = t.name || st[side].name;
          st[side].coach = t.coach || st[side].coach;
          st[side].players = (t.players || []).map(normPlayer);
        }
      }
      if (res.referee) st.referee = res.referee;
      toast(`Loaded ${st.home.players.length + st.away.players.length} names from ${file.name}`);
      step2(); header();
    } catch (e) { toast(e.message, "error"); }
  }

  const normPlayer = (p) => ({ name: p.name || "", number: p.number ?? "", position: p.position || "", bench: !!p.bench, aliases: p.aliases || [] });

  function teamCard(side) {
    const t = st[side];
    return `<article class="team" id="team-${side}" style="--kit:${esc(t.color)}">
      <div class="team-head">
        <label class="field picker"><span>${side === "home" ? "Home team" : "Away team"}</span>
          <input class="input" data-f="name" value="${esc(t.name)}" placeholder="Type a team name or pick a shortcut" autocomplete="off" aria-autocomplete="list">
          <div class="picker-list" hidden></div>
        </label>
        <div class="kit"><label class="vh" for="kit-${side}">Kit colour</label><input type="color" id="kit-${side}" data-f="color" value="${esc(t.color)}" title="Kit colour"></div>
      </div>
      <div class="board" aria-label="Starting eleven on a tactics board">${boardHtml(t)}</div>
      <div class="lineup-tools">
        <button class="btn small" type="button" data-act="paste">Paste a lineup</button>
        <button class="btn small" type="button" data-act="add">${icons.cross} Add player</button>
        <button class="btn small ghost" type="button" data-act="clear" ${t.players.length ? "" : "disabled"}>Clear</button>
        <span class="hint" style="margin-left:auto">${t.players.filter((p) => !p.bench).length} starting, ${t.players.filter((p) => p.bench).length} on the bench</span>
      </div>
      <div class="paste" hidden>
        <textarea class="textarea" placeholder="One player per line, or a comma-separated list. Numbers, positions and [nicknames] are optional:&#10;1 Thibaut Courtois GK&#10;Vinícius Júnior (7) [Vini]&#10;Coach: Xabi Alonso&#10;Subs: Lunin 13, Ceballos 19"></textarea>
        <div style="display:flex;gap:8px"><button class="btn small primary" type="button" data-act="parse">Add these players</button><button class="btn small ghost" type="button" data-act="cancel">Cancel</button></div>
      </div>
      <table class="lineup">
        <thead><tr><th>No.</th><th>Name</th><th>Pos.</th><th>Also called</th><th>Bench</th><th></th></tr></thead>
        <tbody>${t.players.map((p, i) => playerRow(p, i)).join("")}</tbody>
      </table>
      <label class="field"><span>Coach</span><input class="input" data-f="coach" value="${esc(t.coach || "")}" placeholder="Optional"></label>
    </article>`;
  }

  function playerRow(p, i) {
    return `<tr data-i="${i}" class="${p.bench ? "bench-row" : ""}">
      <td class="no"><input class="input num" data-p="number" value="${esc(p.number ?? "")}" inputmode="numeric" aria-label="Shirt number"></td>
      <td><input class="input" data-p="name" value="${esc(p.name)}" aria-label="Player name"></td>
      <td class="pos"><select class="select" data-p="position" aria-label="Position">${POS.map((x) => `<option ${x === (p.position || "") ? "selected" : ""} value="${x}">${x || "—"}</option>`).join("")}</select></td>
      <td><input class="input" data-p="aliases" value="${esc((p.aliases || []).join(", "))}" placeholder="Nicknames" aria-label="Nicknames" dir="auto"></td>
      <td class="bench"><input type="checkbox" data-p="bench" ${p.bench ? "checked" : ""} aria-label="On the bench"></td>
      <td class="x"><button class="btn small ghost icon-btn" type="button" data-act="del" aria-label="Remove ${esc(p.name)}">${icons.x}</button></td>
    </tr>`;
  }

  function layoutStarters(players) {
    const xi = players.filter((p) => !p.bench && p.name).slice(0, 11);
    const has = xi.some((p) => p.position);
    const lines = { GK: [], DF: [], MF: [], FW: [] };
    xi.forEach((p, i) => {
      let pos = p.position;
      if (!has) pos = i === 0 ? "GK" : i <= 4 ? "DF" : i <= 7 ? "MF" : "FW";
      (lines[pos] || lines.MF).push(p);
    });
    const y = { GK: 88, DF: 68, MF: 46, FW: 22 };
    const out = [];
    for (const [k, arr] of Object.entries(lines)) {
      arr.forEach((p, i) => out.push({ p, x: ((i + 1) / (arr.length + 1)) * 100, y: y[k] }));
    }
    return out;
  }

  function boardHtml(t) {
    const spots = layoutStarters(t.players);
    if (!spots.length) return `<div class="board-empty">Add the starting eleven and they line up here.</div>`;
    const ink = inkOn(t.color);
    return spots.map(({ p, x, y }) => `<div class="disc" style="left:${x}%;top:${y}%;--kit:${esc(t.color)};--kit-ink:${ink}">
      <b>${esc(p.number || "")}</b><span>${esc(shortName(p.name))}</span></div>`).join("");
  }

  /** Built-in squads list more than eleven: start a 4-3-3 by position, bench the rest. */
  function pickEleven(players) {
    const need = { GK: 1, DF: 4, MF: 3, FW: 3 };
    const out = players.map((p) => ({ ...p, bench: true }));
    for (const p of out) if (need[p.position] > 0) { need[p.position]--; p.bench = false; }
    let missing = Object.values(need).reduce((a, b) => a + b, 0);
    for (const p of out) if (missing > 0 && p.bench && p.position !== "GK") { p.bench = false; missing--; }
    return [...out.filter((p) => !p.bench), ...out.filter((p) => p.bench)];
  }

  function refreshTeam(side) {
    const card = $(`#team-${side}`, body);
    card.outerHTML = teamCard(side);
    wireTeam(side);
    header();
  }

  function wireTeam(side) {
    const card = $(`#team-${side}`, body);
    const t = st[side];
    const nameInput = $('[data-f="name"]', card);
    const list = $(".picker-list", card);
    let active = -1;
    const showList = () => {
      const q = nameInput.value.trim().toLowerCase();
      const hits = builtins.filter((b) => !q || b.name.toLowerCase().includes(q) || (b.short || "").toLowerCase().includes(q)).slice(0, 8);
      if (!hits.length) { list.hidden = true; return; }
      list.innerHTML = hits.map((b, i) => `<button type="button" data-id="${b.id}" class="${i === active ? "active" : ""}">
        <span>${esc(b.name)}</span><small>${esc(b.league || "")} squad</small></button>`).join("") +
        `<p class="hint" style="padding:6px 10px">Shortcut squads may be out of date. Edit them freely.</p>`;
      list.hidden = false;
    };
    nameInput.addEventListener("focus", showList);
    nameInput.addEventListener("input", () => { t.name = nameInput.value; active = -1; showList(); header(); });
    nameInput.addEventListener("keydown", (e) => {
      const btns = $$("button", list);
      if (e.key === "ArrowDown") { active = Math.min(btns.length - 1, active + 1); showList(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { active = Math.max(0, active - 1); showList(); e.preventDefault(); }
      else if (e.key === "Enter" && active >= 0 && btns[active]) { e.preventDefault(); btns[active].click(); }
      else if (e.key === "Escape") list.hidden = true;
    });
    nameInput.addEventListener("blur", () => setTimeout(() => { list.hidden = true; }, 150));
    list.addEventListener("mousedown", (e) => e.preventDefault());
    list.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-id]");
      if (!b) return;
      const team = builtins.find((x) => x.id === b.dataset.id);
      Object.assign(t, {
        name: team.name, short: team.short || "", color: team.color, accent: team.accent || "", coach: team.coach || "",
        aliases: team.ar ? [team.ar] : [],
        players: pickEleven(team.players.map(normPlayer)),
      });
      list.hidden = true;
      refreshTeam(side);
    });
    $('[data-f="color"]', card).addEventListener("input", (e) => {
      t.color = e.target.value;
      card.style.setProperty("--kit", t.color);
      $(".board", card).innerHTML = boardHtml(t);
    });
    $('[data-f="coach"]', card).addEventListener("input", (e) => { t.coach = e.target.value; });
    const paste = $(".paste", card);
    card.addEventListener("click", async (e) => {
      const act = e.target.closest("[data-act]")?.dataset.act;
      if (!act) return;
      if (act === "paste") { paste.hidden = false; $("textarea", paste).focus(); }
      if (act === "cancel") paste.hidden = true;
      if (act === "add") { t.players.push(normPlayer({ bench: t.players.filter((p) => !p.bench).length >= 11 })); refreshTeam(side); $(`#team-${side} tbody tr:last-child [data-p="name"]`, body)?.focus(); }
      if (act === "clear") { t.players = []; refreshTeam(side); }
      if (act === "del") { t.players.splice(+e.target.closest("tr").dataset.i, 1); refreshTeam(side); }
      if (act === "parse") {
        const text = $("textarea", paste).value;
        if (!text.trim()) return;
        const res = await api.parsePlayers(text);
        const names = new Set(t.players.map((p) => p.name.toLowerCase()));
        res.players.forEach((p) => { if (!names.has(p.name.toLowerCase())) t.players.push(normPlayer(p)); });
        if (res.coach) t.coach = res.coach;
        toast(`Added ${res.players.length} players`);
        refreshTeam(side);
      }
    });
    $("tbody", card).addEventListener("input", (e) => {
      const tr = e.target.closest("tr"), f = e.target.dataset.p;
      if (!tr || !f) return;
      const p = t.players[+tr.dataset.i];
      if (f === "aliases") p.aliases = e.target.value.split(",").map((s) => s.trim()).filter(Boolean);
      else if (f === "bench") { p.bench = e.target.checked; tr.classList.toggle("bench-row", p.bench); }
      else p[f] = e.target.value;
      $(".board", card).innerHTML = boardHtml(t);
    });
    $("tbody", card).addEventListener("change", (e) => {
      if (e.target.dataset.p === "bench" || e.target.dataset.p === "position") $(".board", card).innerHTML = boardHtml(t);
    });
  }

  // ---------------------------------------------------------------- step 3
  function step3() {
    body.innerHTML = `<div class="panel-pad">
      <h2>Where will the commentary come from?</h2>
      <div class="sources" role="group" aria-label="Audio source">
        ${SOURCES.map((s) => `<button type="button" class="source" data-src="${s.id}" aria-pressed="${st.source === s.id}">
          ${s.icon}<h3>${s.title}</h3><p>${s.text}</p></button>`).join("")}
      </div>
      <p class="hint">You can switch the source later from the match screen. Speech recognition and translation run on this computer.</p>
      <h2 style="margin-top:8px">Check before kick-off</h2>
      <div class="review">${["home", "away"].map((side) => {
        const t = st[side];
        const xi = t.players.filter((p) => p.name.trim() && !p.bench), bench = t.players.filter((p) => p.name.trim() && p.bench);
        return `<div class="review-card"><h3><span class="kit-dot" style="background:${esc(t.color)};height:18px"></span>${esc(t.name || side)}</h3>
          <span class="hint">${xi.length} starting, ${bench.length} on the bench${t.coach ? `, coach ${esc(t.coach)}` : ""}</span>
          <ul>${xi.map((p) => `<li>${esc(p.number || "")} ${esc(p.name)}</li>`).join("")}</ul></div>`;
      }).join("")}
        <div class="review-card"><h3>Commentary</h3>
          <span>${LANGS.find((l) => l.code === st.lang)?.en || "?"}${st.lang === "ar" ? ". Arabic spellings of every name are added automatically, and you can add your own under Also called." : ""}</span>
          ${st.referee ? `<span class="hint">Referee: ${esc(st.referee)}</span>` : ""}
          ${st.competition ? `<span class="hint">${esc(st.competition)}</span>` : ""}
        </div>
        <div class="review-card"><h3>Extra words</h3>
          <span class="hint">${st.terms.trim() ? `${st.terms.trim().split("\n").filter((l) => l.includes("=")).length} match-specific terms, on top of the built-in football glossary` : "Only the built-in football glossary. You can add match-specific terms in step 2."}</span>
        </div>
      </div>
    </div>`;
    $$(".source", body).forEach((b) => b.addEventListener("click", () => {
      st.source = b.dataset.src;
      $$(".source", body).forEach((x) => x.setAttribute("aria-pressed", x === b));
    }));
  }

  function validate() {
    if (st.step === 1 && !st.lang) return "Choose the commentary language.";
    if (st.step === 2) {
      if (!st.home.name.trim() || !st.away.name.trim()) return "Enter both team names.";
      if (!st.home.players.some((p) => p.name.trim()) && !st.away.players.some((p) => p.name.trim()))
        return "Add at least a few player names. They are what the system listens for.";
    }
    return null;
  }

  function show() {
    header();
    [null, step1, step2, step3][st.step]();
    window.scrollTo({ top: 0 });
  }

  $(".steps", main).addEventListener("click", (e) => {
    const b = e.target.closest("[data-step]");
    if (!b) return;
    const n = +b.dataset.step;
    const cur = st.step;
    for (let s = cur; s < n; s++) {
      st.step = s;
      const err = validate();
      if (err) { st.step = cur; toast(err, "error"); return; }
    }
    st.step = n; show();
  });
  $("#back", main).addEventListener("click", () => { st.step = Math.max(1, st.step - 1); show(); });
  $("#next", main).addEventListener("click", async () => {
    const err = validate();
    if (err) { toast(err, "error"); return; }
    if (st.step < 3) { st.step++; show(); return; }
    const clean = (t) => ({ ...t, players: t.players.filter((p) => p.name.trim()) });
    const payload = { lang: st.lang, home: clean(st.home), away: clean(st.away), referee: st.referee, competition: st.competition, source: st.source,
      terms: st.terms.split("\n").filter((l) => l.includes("=")) };
    const btn = $("#next", main);
    btn.disabled = true;
    try {
      const m = editing ? await api.updateMatch(params.id, payload) : await api.createMatch(payload);
      toast(editing ? "Setup saved" : "Match created");
      location.hash = `#/match/${m.id}?source=${st.source}`;
    } catch (e) { toast(e.message, "error"); btn.disabled = false; }
  });

  show();
}
