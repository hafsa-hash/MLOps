"""
app.py - Flask backend for "Handbook Bots: LLM vs RAG vs LLM+RAG".

Three bots answer questions about the CHRIST Student Handbook 2026-27:
  llm      - a plain LLM. No handbook access. Answers from training data.
  rag      - retrieval only. Finds the best handbook passages, no text generation.
  llm_rag  - retrieval + LLM. The LLM must answer ONLY from the retrieved passages and cite pages.
"""
import json, os, re, time
from pathlib import Path

import requests
from flask import Flask, jsonify, request, send_from_directory

from retriever import Retriever

ROOT = Path(__file__).parent


# ---------------------------------------------------------------- tiny .env loader
def load_env(path=ROOT / ".env"):
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()

# ---------------------------------------------------------------- handbook-derived conditions
TOP_K = 5              # passages retrieved per question
REFUSE_BELOW = 0.30    # weighted query-term coverage under which the handbook is judged "not relevant"
HIGH_ABOVE = 0.60
MAX_HISTORY = 6        # previous messages sent to the LLM
MAX_TOKENS = 450

LLM_SYSTEM = (
    "You are a helpful general-purpose AI assistant. Answer concisely (under 150 words) in plain text."
)

LLM_RAG_SYSTEM = """You are a grounded AI assistant. \
You answer questions using ONLY the excerpts supplied in the user's message.

Rules:
1. Ground every fact in the excerpts. Never add numbers, dates, fees, names or policies that are not in them.
2. Cite the page for each fact, like [p. 51]. Use the page shown in each excerpt header.
3. If the excerpts do not answer the question, reply: "I couldn't find this in the knowledge base." Do not guess.
4. You may apply a rule to the user's own numbers - show the rule you used.
5. If a rule depends on specific conditions (programme, batch, level, etc.), say so clearly.
6. Be concise (under 150 words). Plain text; short bullet points are fine."""

NOT_FOUND = "I couldn't find relevant information for this in the knowledge base."

SMALLTALK = re.compile(r"^\s*(hi+|hello|hey|thanks|thank you|thx|ok|okay|bye|good (morning|afternoon|evening))\b[\s!.?]*$", re.I)

BOTS = {
    "llm": {
        "name": "LLM only", "short": "Plain LLM",
        "tagline": "Answers directly using the AI model's own knowledge.",
        "sees": "Pure AI answers", "color": "#d97706"},
    "rag": {
        "name": "RAG only", "short": "Retrieval",
        "tagline": "Finds and shows exact matching text from the documents.",
        "sees": "Document lookup only", "color": "#0d9488"},
    "llm_rag": {
        "name": "LLM + RAG", "short": "Grounded LLM",
        "tagline": "Finds relevant text from the documents and writes a clear answer with sources.",
        "sees": "Document lookup + AI", "color": "#4f46e5"},
}

R = Retriever(ROOT / "data" / "chunks.json")
PRESETS = json.loads((ROOT / "data" / "presets.json").read_text(encoding="utf-8"))

CONDITIONS = [
    {"title": "Knowledge source", "text": f"Only the CHRIST Student Handbook 2026-27 (print edition, 109 pages), split into {len(R.chunks)} page-tagged passages."},
    {"title": "Scope", "text": "Academic calendar, programmes, NEP guidelines, assessment & promotion (attendance, CIA, MSE, ESE, revaluation, supplementary), fee concession & scholarships, regulations & code of conduct, library, campuses, centres."},
    {"title": "Retrieval", "text": f"BM25 keyword search over ~600-character passages. Top {TOP_K} passages per question; relevance below {REFUSE_BELOW:.2f} is treated as 'not in the handbook'."},
    {"title": "Out-of-scope rule", "text": "RAG and LLM+RAG must say 'not found' when the handbook has no answer. The plain LLM has no such guard, so it tends to answer anyway."},
    {"title": "Citation rule", "text": "LLM+RAG must cite the printed page of every fact, e.g. [p. 51]. The answer is only as good as the page it points to."},
    {"title": "Batch & programme rule", "text": "Where a rule differs by UG/PG, batch (2023 vs 2024 onwards) or programme length, LLM+RAG must say so instead of picking one."},
    {"title": "Abridged edition", "text": "The print handbook is abridged; the digital version under Student Life is the complete one. Bots point students there when something is missing."},
]


# ---------------------------------------------------------------- LLM providers
class LLMError(Exception):
    pass


def resolve_settings(s):
    s = s or {}
    provider = (s.get("provider") or os.getenv("LLM_PROVIDER") or "").lower()
    if not provider:
        provider = "openai" if (os.getenv("OPENAI_API_KEY") and not os.getenv("ANTHROPIC_API_KEY")) else "anthropic"
    if provider == "anthropic":
        return dict(provider=provider,
                    api_key=s.get("api_key") or os.getenv("ANTHROPIC_API_KEY", ""),
                    model=s.get("model") or os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5"),
                    base_url=(s.get("base_url") or os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com")).rstrip("/"))
    if provider == "openai":
        return dict(provider=provider,
                    api_key=s.get("api_key") or os.getenv("OPENAI_API_KEY", ""),
                    model=s.get("model") or os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    base_url=(s.get("base_url") or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/"))
    if provider == "mock":
        return dict(provider="mock", api_key="", model="mock", base_url="")
    raise LLMError(f"Unknown provider '{provider}'. Use anthropic, openai or mock.")


def call_llm(cfg, system, messages):
    """Returns (text, input_tokens, output_tokens)."""
    p = cfg["provider"]
    if p == "mock":
        return mock_llm(system, messages)
    local = cfg["base_url"].startswith(("http://localhost", "http://127.0.0.1"))
    if not cfg["api_key"] and not local:
        raise LLMError("No API key set. Add it in Settings (gear icon) or in the .env file. RAG-only works without a key.")
    try:
        if p == "anthropic":
            r = requests.post(f"{cfg['base_url']}/v1/messages", timeout=60,
                              headers={"x-api-key": cfg["api_key"], "anthropic-version": "2023-06-01", "content-type": "application/json"},
                              json={"model": cfg["model"], "max_tokens": MAX_TOKENS, "system": system, "messages": messages})
        else:
            r = requests.post(f"{cfg['base_url']}/chat/completions", timeout=60,
                              headers={"Authorization": f"Bearer {cfg['api_key'] or 'none'}", "content-type": "application/json"},
                              json={"model": cfg["model"], "max_tokens": MAX_TOKENS,
                                    "messages": [{"role": "system", "content": system}] + messages})
    except requests.RequestException as e:
        raise LLMError(f"Could not reach the LLM API: {e.__class__.__name__}. Check your internet connection / base URL.")
    if r.status_code != 200:
        try:
            detail = r.json().get("error", {})
            detail = detail.get("message") if isinstance(detail, dict) else str(detail)
        except Exception:
            detail = r.text[:200]
        hint = {401: "API key rejected.", 403: "Access denied for this key/model.", 404: "Model or URL not found.",
                429: "Rate limit hit - wait a moment and retry."}.get(r.status_code, "")
        raise LLMError(f"LLM API error {r.status_code}. {hint} {detail or ''}".strip())
    j = r.json()
    if p == "anthropic":
        text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
        u = j.get("usage", {})
        return text.strip(), u.get("input_tokens"), u.get("output_tokens")
    text = j["choices"][0]["message"]["content"] or ""
    u = j.get("usage", {})
    return text.strip(), u.get("prompt_tokens"), u.get("completion_tokens")


def mock_llm(system, messages):
    """UI-testing stand-in (LLM_PROVIDER=mock). NOT a real model."""
    last = messages[-1]["content"]
    if system.startswith("You are a grounded AI assistant"):
        m = re.search(r"\| p\. (\d+)", last)
        if not m:
            return "[mock] " + NOT_FOUND, 300, 30
        return f"[mock] Based on the excerpt, the rule is stated on this page [p. {m.group(1)}].", 600, 40
    return "[mock] Most universities require around 75% attendance and a pass mark of 35%.", 80, 25


# ---------------------------------------------------------------- helpers
def retrieval_query(msg, history):
    """Short follow-ups ('and for PG?') borrow the previous user question for retrieval."""
    from retriever import tokenize
    if len(tokenize(msg)) < 3:
        prev = [h["content"] for h in history if h.get("role") == "user"]
        if prev:
            return prev[-1] + " " + msg
    return msg


FIG = re.compile(r"(?:₹|Rs\.?\s?|INR\s?|US\s?\$|\$)?\d[\d,]*(?:\.\d+)?\s?%?")


def figures(text, drop_citations=True):
    if drop_citations:
        text = re.sub(r"\[p\.[^\]]*\]", " ", text)                 # page citations, e.g. [p. 51] or [p. 51 · Section]
        text = re.sub(r"Handbook 2026-(20)?27", " ", text)           # the handbook's own name is not a claim
    out = []
    for m in FIG.finditer(text):
        raw = m.group(0).strip()
        pct = raw.endswith("%")
        num = re.sub(r"[^\d.]", "", raw).rstrip(".")
        if not num:
            continue
        if not pct and len(num.replace(".", "")) < 2 and not re.match(r"(₹|Rs|INR|\$|US)", raw):
            continue  # ignore lone single digits like "2 books" - too noisy
        out.append((num, pct, raw))
    return out


def figure_check(answer, ref_hits):
    ref = " ".join(h["text"] for h in ref_hits)
    ref_figs = {(n, p) for n, p, _ in figures(ref, drop_citations=False)} | {(n, False) for n, _, _ in figures(ref, drop_citations=False)}
    seen, supported, unsupported = set(), [], []
    for n, pct, raw in figures(answer):
        key = (n, pct)
        if key in seen:
            continue
        seen.add(key)
        ok = key in ref_figs if pct else (n, False) in ref_figs
        (supported if ok else unsupported).append(raw)
    return {"supported": supported, "unsupported": unsupported}


def source_payload(hits, with_excerpt=False, q_terms=None):
    out = []
    for h in hits:
        d = {"page": h["page"], "section": h["section"], "score": h["score"], "coverage": h["coverage"], "text": h["text"]}
        if with_excerpt:
            d["excerpt"] = Retriever.best_excerpt(h["text"], q_terms or [])
        out.append(d)
    return out


def confidence_label(c):
    return "high" if c >= HIGH_ABOVE else "medium" if c >= REFUSE_BELOW else "low"


def page_label(p):
    return f"p. {p}" if p else "front matter"


# ---------------------------------------------------------------- core
def answer(bot, msg, history, settings):
    history = [h for h in history if h.get("role") in ("user", "assistant") and h.get("content")][-MAX_HISTORY:]
    q = retrieval_query(msg, history)

    t = time.perf_counter()
    hits, conf, q_terms = R.search(q, k=TOP_K)
    r_ms = (time.perf_counter() - t) * 1000          # time to search the handbook

    res = {"bot": bot, "answer": "", "sources": [], "error": None, "terms": q_terms,
           "metrics": {"latency_ms": 0, "retrieval_ms": None, "input_tokens": None, "output_tokens": None, "model": None},
           "flags": {"used_handbook": bot != "llm", "refused": False, "has_citation": False,
                     "confidence": confidence_label(conf), "relevance": conf}}
    small = bool(SMALLTALK.match(msg))
    m = res["metrics"]

    if bot == "rag":
        m["retrieval_ms"] = round(r_ms, 1)
        t = time.perf_counter()
        if small:
            res["answer"] = "Hi! I'm the retrieval-only bot. Ask a question and I'll show you the matching passages."
        elif not hits or conf < REFUSE_BELOW:
            res["flags"]["refused"] = True
            res["answer"] = "No passage in the knowledge base closely matches this question."
            res["sources"] = source_payload(hits[:2], True, q_terms)   # shown as weak matches
        else:
            res["sources"] = source_payload(hits, True, q_terms)
            top = res["sources"][0]
            res["answer"] = f"{top['excerpt']}\n[{page_label(top['page'])} · {top['section']}]"
            res["flags"]["has_citation"] = True
        m["latency_ms"] = round(r_ms + (time.perf_counter() - t) * 1000, 1)

    elif bot == "llm":
        cfg = resolve_settings(settings)
        m["model"] = cfg["model"]
        try:
            t = time.perf_counter()
            text, i, o = call_llm(cfg, LLM_SYSTEM, history + [{"role": "user", "content": msg}])
            m.update(latency_ms=round((time.perf_counter() - t) * 1000, 1), input_tokens=i, output_tokens=o)
            res["answer"] = text
        except LLMError as e:
            res["error"] = str(e)

    elif bot == "llm_rag":
        cfg = resolve_settings(settings)
        m["model"] = cfg["model"]
        m["retrieval_ms"] = round(r_ms, 1)
        if not small and (not hits or conf < REFUSE_BELOW):
            res["flags"]["refused"] = True
            res["answer"] = NOT_FOUND
            res["sources"] = source_payload(hits[:2])
            m["latency_ms"] = round(r_ms, 1)
        else:
            if small:
                user_content, res["flags"]["used_handbook"] = msg, False
            else:
                ctx = "\n\n".join(f"[Excerpt {n+1} | {page_label(h['page'])} | {h['section']}]\n{h['text']}" for n, h in enumerate(hits))
                user_content = f"Retrieved excerpts:\n\n{ctx}\n\n---\nQuestion: {msg}"
                res["sources"] = source_payload(hits)
            try:
                t = time.perf_counter()
                text, i, o = call_llm(cfg, LLM_RAG_SYSTEM, history + [{"role": "user", "content": user_content}])
                m.update(latency_ms=round(r_ms + (time.perf_counter() - t) * 1000, 1), input_tokens=i, output_tokens=o)
                res["answer"] = text
                res["flags"]["has_citation"] = bool(re.search(r"\[p\.?\s*\d", text))
                res["flags"]["refused"] = "couldn't find this in the knowledge base" in text.lower()
            except LLMError as e:
                res["error"] = str(e)
    else:
        res["error"] = f"Unknown bot '{bot}'."

    # heuristic: do the numbers in the answer appear in the handbook passages found for this question?
    if res["flags"]["refused"]:
        res["check"] = {"supported": [], "unsupported": []}
    elif res["answer"] and not small and hits and conf >= REFUSE_BELOW:
        res["check"] = figure_check(res["answer"], hits)
    else:
        res["check"] = {"supported": [], "unsupported": figure_check(res["answer"], [])["unsupported"] if (res["answer"] and bot == "llm" and not small) else []}
    return res


# ---------------------------------------------------------------- web
app = Flask(__name__, static_folder="static", static_url_path="")


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/api/info")
def info():
    try:
        cfg = resolve_settings({})
        configured = bool(cfg["api_key"]) or cfg["provider"] == "mock" or cfg["base_url"].startswith(("http://localhost", "http://127.0.0.1"))
        llm = {"provider": cfg["provider"], "model": cfg["model"], "configured": configured}
    except LLMError:
        llm = {"provider": "?", "model": "?", "configured": False}
    pages = [c["page"] for c in R.chunks if c["page"]]
    return jsonify({"bots": BOTS, "conditions": CONDITIONS, "llm": llm,
                    "kb": {"chunks": len(R.chunks), "pages": max(pages) if pages else 0, "top_k": TOP_K, "refuse_below": REFUSE_BELOW},
                    "defaults": {"anthropic_model": os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5"), "openai_model": os.getenv("OPENAI_MODEL", "gpt-4o-mini")},
                    "presets": PRESETS})


@app.post("/api/chat")
def chat():
    d = request.get_json(force=True, silent=True) or {}
    msg = (d.get("message") or "").strip()
    if not msg:
        return jsonify({"error": "Empty message."}), 400
    try:
        return jsonify(answer(d.get("bot", ""), msg[:1500], d.get("history") or [], d.get("settings")))
    except LLMError as e:
        return jsonify({"bot": d.get("bot"), "answer": "", "sources": [], "error": str(e), "metrics": {}, "flags": {}, "check": {}})


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    print(f"\n  Handbook Bots running ->  http://localhost:{port}\n")
    app.run(host="127.0.0.1", port=port, debug=False)
