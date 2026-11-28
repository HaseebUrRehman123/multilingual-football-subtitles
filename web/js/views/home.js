import { api } from "../api.js";
import { esc, fmtDate, fmtT, icons, toast } from "../ui.js";

const LANG_NAMES = { es: "Spanish", fr: "French", de: "German", it: "Italian", ar: "Arabic" };

// Verbatim system outputs on the dev scripts (simulated recognition errors), not hand-polished.
// "plain" is what plain machine translation produces from the same recognised text.
const EXAMPLES = [
  { code: "ES", lang: "es", bug: ["RMA", "FCB", "#f4f4f4", "#a50044"], min: "21'",
    orig: "Gol, golazo de <mark>Mbapé</mark>, la clava en la escuadra, uno a cero.",
    plain: "Gol, Mbapé's punch, nail it to the squadron, one to zero.",
    en: ["Goal, stunning goal of <span class='nm'>Mbappé</span>,", "fires it in the top corner, one to zero."] },
  { code: "AR", lang: "ar", bug: ["AHL", "ZAM", "#e30613", "#ffffff"], min: "51'",
    orig: "جول تريزيجيه حطها في المقص واحد صفر للاهلي",
    plain: "Jules Trixie dropped it in the scissors, one zero for my family.",
    en: ["Goal <span class='nm'>Trezeguet</span> puts it top", "corner one-nil for <span class='nm'>Al Ahly</span>"] },
  { code: "DE", lang: "de", bug: ["FCB", "BVB", "#dc052d", "#fde100"], min: "80'",
    orig: "Elfmeter für Bayern, Anton bringt Luis <mark>Diaz</mark> im Strafraum zu Fall.",
    plain: "Penalty for Bavaria, Anton brings Luis Diaz down in the penalty room.",
    en: ["Penalty for <span class='nm'>Bayern</span>, <span class='nm'>Anton</span> will bring", "<span class='nm'>Luis Díaz</span> down in penalty area."] },
  { code: "IT", lang: "it", bug: ["INT", "JUV", "#0068a8", "#ffffff"], min: "13'",
    orig: "<mark>Barela</mark> verticalizza per <mark>Turam</mark>, anticipato da Bremer.",
    plain: "Barela verticalizes for Turam, anticipated by Bremer.",
    en: ["<span class='nm'>Barella</span> plays it forward per <span class='nm'>Thuram</span>,", "beaten to the ball from <span class='nm'>Bremer</span>."] },
  { code: "FR", lang: "fr", bug: ["PSG", "OM", "#004170", "#2faee0"], min: "15'",
    orig: "<mark>Vitigna</mark> trouve <mark>Dembelé</mark> sur le côté droit, il élimine <mark>Murilo</mark>.",
    plain: "Vitigna finds Dembelé on the right side, it eliminates Murilo.",
    en: ["<span class='nm'>Vitinha</span> finds <span class='nm'>Dembélé</span> on the", "right side, it gets past <span class='nm'>Murillo</span>."] },
];
const DEMOS = [
  { lang: "es", native: "Español", fx: "Real Madrid v Barcelona" },
  { lang: "fr", native: "Français", fx: "PSG v Marseille" },
  { lang: "de", native: "Deutsch", fx: "Bayern v Dortmund" },
  { lang: "it", native: "Italiano", fx: "Inter v Juventus" },
  { lang: "ar", native: "العربية", fx: "Al Ahly v Zamalek" },
];

export async function renderHome(main) {
  main.innerHTML = `
    <section class="hero">
      <div>
        <h1>Foreign commentary, English subtitles, as it happens.</h1>
        <p class="lede">Touchline listens to Arabic, Spanish, French, German or Italian commentary, fixes player names from your lineup before translating, and subtitles it in English within seconds. Ask what you missed at any time.</p>
        <div class="hero-actions">
          <a class="btn primary" href="#/new">Set up a match</a>
          <a class="btn" href="#demos">Try a demo match</a>
        </div>
      </div>
      <div class="broadcast" id="heroStage" role="img" aria-label="Examples of commentary in five languages with English subtitles">
        <div class="scorebug" id="heroBug" aria-hidden="true"></div>
        <div class="demo-note" id="heroNote"></div>
        <div class="hero-caption" id="heroCap">
          <div class="orig" id="heroOrig" dir="auto"></div>
          <div class="subs" id="heroSubs"></div>
        </div>
        <div class="lang-dots" id="heroDots">${EXAMPLES.map((e, i) => `<button type="button" data-i="${i}" aria-label="${LANG_NAMES[e.lang]} example">${e.code}</button>`).join("")}</div>
      </div>
    </section>
    <section class="steps-strip" aria-label="How it works">
      <div><b>1. Tell it who is playing</b><p>Type, paste or upload both lineups. Those names are what Touchline listens for.</p></div>
      <div><b>2. Play the match</b><p>A recording, a stream in another tab, or the TV through your microphone. Recognition and translation stay on this computer.</p></div>
      <div><b>3. Read and ask</b><p>Two steady lines of English. Ask "who scored?" and get an answer with the moment it was said.</p></div>
    </section>
    <section id="demos" aria-labelledby="demoTitle">
      <div class="section-head"><div><h2 id="demoTitle">Try a demo match</h2>
        <p class="hint" style="margin-top:4px">Scripted commentary run through the real pipeline. No audio or setup needed.</p></div></div>
      <div class="demos">${DEMOS.map((d) => `<button type="button" class="demo-card" data-lang="${d.lang}">
        <span class="native" lang="${d.lang}" ${d.lang === "ar" ? 'dir="rtl"' : ""}>${d.native}</span>
        <span class="fx">${d.fx}</span><span class="go">Open demo</span></button>`).join("")}</div>
    </section>
    <section aria-labelledby="fxTitle">
      <div class="section-head">
        <h2 id="fxTitle">Your matches</h2>
        <a class="btn small" href="#/new">${icons.cross} New match</a>
      </div>
      <div id="fx"><p class="muted">Loading…</p></div>
    </section>`;

  // ---- hero: one orchestrated loop through the five languages
  let i = 0, timer = null;
  const cap = main.querySelector("#heroCap");
  function show(k) {
    const e = EXAMPLES[k];
    main.querySelector("#heroBug").innerHTML = `
      <span class="sb-team"><i style="background:${e.bug[2]}"></i>${e.bug[0]}</span>
      <span class="sb-score">1<span>-</span>0</span>
      <span class="sb-team">${e.bug[1]}<i class="r" style="background:${e.bug[3]}"></i></span>
      <span class="sb-clock">${e.min}</span><span class="sb-live">LIVE</span><span class="sb-lang">${e.code}</span>`;
    main.querySelector("#heroNote").innerHTML = `<span class="muted">Plain translation:</span><br>&ldquo;${e.plain}&rdquo;`;
    const orig = main.querySelector("#heroOrig");
    orig.innerHTML = e.orig;
    orig.lang = e.lang;
    main.querySelector("#heroSubs").innerHTML = e.en.map((l) => `<div class="ln">${l}</div>`).join("");
    main.querySelectorAll("#heroDots button").forEach((b) => b.setAttribute("aria-pressed", +b.dataset.i === k));
  }
  function next(k) {
    cap.classList.add("swap");
    setTimeout(() => { i = k; show(i); cap.classList.remove("swap"); }, 420);
  }
  show(0);
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!reduce) timer = setInterval(() => next((i + 1) % EXAMPLES.length), 5200);
  main.querySelector("#heroDots").addEventListener("click", (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    clearInterval(timer);
    next(+b.dataset.i);
  });

  // ---- demo matches
  main.querySelector(".demos").addEventListener("click", async (ev) => {
    const b = ev.target.closest(".demo-card");
    if (!b || b.getAttribute("aria-busy") === "true") return;
    b.setAttribute("aria-busy", "true");
    b.querySelector(".go").textContent = "Translating the commentary…";
    try {
      const m = await api.demo(b.dataset.lang);
      location.hash = `#/match/${m.id}`;
    } catch (e) {
      toast(e.message, "error");
      b.removeAttribute("aria-busy");
      b.querySelector(".go").textContent = "Open demo";
    }
  });

  // ---- fixtures
  const fx = main.querySelector("#fx");
  let matches = [];
  try { matches = await api.matches(); } catch (e) { fx.innerHTML = `<p class="muted">${esc(e.message)}</p>`; return () => clearInterval(timer); }
  if (!matches.length) {
    fx.innerHTML = `<div class="empty"><h3>No matches yet</h3><p>Set up your first match: pick the commentary language, enter both lineups, then play a recording or a live stream.</p>
      <p style="margin-top:16px"><a class="btn primary" href="#/new">Set up a match</a></p></div>`;
    return () => clearInterval(timer);
  }
  fx.innerHTML = `
    <table class="fixtures">
      <thead><tr><th>Match</th><th>Commentary</th><th class="hide-s">Subtitled</th><th class="hide-s">Created</th><th>Status</th><th><span class="vh">Actions</span></th></tr></thead>
      <tbody>${matches.map((m) => `
        <tr class="row" data-id="${m.id}" tabindex="0">
          <td class="fx-teams">${esc(m.home)}<span class="vs">v</span>${esc(m.away)}</td>
          <td>${LANG_NAMES[m.lang] || m.lang}</td>
          <td class="hide-s num">${m.n_segments ? `${fmtT(m.duration || 0)} <span class="muted">(${m.n_segments} lines)</span>` : '<span class="muted">Not started</span>'}</td>
          <td class="hide-s muted">${fmtDate(m.created)}</td>
          <td>${m.source === "demo" ? '<span class="chip warn">Demo</span>' : m.status === "live" ? '<span class="chip live">Live</span>' : m.n_segments ? '<span class="chip">Paused</span>' : '<span class="chip">Ready</span>'}</td>
          <td style="text-align:right;white-space:nowrap">
            <a class="btn small ghost" href="#/match/${m.id}/edit" data-stop>Edit setup</a>
            <button class="btn small ghost icon-btn danger" data-del="${m.id}" aria-label="Delete ${esc(m.home)} v ${esc(m.away)}">${icons.trash}</button>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`;
  fx.addEventListener("click", async (e) => {
    const del = e.target.closest("[data-del]");
    if (del) {
      e.stopPropagation();
      if (!confirm("Delete this match and its transcript?")) return;
      await api.deleteMatch(del.dataset.del);
      toast("Match deleted");
      del.closest("tr").remove();
      return;
    }
    if (e.target.closest("[data-stop]")) return;
    const row = e.target.closest("tr.row");
    if (row) location.hash = `#/match/${row.dataset.id}`;
  });
  fx.addEventListener("keydown", (e) => {
    const row = e.target.closest("tr.row");
    if (row && e.key === "Enter") location.hash = `#/match/${row.dataset.id}`;
  });
  return () => clearInterval(timer);
}
