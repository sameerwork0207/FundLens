"""Regression coverage for market-query routing and yfinance response handling."""
from __future__ import annotations

import pandas as pd

from src.generation.generator import ResponseGenerator
from src.models.schemas import MarketSnapshot
from src.portfolio import Portfolio
from src.query_understanding import understand
from src.research import ResearchService
from src.models.schemas import EvidenceItem
from src.models.schemas import ExecutionTrace
from types import SimpleNamespace
import sys
from src import stock_data


class FakeRetriever:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def search(self, query: str):
        self.calls.append(query)
        return []


class FakeMarket:
    def __init__(self, snapshot: MarketSnapshot) -> None:
        self.snapshot = snapshot
        self.calls: list[dict[str, object]] = []

    def lookup(self, stock: str, period: str | None = None) -> MarketSnapshot:
        self.calls.append({"ticker": self.snapshot.ticker, "period": period or "quote", "status": self.snapshot.status})
        return self.snapshot


class RankingRetriever(FakeRetriever):
    def __init__(self, pdf_items=None):
        super().__init__()
        self.pdf_items = pdf_items or []

    def company_candidates(self, query="", limit=20):
        return [
            {"name": "Infosys", "sources": ["Stock & Fund-House Research Upload Test Document.pdf"]},
            {"name": "Trent", "sources": ["Portfolio holdings"]},
            {"name": "Reliance Industries", "sources": ["Portfolio holdings"]},
        ][:limit]

    @property
    def active_documents(self):
        return [item.source_name for item in self.pdf_items]

    def search(self, query: str, k=6):
        self.calls.append(query)
        return self.pdf_items[:k]


class RankingMarket:
    def __init__(self):
        self.calls = []
        self.returns = {"Infosys": 12.5, "Trent": 4.0, "Reliance Industries": -2.0}

    def lookup(self, stock, period=None):
        pct = self.returns[stock]
        snapshot = MarketSnapshot(stock_data.symbol_for(stock), period, {
            "symbol": stock_data.symbol_for(stock), "start_date": "2026-11-02", "end_date": "2026-12-01",
            "start_price": 100.0, "end_price": 100.0 * (1 + pct / 100), "return_pct": pct, "currency": "INR",
        }, "ok")
        call = {"ticker": snapshot.ticker, "period": period, "status": "ok", "cache_hit": False}
        snapshot.trace = call
        self.calls.append(call)
        return snapshot


def test_concatenated_misspelling_resolves_infosys_and_quarter():
    plan = understand("infoysdylast quater returns", Portfolio())
    assert plan["intent"] == "stock_performance"
    assert plan["stock_name"] == "Infosys"
    assert plan["period"] == "3mo"
    assert plan["needs_market_data"] is True


def test_period_parser_handles_month_quarter_year_and_ranges():
    portfolio = Portfolio()
    assert understand("Infosys last month price", portfolio)["period"] == "1mo"
    assert understand("Infosys 1 month ago price", portfolio)["period"] == "1mo"
    assert understand("Infosys last quarter returns", portfolio)["period"] == "3mo"
    assert understand("Infosys 1y performance", portfolio)["period"] == "1y"
    assert understand("Infosys YTD performance", portfolio)["period"] == "ytd"
    plan = understand("Infosys price 2026-08-01 to 2026-11-30", portfolio)
    assert plan["period"] == "2026-08-01:2026-11-30"
    assert plan["needs_market_data"] is True


def test_historical_price_query_passes_period_and_generates_real_historical_context():
    snapshot = MarketSnapshot("INFY.NS", "1mo", {
        "symbol": "INFY.NS", "period": "1mo", "start_date": "2026-11-02", "end_date": "2026-12-01",
        "start_price": 1400.0, "end_price": 1470.0, "latest_date": "2026-12-01", "latest_price": 1470.0,
        "price_change": 70.0, "return_pct": 5.0, "period_high": 1500.0, "period_low": 1380.0, "currency": "INR",
    }, "ok")
    retriever, market = FakeRetriever(), FakeMarket(snapshot)
    result = ResearchService(Portfolio(), retriever, market, ResponseGenerator(api_key="")).answer("Infosys last month price")
    assert market.calls[0]["period"] == "1mo"
    assert "2026-11-02 to 2026-12-01" in result.answer
    assert "INR +70.00" in result.answer
    assert "Period high / low" in result.answer
    assert "1mo" == result.api_calls[0]["parsed_period"]


def test_market_return_uses_market_context_without_holdings_fallback():
    snapshot = MarketSnapshot("INFY.NS", "3mo", {
        "symbol": "INFY.NS", "period": "3mo", "start_date": "2026-08-01", "end_date": "2026-11-28",
        "start_price": 1450.0, "end_price": 1510.0, "return_pct": 4.1379, "currency": "INR",
    }, "ok")
    retriever, market = FakeRetriever(), FakeMarket(snapshot)
    result = ResearchService(Portfolio(), retriever, market, ResponseGenerator(api_key="")).answer("infoysdylast quater returns")
    assert result.plan["intent"] == "stock_performance"
    assert not retriever.calls
    assert result.api_calls[0]["ticker"] == "INFY.NS"
    assert "`INFY.NS`" in result.answer
    assert "3mo (2026-08-01 to 2026-11-28)" in result.answer
    assert "INR" in result.answer


def test_market_error_is_not_misrepresented_as_a_document_result():
    snapshot = MarketSnapshot("INFY.NS", "3mo", {"error": "Yahoo Finance returned no usable data for INFY.NS, INFY.BO."}, "error")
    retriever, market = FakeRetriever(), FakeMarket(snapshot)
    result = ResearchService(Portfolio(), retriever, market, ResponseGenerator(api_key="")).answer("Infosys quarterly returns")
    assert not retriever.calls
    assert "Market data unavailable for Infosys" in result.answer
    assert "Yahoo Finance returned no usable data" in result.answer
    assert "portfolio-document result" in result.answer
    assert "holdings" not in result.answer.lower()


def test_yfinance_capability_question_has_a_direct_answer_without_lookup():
    snapshot = MarketSnapshot("unused", "quote", {}, "ok")
    retriever, market = FakeRetriever(), FakeMarket(snapshot)
    result = ResearchService(Portfolio(), retriever, market, ResponseGenerator(api_key="")).answer("you do have an api of yfinance?")
    assert result.plan["intent"] == "market_data_capability"
    assert not retriever.calls and not market.calls
    assert "supports on-demand Yahoo Finance market-data lookups through yfinance" in result.answer
    assert "NSE tickers first" in result.answer


def test_yfinance_uses_bse_when_nse_is_empty_and_reports_timeout_cleanly(monkeypatch):
    calls: list[str] = []

    class Ticker:
        def __init__(self, ticker: str) -> None:
            self.ticker = ticker

        def history(self, **_kwargs):
            calls.append(self.ticker)
            if self.ticker == "INFY.NS":
                return pd.DataFrame()
            return pd.DataFrame({"Close": [100.0, 110.0], "High": [105.0, 112.0], "Low": [98.0, 108.0]}, index=pd.to_datetime(["2026-09-01", "2026-12-01"]))

    monkeypatch.setattr(stock_data.yf, "Ticker", Ticker)
    data = stock_data.performance("Infosys", "3mo")
    assert calls == ["INFY.NS", "INFY.BO"]
    assert data["symbol"] == "INFY.BO"
    assert round(data["return_pct"], 6) == 10.0
    assert data["latest_date"] == "2026-12-01"
    assert data["price_change"] == 10.0
    assert data["period_high"] == 112.0 and data["period_low"] == 98.0

    class TimeoutTicker:
        def __init__(self, _ticker: str) -> None:
            pass

        def history(self, **_kwargs):
            raise TimeoutError("provider timed out")

    monkeypatch.setattr(stock_data.yf, "Ticker", TimeoutTicker)
    unavailable = stock_data.performance("Infosys", "3mo")
    assert "error" in unavailable
    assert "INFY.NS" in unavailable["error"] and "INFY.BO" in unavailable["error"]
    assert len(unavailable["attempts"]) == 2


def test_explicit_weekend_range_uses_buffer_and_available_trading_closes(monkeypatch):
    calls = []

    class Ticker:
        def __init__(self, ticker):
            self.ticker = ticker

        def history(self, **kwargs):
            calls.append(kwargs)
            return pd.DataFrame(
                {"Close": [100.0, 105.0], "High": [102.0, 106.0], "Low": [99.0, 103.0]},
                index=pd.to_datetime(["2026-11-27", "2026-11-30"]),
            )

    monkeypatch.setattr(stock_data.yf, "Ticker", Ticker)
    data = stock_data.performance("Infosys", "2026-11-28:2026-11-30")
    assert calls[0]["start"] == "2026-11-21"  # Nov 28 was Saturday; include a prior close.
    assert calls[0]["end"] == "2026-12-01"  # Yahoo end is exclusive.
    assert data["start_date"] == "2026-11-27"
    assert data["end_date"] == "2026-11-30"
    assert data["price_change"] == 5.0


def test_cross_company_max_return_ranks_candidates_from_market_and_pdf_sources():
    pdf = EvidenceItem("Companies discussed: Infosys outlook and quarterly results.", "uploaded_pdf", "Stock & Fund-House Research Upload Test Document.pdf", {"page": 1})
    retriever, market = RankingRetriever([pdf]), RankingMarket()
    query = "which company from the pdf had maximum return last month"
    result = ResearchService(Portfolio(), retriever, market, ResponseGenerator(api_key="")).answer(query)
    assert result.plan["intent"] == "market_ranking"
    assert len(market.calls) == 3
    assert "Top performer: Infosys (`INFY.NS`), +12.50%" in result.answer
    assert "Compared 3 of 3 candidate companies" in result.answer
    assert "Trent" in result.answer and "Reliance Industries" in result.answer
    assert any(item.source_name == pdf.source_name and "Infosys outlook" in item.content for item in result.evidence)
    assert len(result.api_calls) == 3


def test_market_ranking_detects_company_candidates_without_single_entity_resolution():
    plan = understand("out of all companies in the data, which company had the most returns last month", Portfolio())
    assert plan["intent"] == "market_ranking"
    assert plan["period"] == "1mo"
    assert plan["needs_market_data"] is True


def test_specific_company_return_query_keeps_referenced_pdf_context():
    pdf = EvidenceItem("Research note: Infosys expects revenue growth from cloud services.", "uploaded_pdf", "Stock & Fund-House Research Upload Test Document.pdf", {"page": 2})
    retriever = RankingRetriever([pdf])
    market = FakeMarket(MarketSnapshot("INFY.NS", "1mo", {
        "symbol": "INFY.NS", "period": "1mo", "start_date": "2026-11-02", "end_date": "2026-12-01",
        "start_price": 100.0, "end_price": 110.0, "return_pct": 10.0, "currency": "INR",
    }, "ok"))
    result = ResearchService(Portfolio(), retriever, market, ResponseGenerator(api_key="")).answer("Infosys returns from the PDF last month")
    assert result.plan["intent"] == "stock_performance"
    assert any(item.source_name == pdf.source_name and "cloud services" in item.content for item in result.evidence)
    assert "10.00%" in result.answer


def test_nestle_india_resolves_exactly_and_trace_never_uses_trent():
    query = "last month returns of Nestle India"
    plan = understand(query, Portfolio())
    assert plan["stock_name"] == "Nestle India"
    assert stock_data.symbol_for(plan["stock_name"]) == "NESTLEIND.NS"
    assert stock_data.symbol_candidates_for(plan["stock_name"]) == ["NESTLEIND.NS", "NESTLEIND.BO"]
    snapshot = MarketSnapshot("NESTLEIND.NS", "1mo", {
        "symbol": "NESTLEIND.NS", "start_date": "2026-11-02", "end_date": "2026-12-01",
        "start_price": 100.0, "end_price": 102.0, "return_pct": 2.0, "currency": "INR",
    }, "ok")
    retriever, market = FakeRetriever(), FakeMarket(snapshot)
    result = ResearchService(Portfolio(), retriever, market, ResponseGenerator(api_key="")).answer(query)
    trace = ExecutionTrace(query=query, intent=result.plan, api_calls=result.api_calls).to_dict()
    assert result.api_calls[0]["ticker"] == "NESTLEIND.NS"
    assert trace["entities"]["stock_name"] == "Nestle India"
    assert trace["external_calls"][0]["company"] == "Nestle India"
    assert trace["external_calls"][0]["ticker"] == "NESTLEIND.NS"
    assert trace["status"] == "ok" and trace["error"] is None


def test_canara_bank_runs_market_lookup_directly_without_groq_tool_call(monkeypatch):
    query = "Canara Bank returns last month"
    plan = understand(query, Portfolio())
    assert plan["stock_name"] == "Canara Bank"
    assert stock_data.symbol_for(plan["stock_name"]) == "CANBK.NS"
    assert stock_data.symbol_candidates_for(plan["stock_name"]) == ["CANBK.NS", "CANBK.BO"]

    completion_calls = []

    class FakeCompletions:
        def create(self, **kwargs):
            completion_calls.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Canara Bank returned +3.00% over the supplied period."))], usage=None)

    class FakeGroq:
        def __init__(self, **_kwargs):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setitem(sys.modules, "groq", SimpleNamespace(Groq=FakeGroq))
    snapshot = MarketSnapshot("CANBK.NS", "1mo", {
        "symbol": "CANBK.NS", "start_date": "2026-11-02", "end_date": "2026-12-01",
        "start_price": 100.0, "end_price": 103.0, "return_pct": 3.0, "currency": "INR",
    }, "ok")
    market = FakeMarket(snapshot)
    result = ResearchService(Portfolio(), FakeRetriever(), market, ResponseGenerator(api_key="test-key")).answer(query)
    trace = ExecutionTrace(query=query, intent=result.plan, api_calls=result.api_calls, response=result.answer, generation_mode=result.generation_mode, errors=[result.generation_error] if result.generation_error else []).to_dict()
    assert market.calls[0]["ticker"] == "CANBK.NS" and market.calls[0]["period"] == "1mo"
    assert result.generation_mode == "llm" and result.generation_error is None
    assert "tools" not in completion_calls[0] and "tool_choice" not in completion_calls[0]
    assert trace["entities"]["stock_name"] == "Canara Bank"
    assert trace["external_calls"][0]["ticker"] == "CANBK.NS"
    assert trace["status"] == "ok" and trace["errors"] == []
