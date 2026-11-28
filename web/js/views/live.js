// Live match screen: audio capture -> WebSocket -> subtitles, plus Ask / Timeline / Transcript / Delay.
import { api } from "../api.js";
import { app } from "../app.js";
import { Subtitles } from "../subtitles.js";
import { $, $$, clock, esc, fmtT, icons, nowSec, shortName, teamCode, toast } from "../ui.js";

const LANG_CODE = { es: "ES", fr: "FR", de: "DE", it: "IT", ar: "AR" };
const STATUS_LABEL = {
  answered: "From the commentary",
  partial: "Partly supported by the commentary",
  not_mentioned: "Not mentioned yet",
};
const EVENT_LABEL = {
  goal: "Goal", yellow: "Yellow card", red: "Red card", penalty: "Penalty", sub: "Substitution", var: "VAR check",
  injury: "Injury", halftime: "Half-time", fulltime: "Full-time", save: "Save", offside: "Offside", corner: "Corner",
};
const KEY_EVENTS = new Set(["goal", "yellow", "red", "penalty", "sub", "var", "injury", "halftime", "fulltime"]);
const STAGE_LABEL = [
  ["asr", "Speech recognition"], ["wait", "Phrase grouping"], ["correct", "Names and glossary"],
  ["mt", "Translation"], ["deliver", "Delivery to screen"],
];

export async function renderLive(main, params) {
  const id = params.id;
  const m = await api.match(id);
  const tr = await api.transcript(id);
  const st = {
    source: m.source === "demo" ? "demo" : params.source || m.source || "file",
    lastMediaEnd: null, demoT: null, demoTimer: null,
    segs: tr.segments, events: tr.events,
    frontier: Math.max(0, ...tr.segments.map((s) => s.t_end)),
    kickoff: m.kickoff, ws: null, ready: false, sending: false, sentAny: false,
    ctx: null, node: null, stream: null, mediaSrc: null, objectUrl: null,
    liveBase: Math.max(m.stream_pos || 0, ...tr.segments.map((s) => s.t_end), 0), samplesSent: 0,
    stats: null, tab: "ask", unseen: 0, showAllEvents: false, pip: null, timers: [],
  };
  const home = m.setup.home || {}, away = m.setup.away || {};
  const names = [];
  for (const t of [home, away]) {
    names.push(t.name);
    for (const p of t.players || []) { names.push(p.name, shortName(p.name), ...(p.aliases || [])); }
    if (t.coach) names.push(t.coach);
  }

  const LANG_NAME = { es: "Spanish", fr: "French", de: "German", it: "Italian", ar: "Arabic" };
  main.innerHTML = `
    <header class="match-head">
      <div class="mh-title">
        <span class="kit-dot" style="background:${esc(home.color || "#EEF2EA")}"></span>
        <h1>${esc(home.name || "Home")} <span class="vs">v</span> ${esc(away.name || "Away")}</h1>
        <span class="kit-dot" style="background:${esc(away.color || "#E5383B")}"></span>
      </div>
      <div class="mh-meta">
        <span class="chip">${LANG_NAME[m.lang]} commentary</span>
        ${m.setup.competition ? `<span class="chip">${esc(m.setup.competition)}</span>` : ""}
        ${m.source === "demo" ? '<span class="chip warn">Demo, scripted commentary</span>' : ""}
        <span class="chip" title="Names and terms the system listens for">${m.lexicon.entities} names, ${m.lexicon.glossary + m.lexicon.custom_terms} glossary terms</span>
      </div>
      <div class="mh-actions">
        <a class="btn small ghost" href="#/match/${id}/edit">Edit setup</a>
        <details class="menu"><summary class="btn small ghost">Export</summary>
          <div class="menu-list">
            <a href="/api/matches/${id}/export.srt">Subtitles (.srt)</a>
            <a href="/api/matches/${id}/export.json">Transcript and answers (.json)</a>
          </div>
        </details>
      </div>
    </header>
    <div class="live">
      <div class="stage-col">
        <div class="stage" id="stage">
          <div class="pitch-bg" id="pitchBg"></div>
          <video id="vid" playsinline hidden></video>
          <div class="scorebug" id="bug"></div>
          <div class="center-msg" id="center"></div>
          <div class="subs" id="subs" aria-live="off"></div>
        </div>
        <div class="hearing" aria-live="off"><b>Hearing</b><span id="hyp" dir="auto" class="muted">Nothing yet</span></div>
        <div class="controls">
          <div class="seg" role="group" aria-label="Audio source" ${m.source === "demo" ? "hidden" : ""}>
            <button type="button" data-src="file">${icons.file} Recording</button><button type="button" data-src="tab">${icons.tab} Browser tab</button><button type="button" data-src="mic">${icons.mic} Microphone</button>
          </div>
          <button class="btn small" id="koBtn" type="button" title="Times then show the match minute">${icons.whistle} Mark kick-off</button>
          <span class="spacer"></span>
          <details class="menu" id="subMenu"><summary class="btn small">Subtitle style</summary>
            <div class="menu-list pad">
              <span class="menu-label">Size</span>
              <div class="seg" role="group" aria-label="Subtitle size">
                <button type="button" data-size="s">Small</button><button type="button" data-size="m" aria-pressed="true">Medium</button><button type="button" data-size="l">Large</button>
              </div>
              <span class="menu-label">Colour</span>
              <div class="seg" role="group" aria-label="Subtitle colour">
                <button type="button" data-col="white" aria-pressed="true">White</button><button type="button" data-col="yellow">Yellow</button>
              </div>
              <label class="check"><input type="checkbox" id="srcToggle"> Show the original words under the subtitle</label>
            </div>
          </details>
          <button class="btn small" id="pipBtn" type="button">${icons.pop} Pop out subtitles</button>
        </div>
      </div>
      <aside class="side" aria-label="Match companion">
        <div class="tabs" role="tablist">
          <button role="tab" data-tab="ask" aria-selected="true">Ask</button>
          <button role="tab" data-tab="timeline" aria-selected="false">Timeline</button>
          <button role="tab" data-tab="transcript" aria-selected="false">Transcript</button>
          <button role="tab" data-tab="delay" aria-selected="false">Delay</button>
        </div>
        <section class="tabpanel ask" data-panel="ask" role="tabpanel">
          <div class="chat" id="chat"></div>
          <div class="suggest" id="suggest"></div>
          <form class="ask-form" id="askForm">
            <label class="vh" for="askInput">Ask about the match</label>
            <input class="input" id="askInput" placeholder="Ask about the match so far" autocomplete="off">
            <button class="btn primary icon-btn" aria-label="Ask">${icons.send}</button>
          </form>
        </section>
        <section class="tabpanel" data-panel="timeline" role="tabpanel" hidden></section>
        <section class="tabpanel" data-panel="transcript" role="tabpanel" hidden></section>
        <section class="tabpanel" data-panel="delay" role="tabpanel" hidden></section>
      </aside>
    </div>`;

  const vid = $("#vid", main), center = $("#center", main), subsEl = $("#subs", main), stage = $("#stage", main);
  const subs = new Subtitles(subsEl, { names, onShown: (cueId, t) => send({ type: "ack", id: cueId, shown: t }) });

  // ------------------------------------------------------------------ helpers
  const send = (obj) => { if (st.ws && st.ws.readyState === 1) st.ws.send(JSON.stringify(obj)); };
  const streamTime = () => (st.source === "demo" ? (st.demoT ?? st.frontier)
    : st.source === "file" ? vid.currentTime || 0 : st.liveBase + st.samplesSent / 16000);
  const ck = (t) => clock(t, st.kickoff);

  function score(t) {
    const llm = st.events.filter((e) => e.source === "llm");
    const goals = (llm.length ? llm : st.events).filter((e) => e.type === "goal" && e.t <= t + 0.5);
    return [goals.filter((g) => g.team === home.name).length, goals.filter((g) => g.team === away.name).length];
  }

  function renderBug() {
    if (st.dead || !main.isConnected) return;
    const mode = st.sending ? `<span class="sb-live">LIVE</span>`
      : st.source === "demo" && st.demoT != null ? `<span class="sb-lang">REPLAY</span>`
      : st.source === "file" && st.frontier > 0 && vid.src && streamTime() < st.frontier - 0.3 ? `<span class="sb-lang">REPLAY</span>` : "";
    const t = streamTime();
    const [h, a] = score(t);
    $("#bug", main).innerHTML = `
      <span class="sb-team"><i style="background:${esc(home.color || "#EEF2EA")}"></i>${esc(teamCode(home))}</span>
      <span class="sb-score" title="Counted from goals detected in the commentary">${h}<span>-</span>${a}</span>
      <span class="sb-team">${esc(teamCode(away))}<i class="r" style="background:${esc(away.color || "#E5383B")}"></i></span>
      <span class="sb-clock">${ck(t)}</span>
      ${mode}<span class="sb-lang">${LANG_CODE[m.lang]}</span>`;
  }

  // ------------------------------------------------------------------ source UI
  function renderCenter(state = "idle", message = "") {
    $("#pitchBg", main).hidden = !vid.hidden && !stage.classList.contains("audio-only");
    if (state === "hidden") { center.innerHTML = ""; return; }
    let box = "";
    if (state === "loading") box = `<div class="box"><div class="thinking"><i></i><i></i><i></i></div><p>${esc(message)}</p></div>`;
    else if (state === "error") box = `<div class="box"><h3>Subtitles could not start</h3><p>${esc(message)}</p><button class="btn" id="retry">Try again</button></div>`;
    else if (st.source === "demo") box = `<div class="box">${icons.screen.replace("<svg", '<svg width="40" height="40" style="color:var(--flood)"')}
        <h2>${st.demoT != null ? "Replaying the demo" : "Demo match"}</h2>
        <p>${st.demoT != null ? "Subtitles are shown at the pace of the original commentary." : "This commentary was scripted, so there is no audio. It went through the real name correction, glossary, translation and storage. Replay the subtitles in real time, or explore the timeline, transcript and questions."}</p>
        <button class="btn ${st.demoT != null ? "" : "primary"}" id="demoPlay">${st.demoT != null ? icons.stop + " Stop replay" : icons.play + " Replay subtitles"}</button></div>`;
    else if (st.source === "file") box = `<div class="box">${icons.file.replace("<svg", '<svg width="40" height="40" style="color:var(--flood)"')}
        <h2>Open the match recording</h2>
        <p>${st.frontier > 0 ? `Subtitles already exist up to ${fmtT(st.frontier)}. They replay when you rewatch, and new ones start after that point.` : "Video or audio file. Nothing is uploaded; it plays here and is transcribed on this computer."}</p>
        <button class="btn primary" id="pickFile">Choose a file</button><input type="file" id="fileIn" accept="video/*,audio/*" hidden>
        <p class="hint">or drop it onto this area</p></div>`;
    else if (st.source === "tab") box = `<div class="box">${icons.tab.replace("<svg", '<svg width="40" height="40" style="color:var(--flood)"')}
        <h2>Share the tab playing the match</h2><p>Chrome will ask which tab to share. Tick <strong>Share tab audio</strong>, otherwise there is nothing to listen to.</p>
        <button class="btn primary" id="startTab">Choose a tab</button></div>`;
    else box = `<div class="box"><div class="meter" id="meter">${"<i></i>".repeat(24)}</div>
        <h2>${st.sending ? "Listening" : "Listen through the microphone"}</h2>
        <p>${st.sending ? "Keep the commentary audible. Subtitles appear about two seconds after the words." : "Point the microphone at the TV or radio. Room noise lowers accuracy."}</p>
        <button class="btn ${st.sending ? "" : "primary"}" id="micBtn">${st.sending ? icons.stop + " Stop listening" : icons.mic + " Start listening"}</button></div>`;
    center.innerHTML = box;
    $("#retry", center)?.addEventListener("click", () => { stopAll(); renderCenter(); });
    $("#demoPlay", center)?.addEventListener("click", () => (st.demoT != null ? stopDemo() : startDemo()));
    $("#pickFile", center)?.addEventListener("click", () => $("#fileIn", center).click());
    $("#fileIn", center)?.addEventListener("change", (e) => e.target.files[0] && openFile(e.target.files[0]));
    $("#startTab", center)?.addEventListener("click", startTab);
    $("#micBtn", center)?.addEventListener("click", () => (st.sending ? stopAll().then(() => renderCenter()) : startMic()));
  }

  stage.addEventListener("dragover", (e) => { if (st.source === "file") e.preventDefault(); });
  stage.addEventListener("drop", (e) => {
    if (st.source !== "file") return;
    e.preventDefault();
    const f = e.dataTransfer.files[0];
    if (f) openFile(f);
  });

  function setSourceButtons() {
    $$("[data-src]", main).forEach((b) => b.setAttribute("aria-pressed", b.dataset.src === st.source));
  }

  // ------------------------------------------------------------------ websocket
  function connect() {
    if (st.ws && st.ws.readyState <= 1) return st.readyPromise;
    st.ready = false;
    renderCenter("loading", "Connecting to the subtitle engine…");
    st.readyPromise = new Promise((resolve, reject) => {
      const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/${id}`);
      ws.binaryType = "arraybuffer";
      st.ws = ws;
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        switch (msg.type) {
          case "loading": renderCenter("loading", msg.message); break;
          case "ready": st.ready = true; resolve(); break;
          case "ping": send({ type: "pong", server_t: msg.server_t, client_t: nowSec() }); break;
          case "cue": onCue(msg); break;
          case "hyp": $("#hyp", main).textContent = msg.text || "…"; break;
          case "stats": st.stats = msg; if (st.tab === "delay") renderDelay(); break;
          case "event": onEvent(); break;
          case "error": renderCenter("error", msg.message); reject(new Error(msg.message)); break;
          case "notice": toast(msg.message); break;
          case "stopped": break;
        }
      };
      ws.onclose = () => { st.ready = false; st.sending = false; renderBug(); };
      ws.onerror = () => reject(new Error("Could not reach the server."));
    });
    return st.readyPromise;
  }

  async function ensureAudio() {
    if (!st.ctx) {
      st.ctx = new AudioContext({ latencyHint: "interactive" });
      await st.ctx.audioWorklet.addModule("/static/js/audio-worklet.js");
      st.node = new AudioWorkletNode(st.ctx, "capture-16k", { numberOfInputs: 1, numberOfOutputs: 1, channelCount: 2 });
      st.node.connect(st.ctx.destination); // outputs silence; keeps the node scheduled
      st.node.port.onmessage = (e) => onFrame(e.data.pcm, e.data.rms);
    }
    if (st.ctx.state === "suspended") await st.ctx.resume();
  }

  function onFrame(pcm, rms) {
    const bars = $$("#meter i", main);
    if (bars.length) {
      const lvl = Math.min(1, rms * 9);
      bars.forEach((b, i) => { b.style.height = `${8 + 92 * lvl * (0.55 + 0.45 * Math.sin(i * 1.7 + performance.now() / 160))}%`; });
    }
    if (!st.ready || !st.sending) return;
    let mediaEnd;
    if (st.source === "file") {
      if (vid.paused) return;
      mediaEnd = vid.currentTime;
      st.lastMediaEnd = mediaEnd;
    } else {
      st.samplesSent += pcm.byteLength / 2;
      mediaEnd = st.liveBase + st.samplesSent / 16000;
    }
    const buf = new ArrayBuffer(16 + pcm.byteLength);
    const dv = new DataView(buf);
    dv.setFloat64(0, mediaEnd, true);
    dv.setFloat64(8, nowSec(), true);
    new Uint8Array(buf, 16).set(new Uint8Array(pcm));
    st.ws.send(buf);
  }

  function setSending(on) {
    // a jump in the media (seek, or replay -> live) needs a fresh ASR buffer; pause -> play does not
    if (on && !st.sending && st.sentAny && st.source === "file" && st.lastMediaEnd != null
        && Math.abs(vid.currentTime - st.lastMediaEnd) > 1.0) send({ type: "seek" });
    if (on) st.sentAny = true;
    st.sending = on;
    renderBug();
  }

  // ------------------------------------------------------------------ sources
  async function openFile(file) {
    await stopAll();
    if (st.objectUrl) URL.revokeObjectURL(st.objectUrl);
    st.objectUrl = URL.createObjectURL(file);
    vid.src = st.objectUrl;
    vid.hidden = false;
    vid.controls = true;
    stage.classList.add("has-controls");
    vid.addEventListener("loadedmetadata", () => {
      const audioOnly = !vid.videoWidth;
      stage.classList.toggle("audio-only", audioOnly);
      $("#pitchBg", main).hidden = !audioOnly;
    }, { once: true });
    vid.muted = false;
    renderCenter("hidden");
    try {
      await connect();
      await ensureAudio();
      if (!st.mediaSrc) {
        st.mediaSrc = st.ctx.createMediaElementSource(vid);
        st.mediaSrc.connect(st.ctx.destination);
        st.mediaSrc.connect(st.node);
      }
      renderCenter("hidden");
      toast("Ready. Press play to start subtitles.");
      vid.focus();
    } catch (e) { renderCenter("error", e.message); }
  }

  function fileTick() {
    if (st.source !== "file" || !vid.src) return;
    const t = vid.currentTime;
    const live = !vid.paused && t >= st.frontier - 0.3;
    if (live !== st.sending) setSending(live && st.ready);
    if (!live) {
      // replay already-transcribed subtitles in sync with the video
      const seg = [...st.segs].reverse().find((s) => s.t_start <= t + 0.2 && t <= s.t_end + 2.5);
      if (seg) { const lines = (seg.lines || [[seg.en]]).flat(); subs.showStatic(lines.slice(-2), seg.src); }
      else if (t < st.frontier - 0.3) subs.clear();
    }
    renderBug();
  }
  vid.addEventListener("play", async () => { await st.ctx?.resume(); fileTick(); });
  vid.addEventListener("pause", fileTick);
  vid.addEventListener("seeked", fileTick);
  vid.addEventListener("timeupdate", fileTick);
  vid.addEventListener("ended", () => { setSending(false); send({ type: "seek" }); });

  async function startTab() {
    let stream;
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: { echoCancellation: false, noiseSuppression: false } });
    } catch { toast("Tab sharing was cancelled."); return; }
    if (!stream.getAudioTracks().length) {
      stream.getTracks().forEach((t) => t.stop());
      toast("That share has no audio. Choose a tab and tick “Share tab audio”.", "error");
      return;
    }
    await beginStream(stream, true);
  }

  async function startMic() {
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: true } });
    } catch { toast("Microphone access was blocked. Allow it in the address bar.", "error"); return; }
    await beginStream(stream, false);
  }

  async function beginStream(stream, showVideo) {
    st.stream = stream;
    try {
      await connect();
      await ensureAudio();
      st.liveSrc = st.ctx.createMediaStreamSource(new MediaStream(stream.getAudioTracks()));
      st.liveSrc.connect(st.node);
      if (showVideo) {
        vid.srcObject = stream; vid.muted = true; vid.controls = false; vid.hidden = false; vid.play();
        renderCenter("hidden");
      }
      stream.getTracks().forEach((t) => t.addEventListener("ended", () => stopAll().then(() => renderCenter())));
      setSending(true);
      if (!showVideo) renderCenter();
    } catch (e) { renderCenter("error", e.message); }
  }

  async function stopAll() {
    setSending(false);
    if (st.stream) { st.stream.getTracks().forEach((t) => t.stop()); st.stream = null; }
    if (st.liveSrc) { st.liveSrc.disconnect(); st.liveSrc = null; }
    if (vid.srcObject) { vid.srcObject = null; vid.hidden = true; stage.classList.remove("has-controls"); }
    if (st.ws && st.ws.readyState === 1) {
      send({ type: "stop" });
      const ws = st.ws;
      setTimeout(() => ws.readyState === 1 && ws.close(), 15000);
    }
    st.ws = null;
    st.ready = false;
    st.liveBase = Math.max(st.liveBase + st.samplesSent / 16000, st.frontier);
    st.samplesSent = 0;
    st.sentAny = false;
  }

  // ------------------------------------------------------------------ incoming data
  function onCue(c) {
    subs.push(c);
    st.frontier = Math.max(st.frontier, c.t_end);
    if (c.part === 0) {
      const seg = { id: c.seg, t_start: c.t_start, t_end: c.t_end, src: c.src, src_raw: c.src_raw, en: c.en, pieces: c.pieces, lines: [c.lines], lat: c.lat };
      st.segs.push(seg);
      if (st.tab === "transcript") appendTranscript(seg);
    } else {
      const seg = st.segs.find((s) => s.id === c.seg);
      if (seg) seg.lines.push(c.lines);
    }
  }

  let evTimer = null;
  function onEvent() {
    clearTimeout(evTimer);
    evTimer = setTimeout(async () => {
      const before = st.events.length;
      st.events = await api.events(id);
      const fresh = visibleEvents().length - visibleEvents(st.events.slice(0, before)).length;
      if (st.tab !== "timeline" && fresh > 0) { st.unseen += fresh; tabBadge(); }
      if (st.tab === "timeline") renderTimeline();
      renderSuggest();
      renderBug();
    }, 400);
  }

  function visibleEvents(list = st.events) {
    const llm = list.filter((e) => e.source === "llm");
    const base = llm.length ? llm : list;
    return base.filter((e) => st.showAllEvents || KEY_EVENTS.has(e.type));
  }

  function tabBadge() {
    const b = $('[data-tab="timeline"]', main);
    b.innerHTML = `Timeline${st.unseen ? `<span class="badge">${st.unseen}</span>` : ""}`;
  }

  // ------------------------------------------------------------------ tabs
  $(".tabs", main).addEventListener("click", (e) => {
    const b = e.target.closest("[data-tab]");
    if (!b) return;
    st.tab = b.dataset.tab;
    $$("[data-tab]", main).forEach((x) => x.setAttribute("aria-selected", x === b));
    $$("[data-panel]", main).forEach((p) => { p.hidden = p.dataset.panel !== st.tab; });
    if (st.tab === "timeline") { st.unseen = 0; tabBadge(); renderTimeline(); }
    if (st.tab === "transcript") renderTranscript();
    if (st.tab === "delay") renderDelay();
  });

  function seekTo(t, segId) {
    if (st.source === "file" && vid.src && !vid.srcObject) { vid.currentTime = Math.max(0, t - 1); }
    if (segId) {
      $('[data-tab="transcript"]', main).click();
      const row = $(`.tr-row[data-seg="${segId}"]`, main);
      if (row) { row.scrollIntoView({ block: "center" }); row.classList.remove("flash"); void row.offsetWidth; row.classList.add("flash"); }
    }
  }

  // ---- transcript
  function srcHtml(seg) {
    if (!seg.pieces) return esc(seg.src);
    return seg.pieces.map((p) => {
      const surface = esc((p.pre || "") + p.text + (p.post || ""));
      if (p.kind === "name" && p.heard) return `<span class="fix" title="Heard “${esc(p.heard)}”, matched to ${esc(p.text)} from the lineup">${surface}</span>`;
      if (p.kind === "term") return `<span class="term" title="Glossary: ${esc(p.en)}">${surface}</span>`;
      return surface;
    }).join(" ");
  }
  const rowHtml = (s) => `<div class="tr-row" data-seg="${s.id}"><time data-t="${s.t_start}" title="Jump here">${ck(s.t_start)}</time>
    <div><div class="tr-src" dir="auto" lang="${m.lang}">${srcHtml(s)}</div><div class="tr-en">${esc(s.en)}</div></div></div>`;
  function renderTranscript() {
    const p = $('[data-panel="transcript"]', main);
    p.innerHTML = st.segs.length
      ? `<div class="legend"><span><span class="fix">Name</span> fixed from the lineup</span><span><span class="term">Term</span> from the glossary</span></div><div id="trList">${st.segs.map(rowHtml).join("")}</div>`
      : `<div class="empty"><h3>No commentary yet</h3><p>Every subtitle is saved here with its time, the original words and any corrections.</p></div>`;
    p.scrollTop = p.scrollHeight;
    p.onclick = (e) => { const t = e.target.closest("time[data-t]"); if (t) seekTo(+t.dataset.t); };
  }
  function appendTranscript(seg) {
    const p = $('[data-panel="transcript"]', main);
    const list = $("#trList", p);
    if (!list) { renderTranscript(); return; }
    const atBottom = p.scrollHeight - p.scrollTop - p.clientHeight < 60;
    list.insertAdjacentHTML("beforeend", rowHtml(seg));
    if (atBottom) p.scrollTop = p.scrollHeight;
  }

  // ---- timeline
  function evIcon(type) {
    if (type === "yellow") return '<span class="card yellow"></span>';
    if (type === "red") return '<span class="card red"></span>';
    if (type === "goal" || type === "penalty") return icons.ball;
    if (type === "sub") return icons.sub;
    if (type === "var") return icons.monitor;
    if (type === "save") return icons.glove;
    if (type === "offside" || type === "corner") return icons.flag;
    return icons.whistle;
  }
  function renderTimeline() {
    const p = $('[data-panel="timeline"]', main);
    const evs = visibleEvents();
    const usingLlm = st.events.some((e) => e.source === "llm");
    p.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
        <span class="hint">${usingLlm ? "Checked by the question model against the transcript" : "Detected automatically from the commentary"}</span>
        <label style="font-size:13px;display:flex;gap:6px;align-items:center"><input type="checkbox" id="allEv" ${st.showAllEvents ? "checked" : ""}> All moments</label>
      </div>
      ${evs.length ? `<ol class="timeline">${evs.map((e) => `
        <li class="ev ${e.type}" data-t="${e.t}" data-seg="${e.segment_id}" tabindex="0">
          <time>${ck(e.t)}</time><span class="ev-icon" aria-hidden="true">${evIcon(e.type)}</span>
          <div class="ev-body"><strong>${EVENT_LABEL[e.type] || e.type}${e.player ? ", " + esc(e.player) : ""}</strong>
          ${e.team ? esc(e.team) + "<br>" : ""}<span class="src-tag">${esc((e.detail || "").slice(0, 110))}</span></div>
        </li>`).join("")}</ol>`
      : `<div class="empty"><h3>No key moments yet</h3><p>Goals, cards and substitutions appear here as the commentator mentions them.</p></div>`}`;
    $("#allEv", p).onchange = (e) => { st.showAllEvents = e.target.checked; renderTimeline(); };
    p.onclick = (e) => { const li = e.target.closest(".ev"); if (li) seekTo(+li.dataset.t, li.dataset.seg); };
  }

  // ---- delay
  async function renderDelay() {
    const p = $('[data-panel="delay"]', main);
    let lat = st.stats?.lat;
    let liveInfo = !!st.stats;
    if (!lat) { try { lat = await api.latency(id); } catch { lat = {}; } liveInfo = false; }
    if (!lat || !Object.keys(lat).length) {
      p.innerHTML = `<div class="delay"><div class="empty"><h3>No measurements yet</h3><p>Once subtitles start, this shows how long each stage takes, from the spoken word to the line on screen.</p></div>
        <p class="note-box">Speech recognition and translation run on this computer. The question model (Gemini or local Ollama) is never in this path, so a slow answer can't hold subtitles back.</p></div>`;
      return;
    }
    const e2e = lat.e2e;
    const max = Math.max(0.5, ...STAGE_LABEL.map(([k]) => lat[k]?.p95 || 0));
    const s = st.stats || {};
    p.innerHTML = `<div class="delay">
      <div><div class="big-delay"><b>${e2e ? e2e.p50.toFixed(1) : "–"}<small style="font-size:24px"> s</small></b><span>spoken word to subtitle, median</span></div>
      <p class="hint">${e2e ? `95th percentile ${e2e.p95.toFixed(1)} s over ${e2e.n} subtitles` : "Waiting for the first subtitle to be painted"}${liveInfo ? "" : " (saved measurements)"}</p></div>
      <div class="stagebars">
        ${STAGE_LABEL.map(([k, label]) => {
          const v = lat[k];
          return `<div class="sbar"><span>${label}</span>
            <div class="track" title="${v ? `median ${v.p50}s, p95 ${v.p95}s` : ""}"><div class="p95" style="width:${v ? (v.p95 / max) * 100 : 0}%"></div><div class="p50" style="width:${v ? (v.p50 / max) * 100 : 0}%"></div></div>
            <span class="v">${v ? (v.p50 < 0.1 ? (v.p50 * 1000).toFixed(0) + " ms" : v.p50.toFixed(2) + " s") : "–"}</span></div>`;
        }).join("")}
        <p class="hint">Bright bar: median. Faint bar: 95th percentile.</p>
      </div>
      ${liveInfo ? `<dl class="kv">
        <dt>Speech model</dt><dd>${/scripted/.test(s.model) ? "Scripted test double (no Whisper)" : `Whisper ${esc(s.model)} (local, CPU)`}</dd>
        <dt>Decode time per update</dt><dd>${s.asr_iter?.toFixed(2)} s</dd>
        <dt>Real-time factor</dt><dd>${s.rtf} ${s.rtf > 1 ? '<span class="worse">(falling behind)</span>' : ""}</dd>
        <dt>Audio buffer</dt><dd>${s.buffer} s</dd>
        <dt>Subtitles sent</dt><dd>${s.cues}</dd></dl>` : ""}
      <p class="note-box">Translation runs locally (OPUS-MT). The question model is used only for questions and name spellings, outside the subtitle path.</p>
    </div>`;
  }

  // ---- ask
  const chat = $("#chat", main);
  function answerHtml(a) {
    const cites = (a.sources || []).map((s) => {
      if (s.kind === "segment") return `<button class="cite" data-t="${s.t}" data-seg="${s.id.slice(1)}"><b>${ck(s.t)}</b>${esc(s.en.length > 80 ? s.en.slice(0, 78) + "…" : s.en)}</button>`;
      if (s.kind === "event") return `<button class="cite" data-t="${s.t}"><b>${ck(s.t)}</b>${EVENT_LABEL[s.type] || s.type}${s.player ? ", " + esc(s.player) : ""}</button>`;
      return `<span class="cite">From your match setup</span>`;
    }).join("");
    return `<div class="a ${a.status}"><span class="status"><i></i>${STATUS_LABEL[a.status] || a.status}${a.mode === "offline" ? ", offline answer" : ""}</span>
      <div class="text">${esc(a.answer)}</div>${cites ? `<div class="cites">${cites}</div>` : ""}
      ${a.note ? `<span class="hint">${esc(a.note)}</span>` : ""}</div>`;
  }
  async function loadChat() {
    const hist = await api.qa(id).catch(() => []);
    chat.innerHTML = hist.length ? hist.map((h) => `<div class="q">${esc(h.question)}</div>${answerHtml(h.answer)}`).join("")
      : `<div class="hint" style="padding:6px 2px">Ask about anything the commentator has said, such as goals, cards or a player. Answers only use the commentary heard so far, and say so when something hasn't come up yet.</div>`;
    chat.scrollTop = chat.scrollHeight;
  }
  chat.addEventListener("click", (e) => { const c = e.target.closest(".cite[data-t]"); if (c) seekTo(+c.dataset.t, c.dataset.seg); });
  function renderSuggest() {
    const star = (home.players || []).find((p) => p.position === "FW") || (home.players || [])[0];
    const qs = ["Who scored first?", "Has anyone been booked?", "Any substitutions so far?"];
    if (star) qs.push(`What did the commentator say about ${shortName(star.name)}?`);
    if (st.events.some((e) => e.type === "red")) qs[1] = "What happened with the red card?";
    $("#suggest", main).innerHTML = qs.map((q) => `<button type="button">${esc(q)}</button>`).join("");
  }
  $("#suggest", main).addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) ask(b.textContent); });
  $("#askForm", main).addEventListener("submit", (e) => { e.preventDefault(); const v = $("#askInput", main).value.trim(); if (v) ask(v); });
  async function ask(q) {
    $("#askInput", main).value = "";
    if (chat.querySelector(".hint:only-child")) chat.innerHTML = "";
    const slow = app.status && app.status.llm && app.status.llm.local;
    chat.insertAdjacentHTML("beforeend", `<div class="q">${esc(q)}</div><div class="a pending"><div class="thinking" aria-label="Thinking"><i></i><i></i><i></i></div>${slow ? `<div class="hint">Answering with the local model on this computer. This takes about half a minute; subtitles keep running.</div>` : ""}</div>`);
    chat.scrollTop = chat.scrollHeight;
    try {
      const a = await api.ask(id, q);
      chat.querySelector(".a.pending").outerHTML = answerHtml(a);
    } catch (e) {
      chat.querySelector(".a.pending").outerHTML = `<div class="a not_mentioned"><span class="status"><i></i>Could not answer</span><div class="text">${esc(e.message)}</div></div>`;
    }
    chat.scrollTop = chat.scrollHeight;
  }

  // ------------------------------------------------------------------ controls
  $(".controls", main).addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.src && b.dataset.src !== st.source) {
      await stopAll();
      if (st.objectUrl) { vid.pause(); vid.removeAttribute("src"); vid.load(); vid.hidden = true; }
      st.source = b.dataset.src;
      setSourceButtons(); renderCenter(); renderBug();
    }
    if (b.dataset.size) {
      $$("[data-size]", main).forEach((x) => x.setAttribute("aria-pressed", x === b));
      subsEl.classList.remove("size-s", "size-l");
      if (b.dataset.size !== "m") subsEl.classList.add("size-" + b.dataset.size);
    }
    if (b.dataset.col) {
      $$("[data-col]", main).forEach((x) => x.setAttribute("aria-pressed", x === b));
      subsEl.classList.toggle("yellow", b.dataset.col === "yellow");
    }
  });
  $("#srcToggle", main).addEventListener("change", (e) => subs.toggleSource(e.target.checked));
  $("#koBtn", main).addEventListener("click", async () => {
    const t = streamTime();
    await api.kickoff(id, t);
    st.kickoff = t;
    toast(`Kick-off set at ${fmtT(t)}. Times now show the match minute.`);
    renderBug();
    if (st.tab === "transcript") renderTranscript();
    if (st.tab === "timeline") renderTimeline();
  });
  $("#pipBtn", main).addEventListener("click", async () => {
    if (st.pip) { st.pip.close(); return; }
    if (!("documentPictureInPicture" in window)) { toast("Pop-out subtitles need Chrome or Edge 116 or newer.", "error"); return; }
    const pip = await window.documentPictureInPicture.requestWindow({ width: 960, height: 190 });
    st.pip = pip;
    [...document.querySelectorAll('link[rel="stylesheet"]')].forEach((l) => pip.document.head.append(l.cloneNode()));
    Object.assign(pip.document.body.style, { margin: 0, background: "#0F1B2D", display: "grid", placeItems: "end center", padding: "14px", height: "100vh", boxSizing: "border-box" });
    pip.document.body.append(subsEl);
    subsEl.style.position = "static";
    $("#pipBtn", main).innerHTML = `${icons.pop} Bring subtitles back`;
    pip.addEventListener("pagehide", () => {
      subsEl.style.position = "";
      stage.append(subsEl);
      st.pip = null;
      $("#pipBtn", main).innerHTML = `${icons.pop} Pop out subtitles`;
    });
  });

  // ------------------------------------------------------------------ demo replay
  function startDemo() {
    st.demoT = Math.max(0, (st.segs[0]?.t_start || 0) - 2);
    const t0 = performance.now() / 1000 - st.demoT;
    center.classList.add("corner");
    renderCenter();
    st.demoTimer = setInterval(() => {
      st.demoT = performance.now() / 1000 - t0;
      const t = st.demoT;
      const seg = [...st.segs].reverse().find((x) => x.t_start <= t + 0.2 && t <= x.t_end + 2.5);
      if (seg) subs.showStatic((seg.lines || [[seg.en]]).flat().slice(-2), seg.src);
      else subs.clear();
      renderBug();
      if (t > st.frontier + 3) stopDemo();
    }, 200);
  }
  function stopDemo() {
    clearInterval(st.demoTimer);
    st.demoTimer = null;
    st.demoT = null;
    center.classList.remove("corner");
    subs.clear();
    renderCenter();
    renderBug();
  }

  // ------------------------------------------------------------------ boot
  setSourceButtons();
  renderCenter();
  renderBug();
  renderSuggest();
  loadChat();
  st.timers.push(setInterval(renderBug, 500));
  st.timers.push(setInterval(() => { if (st.tab === "delay" && !st.stats) renderDelay(); }, 5000));

  return () => {
    st.dead = true;
    clearInterval(st.demoTimer);
    stopAll();
    subs.destroy();
    st.timers.forEach(clearInterval);
    if (st.pip) st.pip.close();
    if (st.ctx) st.ctx.close();
    if (st.objectUrl) URL.revokeObjectURL(st.objectUrl);
  };
}
