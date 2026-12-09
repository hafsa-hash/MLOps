"""
retriever.py - a small, dependency-free BM25 retriever over the handbook chunks.

Why BM25 and not embeddings?  It runs instantly with zero downloads, works offline,
and is excellent for a policy document full of exact terms ("85%", "MSE", "CIA").
Swap `Retriever.search` for a vector search later without touching the rest of the app.
"""
import json, math, re
from collections import Counter
from pathlib import Path

STOP = set("""a an the of to in on for and or is are was were be been being what which who whom how when where why
do does did can could should would will shall may might must i me my we our you your it its this that these those
at by from with as if than then so such any all there their they them he she his her about into over under up down
out per via also get got have has had tell please explain give me""".split())

# Light student-language -> handbook-language bridge (kept tiny and transparent).
EXPAND = {
    "cellphone": "mobile phone", "phone": "mobile phone", "phones": "mobile phones",
    "clothes": "dress code attire", "dress": "dress code attire", "wear": "dress code attire",
    "uniform": "dress code attire", "jeans": "jeans prohibited attire",
    "backlog": "arrear supplementary", "backlogs": "arrear supplementary",
    "retest": "repeat", "bunk": "attendance", "bunking": "attendance",
    "borrow": "borrowing books loan", "lend": "borrowing books loan",
    "recheck": "revaluation re-evaluation", "revaluate": "revaluation", "revalue": "revaluation",
    "fail": "supplementary repeat minimum", "pass": "minimum pass aggregate",
    "class": "classroom", "classes": "classroom", "ragging": "ragging", "hostel": "hostel residences", "scholar": "scholarship",
}


def stem(w):
    if w.isdigit() or "%" in w or len(w) <= 3:
        return w
    for suf, rep in (("ies", "y"), ("sses", "ss"), ("ing", ""), ("edly", ""), ("ed", ""), ("es", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            if suf == "s" and w.endswith("ss"):
                continue
            return w[: len(w) - len(suf)] + rep
    return w


def tokenize(text, keep_stop=False):
    toks = re.findall(r"[a-z]+|\d+%?", text.lower().replace("’", "'"))
    out = []
    for t in toks:
        if not keep_stop and t in STOP:
            continue
        out.append(stem(t))
    return out


def expand_query(q):
    words = re.findall(r"[a-z]+", q.lower())
    extra = " ".join(EXPAND[w] for w in words if w in EXPAND)
    return q + " " + extra if extra else q


class Retriever:
    def __init__(self, path):
        self.chunks = json.loads(Path(path).read_text(encoding="utf-8"))
        self.k1, self.b = 1.5, 0.75
        self.docs, self.bigrams = [], []
        for c in self.chunks:
            toks = tokenize(c["text"]) + tokenize(c["section"]) * 2   # section name gets a small boost
            self.docs.append(Counter(toks))
            ts = tokenize(c["text"])
            self.bigrams.append({(a, b) for a, b in zip(ts, ts[1:])})
        self.lens = [sum(d.values()) for d in self.docs]
        self.avg = sum(self.lens) / len(self.lens)
        df = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.max_idf = math.log(1 + (n + 0.5) / 0.5)
        self.full_text = "\n".join(c["text"] for c in self.chunks)

    def search(self, query, k=4):
        q_terms = list(dict.fromkeys(tokenize(expand_query(query))))
        qt = tokenize(query)
        q_bi = list(zip(qt, qt[1:]))          # phrase bonus: "end semester", "repeat mse" ...
        if not q_terms:
            return [], 0.0, []
        scored = []
        for i, d in enumerate(self.docs):
            s, norm = 0.0, self.k1 * (1 - self.b + self.b * self.lens[i] / self.avg)
            for t in q_terms:
                f = d.get(t, 0)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + norm)
            if s > 0:
                for bg in q_bi:
                    if bg in self.bigrams[i]:
                        s += 0.6 * (self.idf.get(bg[0], 0) + self.idf.get(bg[1], 0)) / 2
                scored.append((s, i))
        scored.sort(reverse=True)
        hits = []
        total_idf = sum(self.idf.get(t, self.max_idf) for t in q_terms)
        for s, i in scored[:k]:
            matched = [t for t in q_terms if t in self.docs[i]]
            cov = sum(self.idf[t] for t in matched) / total_idf if total_idf else 0
            c = self.chunks[i]
            hits.append({**c, "score": round(s, 2), "coverage": round(cov, 2), "matched": matched})
        confidence = hits[0]["coverage"] if hits else 0.0
        return hits, confidence, q_terms

    @staticmethod
    def best_excerpt(text, q_terms, window=12):
        """Pick the most query-relevant run of lines from a chunk (extractive 'answer')."""
        lines = [l for l in text.splitlines() if l.strip()]
        if len(lines) <= window:
            return "\n".join(lines)
        qs = set(q_terms)
        sc = [len(qs & set(tokenize(l))) for l in lines]
        best, bi = -1, 0
        for i in range(len(lines) - window + 1):
            s = sum(sc[i:i + window])
            if s > best:
                best, bi = s, i
        return "\n".join(lines[bi:bi + window])
