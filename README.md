# FundLens AI

Investment research assistant for October 2026 disclosed equity portfolios in `data/holdings.pdf`. The CLE tasks PDF contains 11 houses and 25 ranked holdings each. The separate roadmap says five houses; the holdings document is authoritative for the corpus and count. These are portfolio disclosures, not monthly purchases.

## Features

- PyMuPDF ingestion validates all 11 houses and 25 sequential holdings into `data/holdings.json`.
- Exact structured lookup for holdings, fund holders, and overlap.
- Chroma vector retrieval using `all-MiniLM-L6-v2`, with lexical fallback.
- Optional grounded Groq responses; exact portfolio answers work without a key.
- Yahoo Finance prices and adjusted historical returns for mapped stocks.
- Streamlit chat with examples, source page references, and rebuild control.

## Setup

Use Python 3.11+. PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Put a rotated Groq key in `.env` for generated answers. The configured default is `openai/gpt-oss-120b`; override it with `GROQ_MODEL` if needed. Structured portfolio queries need no key. Source PDF is included at `data/holdings.pdf`.

## Run and evaluation

```powershell
python -m streamlit run app.py
pytest -q
```

The module-based Streamlit command avoids relying on the generated `streamlit.exe` launcher, which may be blocked by Windows Application Control. The app creates JSON and the vector index on first use. `python -m src.ingestion` parses and validates separately. `data/evaluation.json` includes ten representative queries.

## Architecture

Rules and aliases identify intent and entities. Exact holdings use deterministic lookups over JSON. Semantic queries use Chroma plus sentence-transformer embeddings or lexical fallback. Market requests map company names to Yahoo symbols, fetch history with yfinance, and report date/source. Optional Groq generation receives retrieved context.

## Limitations

The October 2026 data is a snapshot. Yahoo coverage varies and only common symbols are mapped. Quotes use latest available daily data and may be delayed. Groq needs a key and network. Embedding initialization may download a model; lexical fallback works if unavailable.

## Five-minute demo

1. “Which stocks do SBI and Nippon India both hold?” — overlap.
2. “Who holds Infosys?” — matching houses.
3. “Show me HDFC holdings” — source ranked list.
4. “What is Infosys current price?” — Yahoo value/date.
5. “How did Reliance perform over the last year?” — adjusted return/date range.

Explain the flow: PDF → validated holdings and searchable vector index → query matching → exact portfolio or Yahoo lookup → optional Groq grounded answer → sourced response.
