/* Handbook Bots - front end (no build step, no libraries) */
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const rx = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const BOT_ORDER = ["llm", "rag", "llm_rag"];
let INFO = null, CUR = "llm_rag";
const hist = { llm: [], rag: [], llm_rag: [] };
const logs = { llm: [], rag: [], llm_rag: [] };   // rendered message html per bot

/* ---------- settings (browser only) ---------- */
const getSet = () => { try { return JSON.parse(localStorage.getItem("hb_settings") || "{}"); } catch { return {}; } };
const cleanSet = () => Object.fromEntries(Object.entries(getSet()).filter(([, v]) => v));

/* ---------- api ---------- */
async function ask(bot, message, history = []) {
  try {
    const r = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ bot, message, history: history.slice(-6), settings: cleanSet() }) });
    return await r.json();
  } catch (e) { return { bot, answer: "", error: "Cannot reach the local server. Is app.py running?", sources: [], metrics: {}, flags: {}, check: {} }; }
}

/* ---------- text formatting ---------- */
function fmt(text, terms = []) {
  let h = esc(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
  const ts = [...new Set(terms.filter(t => t.length >= 3 || /\d/.test(t)))];
  if (ts.length) {
    const re = new RegExp("(?<![\\w])(" + ts.map(rx).join("|") + ")\\w*", "gi");
    h = h.replace(re, m => `<mark>${m}</mark>`);
  }
  return h.replace(/\[(?:Excerpt \d+ \| )?p\.\s*(\d+)[^\]]*\]/g, '<span class="cite">p.$1</span>');
}
const ms = v => v == null ? "–" : v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(1)} s`;
const toks = m => m.input_tokens == null ? "–" : `${m.input_tokens} in / ${m.output_tokens ?? "?"} out`;

function pagesOf(res) { return [...new Set([...(res.answer || "").matchAll(/\[p\.\s*(\d+)/g)].map(m => m[1]))]; }

function noteFor(bot, res) {
  const c = res.check || {}, f = res.flags || {};
  if (res.error) return "";
  if (bot === "llm") {
    return c.unsupported?.length
      ? `<div class="warnbox">⚠ No document access. Figures not found in the retrieved passages: <b>${esc(c.unsupported.join(", "))}</b></div>`
      : `<div class="warnbox">ℹ Answered from model knowledge without document retrieval.</div>`;
  }
  if (f.refused) return `<div class="okbox">✓ Declined instead of guessing: no closely matching passage was found.</div>`;
  if (c.unsupported?.length) return `<div class="warnbox">⚠ Figures not found in retrieved passages: ${esc(c.unsupported.join(", "))}</div>`;
  if (c.supported?.length) return `<div class="okbox">✓ Every figure appears in the retrieved passages.</div>`;
  return "";
}

function sourcesHtml(bot, res) {
  const s = res.sources || [];
  if (!s.length || bot === "llm") return "";
  const weak = res.flags?.refused;
  const list = (bot === "rag" && !weak ? s.slice(1) : s);
  if (!list.length) return "";
  const label = weak ? `Closest (weak) passages (${list.length})` : bot === "rag" ? `More matching passages (${list.length})` : `Retrieved passages (${list.length})`;
  return `<details class="src"><summary>${label}</summary>` + list.map(x =>
    `<div class="src-item"><h5>${x.page ? "p. " + x.page : "front matter"} · ${esc(x.section)} · relevance ${x.coverage}</h5>${fmt(bot === "rag" ? (x.excerpt || x.text) : x.text, res.terms)}</div>`).join("") + `</details>`;
}

function metaHtml(res) {
  const m = res.metrics || {};
  const parts = [ms(m.latency_ms)];
  if (m.input_tokens != null) parts.push(toks(m));
  if (m.model) parts.push(m.model);
  return `<div class="meta">${parts.map(esc).join(" · ")}</div>`;
}

function botMsgHtml(bot, res) {
  if (res.error) return `<div class="msg bot err" style="--c:var(--bad)">${esc(res.error)}</div>`;
  const hl = bot === "rag" ? res.terms : [];
  return `<div class="msg bot" style="--c:${INFO.bots[bot].color}">${fmt(res.answer, hl)}${noteFor(bot, res)}${sourcesHtml(bot, res)}${metaHtml(res)}</div>`;
}

/* ---------- tabs ---------- */
document.querySelectorAll(".tab").forEach(b => b.onclick = () => {
  document.querySelectorAll(".tab").forEach(x => x.classList.toggle("active", x === b));
  document.querySelectorAll(".panel").forEach(p => p.classList.toggle("active", p.id === "tab-" + b.dataset.tab));
});

/* ---------- TAB 1: chatbot ---------- */
function renderPicker() {
  $("#botPicker").innerHTML = BOT_ORDER.map(k => {
    const b = INFO.bots[k];
    return `<button class="bot-card ${k === CUR ? "active" : ""}" data-bot="${k}" style="--c:${b.color}"><b><i class="dot"></i>${esc(b.name)}</b><span>${esc(b.sees)}</span></button>`;
  }).join("");
  document.querySelectorAll(".bot-card").forEach(el => el.onclick = () => { CUR = el.dataset.bot; renderPicker(); renderChat(); });
}
function renderChat() {
  const b = INFO.bots[CUR];
  const intro = `<div class="msg bot" style="--c:${b.color}">${esc(introText(CUR))}</div>`;
  $("#chatLog").innerHTML = intro + logs[CUR].join("");
  $("#chatLog").scrollTop = 1e9;
}
const introText = k => ({
  llm: "Hi! Ask me anything and I'll answer directly.",
  rag: "Hi! Ask a question and I'll show you the exact matching text.",
  llm_rag: "Hi! Ask a question and I'll answer using the matched documents with sources."
}[k]);

const SUGGESTION_IDS = ["att_ese", "att_marks", "lib_books", "jeans", "oos_canteen"];
function renderChips() {
  const pick = SUGGESTION_IDS.map(id => INFO.presets.find(p => p.id === id)).filter(Boolean);
  const html = pick.map(p => `<button class="chip" type="button" data-q="${esc(p.question)}">${esc(p.question)}</button>`).join("");
  $("#chatChips").innerHTML = html;
  $("#chatChips").onclick = e => { const q = e.target.dataset.q; if (q) sendChat(q); };
  $("#cmpChips").innerHTML = html;
  $("#cmpChips").onclick = e => { const q = e.target.dataset.q; if (q) { $("#cmpInput").value = q; runCompare(q); } };
}

async function sendChat(text) {
  text = (text || "").trim(); if (!text) return;
  const bot = CUR, input = $("#chatInput");
  input.value = ""; $("#chatSend").disabled = true;
  logs[bot].push(`<div class="msg user">${esc(text)}</div>`);
  renderChat();
  $("#chatLog").insertAdjacentHTML("beforeend", `<div class="msg bot typing" style="--c:${INFO.bots[bot].color}">thinking…</div>`);
  $("#chatLog").scrollTop = 1e9;
  const res = await ask(bot, text, hist[bot]);
  hist[bot].push({ role: "user", content: text });
  if (!res.error) hist[bot].push({ role: "assistant", content: res.answer });
  logs[bot].push(botMsgHtml(bot, res));
  if (bot === CUR) renderChat();
  $("#chatSend").disabled = false; input.focus();
}
$("#composer").onsubmit = e => { e.preventDefault(); sendChat($("#chatInput").value); };

/* ---------- TAB 2: live comparison ---------- */
async function runCompare(q) {
  q = (q || "").trim(); if (!q) return;
  $("#cmpGo").disabled = true; $("#cmpTable").innerHTML = "";
  $("#cmpTruth").classList.add("hidden");
  $("#cmpCols").innerHTML = BOT_ORDER.map(k => `<div class="col" id="col-${k}" style="--c:${INFO.bots[k].color}"><h4><i class="dot"></i>${esc(INFO.bots[k].name)}</h4><div class="body typing">working…</div></div>`).join("");
  const results = {};
  await Promise.all(BOT_ORDER.map(async k => {
    const res = await ask(k, q, []); results[k] = res;
    const body = res.error ? `<span class="bad">${esc(res.error)}</span>` : fmt(res.answer, k === "rag" ? res.terms : []) + noteFor(k, res) + sourcesHtml(k, res);
    $(`#col-${k} .body`).className = "body"; $(`#col-${k} .body`).innerHTML = body;
  }));
  // reference box
  const t = $("#cmpTruth");
  const top = results.rag?.sources?.[0];
  if (top && !results.rag.flags.refused) {
    t.classList.remove("hidden");
    t.innerHTML = `<b>Closest retrieved passage</b> (p. ${top.page}, ${esc(top.section)}): ${fmt(top.excerpt, results.rag.terms)}`;
  }
  renderCmpTable(results); $("#cmpGo").disabled = false;
}
$("#cmpForm").onsubmit = e => { e.preventDefault(); runCompare($("#cmpInput").value); };

function renderCmpTable(r) {
  const cell = (fn) => BOT_ORDER.map(k => `<td>${r[k].error ? "–" : fn(r[k], k)}</td>`).join("");
  const rows = [
    ["Uses knowledge base?", (x, k) => k === "llm" ? '<span class="bad">No</span>' : '<span class="good">Yes</span>'],
    ["Answer style", (x, k) => ({ llm: "Fluent prose, from memory", rag: "Raw passage / table rows", llm_rag: "Short fluent answer from passages" }[k])],
    ["Pages cited", (x, k) => { const p = k === "rag" ? (x.sources || []).slice(0, 1).map(s => s.page).filter(Boolean) : pagesOf(x); return p.length && !x.flags.refused ? "p. " + p.join(", ") : '<span class="bad">none</span>'; }],
    ["Figures vs sources", (x, k) => { const c = x.check || {}; return c.unsupported?.length ? `<span class="bad">${c.unsupported.length} unsupported: ${esc(c.unsupported.join(", "))}</span>` : c.supported?.length ? `<span class="good">${c.supported.length} supported</span>` : "–"; }],
    ["Declined (out of scope)?", (x, k) => x.flags.refused ? '<span class="good">Yes</span>' : "No"],
    ["Latency", x => ms(x.metrics.latency_ms)],
    ["Tokens", x => x.metrics.input_tokens != null ? toks(x.metrics) : "no LLM call"],
  ];
  $("#cmpTable").innerHTML = `<div class="tablewrap"><table><tr><th></th>${BOT_ORDER.map(k => `<th style="color:${INFO.bots[k].color}">${esc(INFO.bots[k].name)}</th>`).join("")}</tr>` +
    rows.map(([n, fn]) => `<tr><td class="k">${n}</td>${cell(fn)}</tr>`).join("") + `</table></div>`;
}

/* ---------- settings dialog ---------- */
function renderStatus() {
  const s = cleanSet(), el = $("#status");
  const ready = s.api_key || INFO.llm.configured;
  el.className = "pill " + (ready ? "ok" : "warn");
  el.textContent = ready ? `LLM ready · ${s.model || INFO.llm.model}` : "No API key · RAG-only works";
}
$("#btnSettings").onclick = () => {
  const s = getSet(); $("#setProvider").value = s.provider || ""; $("#setKey").value = s.api_key || "";
  $("#setModel").value = s.model || ""; $("#setBase").value = s.base_url || ""; $("#dlgSettings").showModal();
};
$("#setForm").onsubmit = e => {
  if (e.submitter?.value !== "ok") return;
  localStorage.setItem("hb_settings", JSON.stringify({ provider: $("#setProvider").value, api_key: $("#setKey").value.trim(), model: $("#setModel").value.trim(), base_url: $("#setBase").value.trim() }));
  renderStatus();
};
$("#setClear").onclick = () => { localStorage.removeItem("hb_settings"); $("#dlgSettings").close(); renderStatus(); };

/* ---------- boot ---------- */
(async function () {
  INFO = await (await fetch("/api/info")).json();
  renderPicker(); renderChat(); renderChips(); renderStatus();
})();
