"""LLM generation with a deterministic structured fallback."""
import os
from typing import Any

DEFAULT_MODEL = "llama-3.3-70b-versatile"


class ResponseGenerator:
    """Attempt grounded Groq output, then render evidence safely without an API."""
    def __init__(self, api_key: str | None = None, model: str | None = None, context_budget: int = 9000) -> None:
        self.api_key = (api_key if api_key is not None else os.getenv("GROQ_API_KEY", "")).strip()
        self.model = (model or os.getenv("GROQ_MODEL", DEFAULT_MODEL)).strip()
        self.mode = "fallback"
        self.error: str | None = None
        self.token_usage: int | None = None
        self.context_budget = context_budget

    def generate(self, query: str, evidence: list[Any]) -> str:
        """Generate a grounded response, falling back on absent credentials or API errors."""
        # Character budgeting bounds prompt growth when many PDFs and market sources match.
        remaining = self.context_budget
        sections = []
        for item in evidence:
            section = f"[{item.source_type}: {item.source_name}] {item.content}"
            if remaining <= 0:
                break
            sections.append(section[:remaining])
            remaining -= len(section)
        context = "\n\n".join(sections)
        if self.api_key and context:
            try:
                from groq import Groq
                result = Groq(api_key=self.api_key, timeout=20.0, max_retries=0).chat.completions.create(
                    model=self.model,
                    messages=[{"role": "system", "content": "Answer accurately using only supplied evidence. Keep sources, tickers, units, and dates clear. Do not call tools or emit tool-call JSON; market lookups are executed by the application and supplied as evidence. Direct market_data and market_ranking evidence is authoritative for market questions: never claim a market question is absent from portfolio documents when market evidence or a market error is supplied. If uploaded_pdf evidence is supplied, use it and never claim the PDF is unavailable; if uploaded_pdf_status says no searchable chunks were retrieved, explain that specific status and name the active PDF."}, {"role": "user", "content": f"Question: {query}\n\nEvidence:\n{context}"}],
                    temperature=0.1,
                )
                answer = result.choices[0].message.content
                if answer:
                    self.mode = "llm"
                    self.token_usage = getattr(getattr(result, "usage", None), "total_tokens", None)
                    return answer
                self.error = "Empty response from Groq"
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
        return self.fallback(query, evidence)

    @staticmethod
    def fallback(query: str, evidence: list[Any]) -> str:
        """Render retrieved records with explicit source labels."""
        if not evidence:
            return "I could not find supporting evidence. Please name a disclosed fund house, stock, or upload a relevant PDF."
        # Put direct market/capability output first so portfolio chunks cannot mask it.
        priority = [e for e in evidence if e.source_type in {"market_data", "market_capability", "market_ranking", "uploaded_pdf_status"}]
        remainder = [e for e in evidence if e.source_type not in {"market_data", "market_capability", "market_ranking", "uploaded_pdf_status"}]
        sections = [f"{e.content}\n\n**Source:** {e.source_name}" for e in priority]
        sections.extend(f"### Portfolio or document context\n\n{e.content}\n\n**Source:** {e.source_name}" for e in remainder)
        return "\n\n".join(sections)
