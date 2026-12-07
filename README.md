# FundLens AI

Investment research assistant for the October 2026 equity disclosures in `data/holdings.pdf`. The holdings PDF is the corpus source and contains 11 fund houses with 25 ranked holdings each. These are disclosed holdings, not monthly purchases.

## Architecture

`app.py` is the Streamlit composition layer. `src/models` contains shared query, evidence, market snapshot, and trace schemas. `src/ingestion.py` parses and validates the base disclosure and extracts uploaded PDFs with PyMuPDF. `src/retrieval/service.py` combines deterministic portfolio lookups with ChromaDB semantic search (lexical fallback). `src/market_data` wraps yfinance with in-process TTL caching and per-call status. `src/generation` attempts grounded Groq generation and formats retrieved evidence deterministically when credentials or the API are unavailable. `src/observability` persists end-to-end inputs and outputs in SQLite.

## Setup and run

Python 3.11+ is recommended. In PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -m streamlit run app.py
```

Set `GROQ_API_KEY` and optionally `GROQ_MODEL` in `.env` to enable Groq. The default model is `llama-3.3-70b-versatile`. Exact retrieved evidence remains available without an API key. The first ChromaDB use may download the `all-MiniLM-L6-v2` embedding model; lexical retrieval is used when vector initialization fails.

## Uploading PDFs and research context

Use **Add research PDFs** in the sidebar to add one or more PDFs to the active Streamlit session. FundLens computes a SHA-256 content hash, extracts page text and detectable tables, chunks text with page and upload timestamps, and indexes the chunks without replacing the base holdings. Re-uploading the same content in the active session is idempotent. Uploaded documents remain active for that session; upload them again after starting a fresh session.

Queries can combine portfolio evidence, matching uploaded document chunks, and one or more mapped Yahoo Finance symbols. Market requests are cached in memory for five minutes by symbol and period. Evidence includes source labels, and generation applies a 9,000-character context budget.

## Traces and monitoring

Each completed query is recorded in `data/fundlens_traces.sqlite3`. The **Recent traces** tab shows query input, parsed intent, active sources, retrieval previews, market calls and cache status, output, generation mode, errors, and latency. The database is local runtime data and is ignored by Git.

## Tests and evaluation

```powershell
pytest -q
```

Tests cover base PDF validation and exact portfolio behavior, runtime PDF hashing and page metadata, merged portfolio/document retrieval, deterministic generation fallback, and SQLite trace persistence. `data/evaluation.json` contains representative intent examples. To rebuild the base JSON, run `python -m src.ingestion`.

## Limitations

Portfolio data is a fixed October 2026 snapshot. Yahoo Finance coverage varies and only mapped Indian symbols are supported. Prices are latest available daily data and may be delayed. Uploaded documents are session-scoped; SQLite traces persist across sessions. Groq and yfinance require network access.
