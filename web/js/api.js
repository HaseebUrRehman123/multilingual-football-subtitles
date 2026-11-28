// Thin client for the Touchline REST API.
async function req(method, url, body, isForm = false) {
  const opt = { method, headers: {} };
  if (body !== undefined) {
    if (isForm) opt.body = body;
    else { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
  }
  const r = await fetch(url, opt);
  let data = null;
  try { data = await r.json(); } catch { /* non-JSON */ }
  if (!r.ok) throw new Error((data && data.error) || `${r.status} ${r.statusText}`);
  return data;
}

export const api = {
  status: () => req("GET", "/api/status"),
  setKey: (key, remember) => req("POST", "/api/settings/key", { key, remember }),
  testKey: () => req("POST", "/api/settings/test", {}),
  teams: () => req("GET", "/api/teams"),
  parsePlayers: (text) => req("POST", "/api/parse/players", { text }),
  parseUpload: (file) => { const f = new FormData(); f.append("file", file); return req("POST", "/api/parse/upload", f, true); },
  glossary: (lang) => req("GET", `/api/glossary/${lang}`),
  evalResults: () => req("GET", "/api/eval"),
  demo: (lang) => req("POST", "/api/demo", { lang }),
  matches: () => req("GET", "/api/matches"),
  match: (id) => req("GET", `/api/matches/${id}`),
  createMatch: (m) => req("POST", "/api/matches", m),
  updateMatch: (id, m) => req("PUT", `/api/matches/${id}`, m),
  deleteMatch: (id) => req("DELETE", `/api/matches/${id}`),
  resetMatch: (id) => req("POST", `/api/matches/${id}/reset`, {}),
  kickoff: (id, t) => req("POST", `/api/matches/${id}/kickoff`, { t }),
  transcript: (id) => req("GET", `/api/matches/${id}/transcript`),
  events: (id) => req("GET", `/api/matches/${id}/events`),
  ask: (id, question) => req("POST", `/api/matches/${id}/ask`, { question }),
  qa: (id) => req("GET", `/api/matches/${id}/qa`),
  latency: (id) => req("GET", `/api/matches/${id}/latency`),
};
