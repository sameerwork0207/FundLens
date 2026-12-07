"""Application service that keeps market, portfolio, and generation contexts separate."""
from __future__ import annotations

from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from src.generation.generator import ResponseGenerator
from src.market_data.service import MarketDataService
from src.models.schemas import EvidenceItem
from src.portfolio import Portfolio
from src.query_understanding import understand
from src.retrieval.service import RetrievalService
from src.stock_data import symbol_for


@dataclass
class ResearchResult:
    answer: str
    plan: dict[str, object]
    evidence: list[EvidenceItem]
    api_calls: list[dict[str, Any]]
    generation_mode: str
    generation_error: str | None
    token_usage: int | None


def _capability_evidence() -> EvidenceItem:
    return EvidenceItem(
        "FundLens supports on-demand Yahoo Finance market-data lookups through yfinance for mapped Indian equities. "
        "It uses NSE tickers first and retries the equivalent BSE ticker when NSE returns no data. "
        "Available results include latest daily prices and adjusted-close returns for requested periods. "
        "Yahoo Finance data can be delayed or unavailable.",
        "market_capability", "FundLens market-data service", {"provider": "yfinance"},
    )


def _market_evidence(stock_name: str, snapshot: Any) -> EvidenceItem:
    if snapshot.status != "ok":
        message = snapshot.data.get("error", "Market data unavailable")
        return EvidenceItem(
            f"### Market data unavailable for {stock_name}\n\n{message}\n\n"
            f"Attempted ticker: `{snapshot.ticker}`. This is a Yahoo Finance lookup issue, not a portfolio-document result.",
            "market_data", "Yahoo Finance via yfinance", {"ticker": snapshot.ticker, "period": snapshot.period, "status": snapshot.status},
        )
    data = snapshot.data
    if "return_pct" in data:
        content = (
            f"### {stock_name} market return\n\n"
            f"**Ticker:** `{data['symbol']}`  \n"
            f"**Period:** {snapshot.period} ({data['start_date']} to {data['end_date']})  \n"
            f"**Adjusted-close return:** {data['return_pct']:+.2f}%  \n"
            f"**Start / end close:** {data['currency']} {data['start_price']:,.2f} / {data['currency']} {data['end_price']:,.2f}  \n"
            f"**Price change:** {data['currency']} {data.get('price_change', data['end_price'] - data['start_price']):+,.2f}  \n"
            f"**Period high / low:** {data.get('period_high') if data.get('period_high') is not None else 'Unavailable'} / {data.get('period_low') if data.get('period_low') is not None else 'Unavailable'} {data['currency']}  \n"
            f"**Latest close:** {data.get('latest_date', data['end_date'])} — {data.get('latest_price', data['end_price']):,.2f} {data['currency']}\n\n"
            "Source: Yahoo Finance via yfinance. Historical data may be delayed."
        )
    else:
        previous = data.get("previous_close")
        change = data.get("change_pct")
        content = (
            f"### {stock_name} latest available price\n\n"
            f"**Ticker:** `{data['symbol']}`  \n"
            f"**Price:** {data['currency']} {data['price']:,.2f}  \n"
            f"**Previous close:** {data['currency']} {previous:,.2f}" if previous is not None else f"### {stock_name} latest available price\n\n**Ticker:** `{data['symbol']}`  \n**Price:** {data['currency']} {data['price']:,.2f}  \n**Previous close:** Unavailable"
        )
        content += f"  \n**Daily change:** {change:+.2f}%" if change is not None else "  \n**Daily change:** Unavailable"
        content += f"  \n**Data date:** {data['data_date']}\n\nSource: Yahoo Finance via yfinance. {data['delayed_note']}"
    return EvidenceItem(content, "market_data", "Yahoo Finance via yfinance", {"ticker": snapshot.ticker, "period": snapshot.period, "status": snapshot.status, "cache_hit": snapshot.cache_hit})


class ResearchService:
    """Coordinate routing so valid market data is never masked by holdings retrieval."""
    def __init__(self, portfolio: Portfolio, retriever: RetrievalService, market: MarketDataService, generator: ResponseGenerator | None = None) -> None:
        self.portfolio, self.retriever, self.market = portfolio, retriever, market
        self.generator = generator or ResponseGenerator()

    def answer(self, query: str) -> ResearchResult:
        plan = understand(query, self.portfolio)
        intent = str(plan["intent"])
        api_calls: list[dict[str, Any]] = []
        evidence: list[EvidenceItem] = []
        if intent == "market_data_capability":
            evidence.append(_capability_evidence())
        elif intent == "market_ranking":
            period = plan["period"]
            if not period:
                evidence.append(EvidenceItem("A time period is required to rank historical returns. Try ‘which company had the highest return last month?’", "market_data", "FundLens market-data service", {"status": "missing_period"}))
            else:
                evidence.extend(self.retriever.search(query, k=20))
                candidates = self.retriever.company_candidates(query, limit=1000)
                mapped = [item for item in candidates if symbol_for(item["name"]) or item.get("ticker")]
                unsupported = [item for item in candidates if item not in mapped]
                batch = mapped[:20]
                if not batch:
                    active = ", ".join(getattr(self.retriever, "active_documents", [])) or "none"
                    evidence.append(EvidenceItem(f"No supported company tickers were found among active PDFs ({active}) or portfolio holdings.", "market_data", "FundLens market-data service", {"status": "no_candidates", "candidate_count": 0}))
                else:
                    with ThreadPoolExecutor(max_workers=4) as pool:
                        snapshots = list(pool.map(lambda candidate: self.market.lookup(candidate["name"], str(period)), batch))
                    valid: list[tuple[dict[str, Any], Any]] = []
                    failed: list[tuple[dict[str, Any], Any]] = []
                    for candidate, snapshot in zip(batch, snapshots):
                        call = dict(getattr(snapshot, "trace", {}) or {})
                        if not call:
                            call = next((dict(c) for c in reversed(getattr(self.market, "calls", [])) if c.get("ticker") == snapshot.ticker and c.get("period") == period), {"ticker": snapshot.ticker, "period": period, "status": snapshot.status})
                        call.update({"parsed_period": period, "candidate": candidate["name"], "candidate_sources": candidate["sources"]})
                        api_calls.append(call)
                        if snapshot.status == "ok" and "return_pct" in snapshot.data:
                            valid.append((candidate, snapshot))
                        else:
                            failed.append((candidate, snapshot))
                    valid.sort(key=lambda pair: pair[1].data["return_pct"], reverse=True)
                    total_candidates = len(candidates)
                    omitted = max(0, len(mapped) - len(batch))
                    if valid:
                        winner_pct = valid[0][1].data["return_pct"]
                        winners = [(c, s) for c, s in valid if abs(s.data["return_pct"] - winner_pct) < 1e-9]
                        lines = [f"### Highest return over {period}", ""]
                        for candidate, snap in winners:
                            d = snap.data
                            lines.append(f"**Top performer: {candidate['name']} (`{d['symbol']}`), {d['return_pct']:+.2f}%** ({d['start_date']} to {d['end_date']}; {d['currency']}). Sources: {', '.join(candidate['sources'])} + Yahoo Finance via yfinance.")
                        lines.extend(["", f"Compared {len(valid)} of {total_candidates} candidate companies; {len(failed)} had unavailable return data."])
                        lines.extend(["", "| Company | Ticker | Return | Period dates | Local source |", "|---|---|---:|---|---|"])
                        for candidate, snap in valid:
                            d = snap.data
                            lines.append(f"| {candidate['name']} | {d['symbol']} | {d['return_pct']:+.2f}% | {d['start_date']} to {d['end_date']} | {', '.join(candidate['sources'])} |")
                        if failed:
                            lines.extend(["", "Unavailable candidates: " + "; ".join(f"{c['name']}: {s.data.get('error', 'no historical return data')}" for c, s in failed) + "."])
                        if omitted:
                            lines.append(f"\nOnly a bounded subset was evaluated; {omitted} additional candidate(s) were outside this comparison batch. The result may not represent all companies in the source data.")
                        if unsupported:
                            lines.append(f"\nNot evaluated because no supported Yahoo Finance ticker mapping exists: {', '.join(item['name'] for item in unsupported)}.")
                        evidence.insert(0, EvidenceItem("\n".join(lines), "market_ranking", "Yahoo Finance via yfinance and local sources", {"period": period, "candidate_count": total_candidates, "evaluated": len(batch), "valid": len(valid), "failed": len(failed), "omitted": omitted, "unsupported": len(unsupported)}))
                    else:
                        evidence.insert(0, EvidenceItem(f"No companies had usable historical return data for {period}. Evaluated {len(batch)} of {total_candidates} candidates. " + "; ".join(f"{c['name']}: {s.data.get('error', 'no return data')}" for c, s in failed) + (f" No supported ticker mapping for: {', '.join(item['name'] for item in unsupported)}." if unsupported else ""), "market_ranking", "Yahoo Finance via yfinance", {"period": period, "candidate_count": total_candidates, "evaluated": len(batch), "valid": 0, "failed": len(failed), "omitted": omitted, "unsupported": len(unsupported)}))
        elif plan["needs_market_data"]:
            stocks = plan["stock_names"]
            if not stocks:
                evidence.append(EvidenceItem(
                    "### Market data needs a company or ticker\n\nI can use Yahoo Finance via yfinance, but I could not identify a listed company in this request. Try `Infosys last quarter returns` or `INFY.NS price`.",
                    "market_data", "FundLens market-data service", {"status": "unresolved_entity"},
                ))
            else:
                period = plan["period"]
                for stock_name in stocks:
                    snapshot = self.market.lookup(str(stock_name), period)
                    call = dict(getattr(snapshot, "trace", {}) or {})
                    if not call:
                        call = dict(self.market.calls[-1])
                    call.update({"company": str(stock_name), "ticker": snapshot.ticker, "parsed_period": period,
                                 "history_call": snapshot.data.get("history_call") or (
                                     {"period": period, "interval": "1d", "auto_adjust": True} if period else {"period": "5d", "interval": "1d", "auto_adjust": True}
                                 ), "attempts": snapshot.data.get("attempts", [])})
                    api_calls.append(call)
                    evidence.append(_market_evidence(str(stock_name), snapshot))

        # Portfolio facts are relevant for holdings and combined questions only. Market-only queries
        # must not be polluted by holdings chunks that could override a valid API result.
        if intent in ("common_holdings", "fund_holdings", "stock_fund_houses", "combined_research"):
            evidence = self.retriever.search(query) + evidence
        elif intent == "general_question":
            evidence = self.retriever.search(query)
        elif intent != "market_ranking" and any(term in query.lower() for term in ("pdf", "document", "uploaded", "upload")):
            evidence = self.retriever.search(query, k=20) + evidence

        answer = self.generator.generate(query, evidence)
        return ResearchResult(answer, plan, evidence, api_calls, self.generator.mode, self.generator.error, self.generator.token_usage)
