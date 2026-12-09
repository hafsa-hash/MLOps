# Handbook Bots: LLM vs RAG vs LLM+RAG

A web app that puts three chatbots side by side, all answering questions about the
**CHRIST Student Handbook 2026-27**:

| Bot | What it does | Sees the handbook? |
|---|---|---|
| **LLM only** | Plain LLM answering from training memory | No |
| **RAG only** | Searches the handbook, shows the best passage word-for-word. No text generation | Yes (retrieval) |
| **LLM + RAG** | Retrieves passages, then the LLM writes a short answer **only from them** and cites pages | Yes (retrieval + LLM) |

**Tab 1 - Chatbot:** pick a bot and chat (each bot keeps its own conversation).
**Tab 2 - Comparison:** ask all three at once, run a 12-question auto-graded benchmark,
and read how the three differ (pipelines, matrix, handbook-derived conditions).

## Run it

1. Install Python 3.9+.
2. In this folder: `./run.sh` (Mac/Linux) or double-click `run.bat` (Windows).
   (Or manually: `pip install -r requirements.txt && python app.py`)
3. Open http://localhost:8000

**RAG only works immediately with no key.** For *LLM only* and *LLM + RAG* add an LLM:

* Click the **gear icon** in the app and paste a key, **or**
* copy `.env.example` to `.env` and fill it in.

Supported: **Anthropic** (default model `claude-haiku-5-5`) and any **OpenAI-compatible** API
(OpenAI, Groq, OpenRouter, or free local **Ollama** at `http://localhost:11434/v1`).

## Conditions built from the handbook (see `app.py`)

* Knowledge base = the handbook only (256 page-tagged passages); BM25 retrieval, top-5.
* If nothing relevant is found (relevance < 0.30) RAG and LLM+RAG say *"not in the handbook"*
  instead of guessing. The plain LLM has no such guard.
* LLM+RAG must cite printed page numbers `[p. 51]`, use only the supplied excerpts, apply rules to the
  student's own numbers (e.g. 92% attendance -> 4 marks), and flag batch/UG-PG/programme differences.
* The print handbook is *abridged*; bots point to the digital version (Student Life) when something is missing.
* A heuristic **figure check** compares numbers in each answer with the handbook passages
  retrieved for that question and flags unsupported ones.

## Files

```
app.py            Flask backend: bots, prompts, conditions, LLM calls
retriever.py      BM25 search (no dependencies)
ingest.py         PDF -> data/chunks.json   (only needed if you change the PDF)
data/handbook.pdf the uploaded handbook
data/chunks.json  prebuilt knowledge base
data/presets.json sample questions + handbook ground truth + grading patterns
static/           index.html, style.css, app.js (no build step)
```

## Use a different handbook / edit the test questions

Replace `data/handbook.pdf`, update the `SECTIONS` page list in `ingest.py`, run `python ingest.py`,
then edit `data/presets.json` (question, truth, pages, regex `must` patterns).

Your API key stays on your machine (browser storage -> your local server -> the LLM provider).
