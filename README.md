# Christ Chatbot: LLM vs RAG vs LLM+RAG

A web app that puts three chatbots side by side so you can compare how a plain LLM, retrieval-only search, and a grounded LLM+RAG pipeline answer the same question:

| Bot | What it does | Uses documents? |
|---|---|---|
| **LLM only** | Pure AI answers directly from the model's own knowledge | No |
| **RAG only** | Document lookup only; shows the closest matching passages verbatim (no text generation) | Yes (retrieval) |
| **LLM + RAG** | Retrieves relevant passages, then writes a concise answer only from them with page citations | Yes (retrieval + LLM) |

- **Tab 1 - Chatbot:** Pick a bot and chat (each bot keeps its own conversation history) with 5 quick suggestion chips.
- **Tab 2 - Comparison:** Ask all three bots at once, view the closest retrieved passage, compare their answers side by side, and check a summary table (knowledge base usage, pages cited, figure verification, refusal status, latency, and token usage).

## Run it

1. Install Python 3.9+.
2. In this folder, run `./run.sh` (Mac/Linux) or double-click `run.bat` (Windows).
   (Or manually: `pip install -r requirements.txt && python app.py`)
3. Open http://localhost:8000

**RAG only works immediately with no API key.** For *LLM only* and *LLM + RAG*, configure an LLM:

- Click the **gear icon (⚙)** in the top right of the app and enter your settings, **or**
- Copy `.env.example` to `.env` and fill it in.

Supported providers:
- **Anthropic** (default model `claude-haiku-5-5`)
- Any **OpenAI-compatible** API:
  - **OpenAI** (`https://api.openai.com/v1`)
  - **Google Gemini / AI Studio** (`https://generativelanguage.googleapis.com/v1beta/openai`, e.g. `gemini-3.5-flash-lite`)
  - **Groq**, **OpenRouter**, or free local **Ollama** (`http://localhost:11434/v1`)

## How retrieval & grounding work (see `app.py`)

- Knowledge base = 256 page-tagged passages in `data/chunks.json` (extracted from `data/handbook.pdf`), searched with BM25 (`retriever.py`, top 5 passages).
- If nothing relevant is found (`relevance < 0.30`), **RAG only** and **LLM + RAG** decline instead of guessing. **LLM only** has no document guard and answers from general model knowledge.
- **LLM + RAG** is instructed to use only the retrieved excerpts and cite printed page numbers like `[p. 87]`.
- A heuristic **figure check** (`figure_check` in `app.py`) compares numbers/percentages in each answer against the retrieved passages and flags any unsupported figures.

## Files

```text
app.py             Flask backend: bots, prompts, LLM calls, figure check
retriever.py       BM25 keyword search (no external dependencies)
ingest.py          PDF -> data/chunks.json (only needed if you change the PDF)
data/handbook.pdf  Source PDF document
data/chunks.json   Prebuilt 256-passage knowledge base
data/presets.json  Preset questions (5 shown via SUGGESTION_IDS in static/app.js)
static/            index.html, style.css, app.js (no build step)
requirements.txt   Python dependencies (flask, requests)
.env.example       Sample environment configuration
run.sh / run.bat   Quick-start launcher scripts
```

## Use a different PDF / edit suggestion chips

- Replace `data/handbook.pdf`, update the `SECTIONS` page list in `ingest.py` if needed, and run `python ingest.py`.
- Edit `data/presets.json` and `SUGGESTION_IDS` in `static/app.js` to customize the clickable suggestion chips.

Your API key stays on your machine (browser `localStorage` → your local Flask server → the LLM provider).
