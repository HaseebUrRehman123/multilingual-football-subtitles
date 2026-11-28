import { api } from "../api.js";
import { $, $$, esc } from "../ui.js";

const LN = { es: "Spanish", fr: "French", de: "German", it: "Italian", ar: "Arabic" };
const ORDER = ["ar", "de", "es", "fr", "it"];
const pct = (v) => (v == null ? "–" : (100 * v).toFixed(1) + "%");
const num = (v, d = 1) => (v == null ? "–" : Number(v).toFixed(d));

export async function renderEval(main) {
  main.innerHTML = `<div class="page-head"><div><h1 style="font-size:clamp(30px,3.6vw,44px)">Evaluation</h1>
    <p class="lede">How well each stage works in each language, measured by the evaluation harness.</p></div>
    <div class="seg" role="group" aria-label="Test set" id="splitSeg"></div></div><div id="ev"></div>`;
  const box = $("#ev", main);
  const r = await api.evalResults();
  if (!r.available) {
    box.innerHTML = `<div class="empty"><h3>No results yet</h3><p>Run the evaluation harness, then reload this page:</p>
      <p style="margin-top:10px"><code>python -m eval.run --text --rag --pipeline</code></p></div>`;
    return;
  }
  const splits = r.splits || { test: { languages: r.languages, rag: r.rag, rag_local: r.rag_local } };
  let split = splits.test ? "test" : "dev";
  $("#splitSeg", main).innerHTML = Object.keys(splits).sort((a, b) => (a === "test" ? -1 : 1))
    .map((k) => `<button type="button" data-s="${k}">${k === "test" ? "Held-out test set" : "Development set"}</button>`).join("");
  $("#splitSeg", main).addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { split = b.dataset.s; draw(); } });

  function draw() {
    $$("#splitSeg button", main).forEach((b) => b.setAttribute("aria-pressed", b.dataset.s === split));
    const S = splits[split] || {};
    const L = S.languages || {};
    const langs = ORDER.filter((l) => L[l] && L[l].chrf_system != null);
    const hasAudio = langs.some((l) => L[l].wer_plain != null);
    const hasPipe = langs.some((l) => L[l].pipeline_cues != null);
    const rag = S.rag;
    box.innerHTML = `
      <p class="hint" style="margin-bottom:12px">${split === "test"
        ? "Held-out matches, written after the glossary was frozen and never used for tuning. These are the headline numbers."
        : "Matches used while building the glossary and corrector. Scores here are optimistic."}
        Generated ${esc(r.generated || "")}.</p>
      ${hasAudio ? "" : `<p class="note-box" style="margin-bottom:18px">Speech recognition and real-time delay need the Whisper model (<code>python -m eval.run --audio</code>). Until then, recognition errors are simulated: misspelled names, lost accents and Arabic letter variants written into each script.</p>`}
      <div class="metrics">
        <section class="metric-block"><h3>Name accuracy</h3>
          <table class="etable"><thead><tr><th>Language</th><th>Mentions</th><th>ASR output</th><th>After correction</th><th>English, plain MT</th><th>English, Touchline</th></tr></thead>
          <tbody>${langs.map((l) => `<tr><td>${LN[l]}</td><td>${L[l].names_total}</td><td>${pct(L[l].names_raw)}</td><td>${pct(L[l].names_fixed)}</td><td class="worse">${pct(L[l].names_en_plain)}</td><td class="better">${pct(L[l].names_en)}</td></tr>`).join("")}</tbody></table>
          <p class="hint">Share of name mentions spelled exactly as in the lineup. Wrong corrections: ${langs.map((l) => `${LN[l]} ${L[l].false_fixes ?? "–"}`).join(", ")}.</p></section>
        <section class="metric-block"><h3>Translation quality (chrF++)</h3>
          <table class="etable"><thead><tr><th>Language</th><th>Plain MT</th><th>+ names & glossary</th><th>Plain MT on ASR</th><th>Touchline on ASR</th><th>Whisper translate</th></tr></thead>
          <tbody>${langs.map((l) => `<tr><td>${LN[l]}</td><td>${num(L[l].chrf_gold_plain)}</td><td>${num(L[l].chrf_gold_gloss)}</td><td class="worse">${num(L[l].chrf_asr_plain)}</td><td class="better">${num(L[l].chrf_system)}</td><td>${num(L[l].chrf_whisper)}</td></tr>`).join("")}</tbody></table>
          <p class="hint">Higher is better. The first two columns translate the reference transcript; the last three translate recognition output. BLEU is in the report.</p></section>
        ${hasPipe ? `<section class="metric-block"><h3>Live pipeline in every language</h3>
          <table class="etable"><thead><tr><th>Language</th><th>Subtitles</th><th>All within 2 lines</th><th>chrF++ streamed</th><th>Glossary</th><th>MT median / p95</th></tr></thead>
          <tbody>${langs.map((l) => `<tr><td>${LN[l]}</td><td>${L[l].pipeline_cues ?? "–"}</td><td class="${L[l].pipeline_max_two_lines ? "better" : "worse"}">${L[l].pipeline_max_two_lines ? "Yes" : "No"}</td><td>${num(L[l].pipeline_chrf_system)}</td><td>${num(L[l].pipeline_correct_ms, 1)} ms</td><td>${num(L[l].pipeline_mt_ms, 0)} / ${num(L[l].pipeline_mt_p95_ms, 0)} ms</td></tr>`).join("")}</tbody></table>
          <p class="hint">Each match streamed through the real live session (agreement policy, phrase grouping, correction, translation, layout) with a scripted stand-in for Whisper. Streaming cuts phrases, so its chrF++ is lower than whole-utterance translation.</p></section>` : ""}
        <section class="metric-block"><h3>Speech recognition and delay</h3>
          <table class="etable"><thead><tr><th>Language</th><th>WER</th><th>WER + lineup hints</th><th>Names: heard → English</th><th>Touchline vs Whisper translate</th><th>Delay median / p95</th></tr></thead>
          <tbody>${langs.map((l) => { const x = L[l], d = x.latency || {}; return `<tr><td>${LN[l]}</td><td>${pct(x.wer_plain)}</td><td>${pct(x.wer_bias)}</td>
            <td>${x.audio_names_raw != null ? `${pct(x.audio_names_raw)} → <span class="better">${pct(x.audio_names_en)}</span>` : "–"}</td>
            <td>${x.audio_chrf_offline != null ? `<span class="better">${num(x.audio_chrf_offline)}</span> vs ${num(x.chrf_whisper)}` : "–"}</td>
            <td>${d.e2e ? `${num(d.e2e.p50, 1)} / ${num(d.e2e.p95, 1)} s` : "–"}</td></tr>`; }).join("")}</tbody></table>
          <p class="hint">${hasAudio ? "Whisper on the scripted matches rendered with neural TTS over a synthetic crowd. Names: share spelled right in the raw transcript, then in the English subtitle. Translation: chrF++. Delay: spoken word to subtitle, streaming in real time on this laptop CPU" + (langs.some((l) => L[l].latency) ? "." : ". Real-time delay was measured per model size by the latency sweep (report section 6.6): on this throttled CPU, small runs 10-25 s behind and tiny about 5 s (es/fr/de/it).") : "Pending: needs the Whisper model."}</p></section>
        ${rag ? `<section class="metric-block"><h3>Questions about the match</h3>
          <p class="hint">${rag.mode === "llm" ? `Answered by ${esc(rag.llm_model || "Gemini")} (${rag.llm_answers ?? rag.n} of ${rag.n} questions; the rest fell back to the offline answerer).` : rag.llm_model ? "Offline rule-based answers: Gemini was unreachable or out of quota during this run." : "Offline rule-based answers (no Gemini key set)."} ${rag.n} questions, some asked before the event happened.</p>
          <dl class="kv"><dt>Correct answers</dt><dd>${pct(rag.accuracy)}</dd><dt>Says "not mentioned yet" when it should</dt><dd>${pct(rag.abstain_recall)}</dd>
          <dt>Answers it should not have given</dt><dd>${pct(rag.false_answer_rate)}</dd></dl>
          ${S.rag_offline && rag.mode === "llm" ? `<p class="hint">Without Gemini, the offline rule-based answerer gets ${pct(S.rag_offline.accuracy)} right on the same questions (says "not mentioned yet" correctly ${pct(S.rag_offline.abstain_recall)} of the time).</p>` : ""}
          <details style="margin-top:6px"><summary class="hint" style="cursor:pointer">Every question and answer</summary>
          <table class="etable" style="margin-top:8px"><tbody>${rag.rows.map((x) => `<tr><td>${x.lang}</td><td style="text-align:left">${esc(x.q)} <span class="muted">(at ${x.as_of}s)</span><br><span class="muted">${esc(x.answer.slice(0, 140))}</span></td><td class="${x.correct ? "better" : "worse"}">${x.correct ? "Right" : "Wrong"}</td></tr>`).join("")}</tbody></table></details>
          </section>` : ""}
        ${S.rag_local ? (() => { const x = S.rag_local; return `<section class="metric-block"><h3>Questions answered by a local model</h3>
          <p class="hint">Same questions, answered on this computer by ${esc(x.llm_model || "a local model")} through Ollama, with no internet and no quota (${x.llm_answers} of ${x.n} answered by the model). Median ${num(x.median_latency, 0)} s per answer on this laptop CPU.</p>
          <dl class="kv"><dt>Correct answers</dt><dd>${pct(x.accuracy)}</dd><dt>Says "not mentioned yet" when it should</dt><dd>${pct(x.abstain_recall)}</dd>
          <dt>Answers it should not have given</dt><dd>${pct(x.false_answer_rate)}</dd></dl>
          <details style="margin-top:6px"><summary class="hint" style="cursor:pointer">Every question and answer</summary>
          <table class="etable" style="margin-top:8px"><tbody>${x.rows.map((y) => `<tr><td>${y.lang}</td><td style="text-align:left">${esc(y.q)} <span class="muted">(at ${y.as_of}s)</span><br><span class="muted">${esc(y.answer.slice(0, 140))}</span></td><td class="${y.correct ? "better" : "worse"}">${y.correct ? "Right" : "Wrong"}</td></tr>`).join("")}</tbody></table></details>
          </section>`; })() : ""}
      </div>`;
  }
  draw();
}
