"""Market lookups with TTL caching and normalized call metadata."""
import time
from typing import Any
from src.stock_data import quote, performance, symbol_for
from src.models.schemas import MarketSnapshot


class MarketDataService:
    """Cache repeated ticker/period calls and report their status and latency."""
    def __init__(self, ttl_seconds: int = 300) -> None:
        self.ttl_seconds = ttl_seconds
        self.cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
        self.calls: list[dict[str, Any]] = []

    def lookup(self, stock: str, period: str | None = None) -> MarketSnapshot:
        """Fetch a quote or historical period and record cache/error details."""
        ticker = symbol_for(stock) or stock
        period = period or "quote"
        key = (ticker, period)
        started = time.perf_counter()
        now = time.time()
        if key in self.cache and now - self.cache[key][0] < self.ttl_seconds:
            data = self.cache[key][1]
            hit = True
        else:
            data = performance(stock, period) if period != "quote" else quote(stock)
            hit = False
            self.cache[key] = (now, data)
        latency = (time.perf_counter() - started) * 1000
        status = "error" if "error" in data else "ok"
        # A successful BSE fallback reports its actual ticker, not the initial NSE candidate.
        resolved_ticker = data.get("symbol", ticker)
        call = {"company": stock, "ticker": resolved_ticker, "period": period, "cache_hit": hit, "status": status, "error": data.get("error"), "latency_ms": latency, "source": "Yahoo Finance via yfinance",
                "history_call": data.get("history_call") or ({"period": period, "interval": "1d", "auto_adjust": True} if period != "quote" else {"period": "5d", "interval": "1d", "auto_adjust": True}),
                "attempts": data.get("attempts", [])}
        self.calls.append(call)
        return MarketSnapshot(resolved_ticker, period, data, status, hit, latency, dict(call))
