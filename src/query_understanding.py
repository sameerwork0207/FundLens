"""Rule-based intent, typo normalization, and entity extraction for FundLens."""
from __future__ import annotations

import re
from datetime import date

from src.models.schemas import QueryPlan
from src.portfolio import Portfolio

_MARKET_TERMS = ("price", "performance", "perform", "return", "returns", "historical", "market", "how has", "how did", "quarter", "quater", "quarterly")
_PERFORMANCE_TERMS = ("performance", "perform", "return", "returns", "how has", "how did", "quarter", "quater", "quarterly")
_RANKING_TERMS = ("maximum return", "max return", "most return", "highest return", "top performer", "best performer", "top performing", "best returns", "highest performing", "which share", "which company", "which stock")
_CAPABILITY_TERMS = ("yfinance", "yahoo finance", "market data api", "stock api", "market api")


def _normalized(query: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", query.lower())).strip()


def _period(query: str) -> str | None:
    q = _normalized(query)
    # Preserve explicit dates as an unambiguous range understood by stock_data.
    dates = re.findall(r"\b(20\d{2}-\d{1,2}-\d{1,2})\b", query)
    if len(dates) >= 2:
        try:
            start, end = (date.fromisoformat(value) for value in dates[:2])
            if start <= end:
                return f"{start.isoformat()}:{end.isoformat()}"
        except ValueError:
            pass
    if re.search(r"\bytd\b|year to date", q):
        return "ytd"
    if "last month" in q or re.search(r"\b(?:1|one) month(?: ago)?\b", q):
        return "1mo"
    if "last quarter" in q or "last quater" in q or re.search(r"\b(?:3|three) months?(?: ago)?\b", q):
        return "3mo"
    if re.search(r"\b(?:6|six) months?(?: ago)?\b", q):
        return "6mo"
    if re.search(r"\b(?:1|one|last) years?(?: ago)?\b|\b1y\b", q):
        return "1y"
    if any(term in q for term in ("last quarter", "last quater", "quarterly", "quarter", "quater")):
        return "3mo"
    if any(term in q for term in ("5 year", "five year", "5 years")):
        return "5y"
    if "ytd" in q or "year to date" in q:
        return "ytd"
    if any(term in q for term in ("last year", "1 year", "one year", "12 month")):
        return "1y"
    if "6 month" in q:
        return "6mo"
    if "3 month" in q:
        return "3mo"
    return None


def understand_plan(query: str, portfolio: Portfolio | None = None) -> QueryPlan:
    """Resolve a query into a typed intent, entities, and market-data requirement."""
    portfolio = portfolio or Portfolio()
    lowered = _normalized(query)
    funds = portfolio.resolve_funds(query)
    stocks = portfolio.stock_names(query)
    market = any(term in lowered for term in _MARKET_TERMS) or _period(query) is not None
    capability = any(term in lowered for term in _CAPABILITY_TERMS)
    period = _period(query)
    ranking = any(term in lowered for term in _RANKING_TERMS) and (period is not None or any(term in lowered for term in _MARKET_TERMS))
    if capability:
        intent, needs_market = "market_data_capability", False
    elif len(funds) >= 2 and any(term in lowered for term in ("common", "both", "compare", "between", "overlap", "shared")):
        intent, needs_market = "common_holdings", False
    elif ranking:
        intent, needs_market = "market_ranking", True
    elif market and stocks and (funds or "who holds" in lowered or "which funds hold" in lowered):
        intent, needs_market = "combined_research", True
    elif market and stocks:
        intent, needs_market = ("stock_performance" if any(term in lowered for term in _PERFORMANCE_TERMS) else "stock_price"), True
    elif market:
        # An unresolved market query must never be sent through a documents-only answer path.
        intent, needs_market = "market_data_unresolved", True
    elif stocks and any(term in lowered for term in ("who", "which fund", "fund houses", "houses hold", "held by")):
        intent, needs_market = "stock_fund_houses", False
    elif funds:
        intent, needs_market = "fund_holdings", False
    else:
        intent, needs_market = "general_question", False
    return QueryPlan(query, intent, funds, stocks, period, needs_market)


def understand(query: str, portfolio: Portfolio | None = None) -> dict[str, object]:
    """Return the historical dictionary interface used by the Streamlit app."""
    plan = understand_plan(query, portfolio)
    return {"intent": plan.intent, "fund_houses": plan.fund_houses,
            "stock_name": plan.stock_names[0] if plan.stock_names else None,
            "stock_names": plan.stock_names, "period": plan.period,
            "needs_market_data": plan.needs_market_data, "ranking": plan.intent == "market_ranking"}
