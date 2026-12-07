"""Yahoo Finance adapter for the Indian equities disclosed by FundLens."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re
import unicodedata
from typing import Any

import yfinance as yf

SYMBOLS = {
    "infosys": "INFY.NS", "hdfc bank": "HDFCBANK.NS", "icici bank": "ICICIBANK.NS", "reliance industries": "RELIANCE.NS", "eternal": "ETERNAL.NS", "tata consultancy services": "TCS.NS", "state bank of india": "SBIN.NS", "bharti airtel": "BHARTIARTL.NS", "larsen and toubro": "LT.NS", "axis bank": "AXISBANK.NS", "one 97 communications paytm": "PAYTM.NS", "multi commodity exchange of india": "MCX.NS", "interglobe aviation indigo": "INDIGO.NS", "avenue supermarts dmart": "DMART.NS", "adani enterprises": "ADANIENT.NS", "adani green energy": "ADANIGREEN.NS", "adani power": "ADANIPOWER.NS", "ntpc": "NTPC.NS", "itc": "ITC.NS", "bajaj finance": "BAJFINANCE.NS", "mahindra and mahindra": "M&M.NS", "sun pharmaceutical industries": "SUNPHARMA.NS", "coal india": "COALINDIA.NS", "hindustan unilever": "HINDUNILVR.NS", "power grid corporation of india": "POWERGRID.NS", "tata steel": "TATASTEEL.NS", "maruti suzuki india": "MARUTI.NS", "asian paints": "ASIANPAINT.NS", "tech mahindra": "TECHM.NS", "titan company": "TITAN.NS", "ultratech cement": "ULTRACEMCO.NS", "dr reddys laboratories": "DRREDDY.NS", "hcl technologies": "HCLTECH.NS", "kotak mahindra bank": "KOTAKBANK.NS", "cipla": "CIPLA.NS", "bse": "BSE.NS", "trent": "TRENT.NS", "indusind bank": "INDUSINDBK.NS", "solar industries india": "SOLARINDS.NS", "shriram finance": "SHRIRAMFIN.NS", "bharat electronics": "BEL.NS", "persistent systems": "PERSISTENT.NS", "coforge": "COFORGE.NS", "dixon technologies": "DIXON.NS", "eicher motors": "EICHERMOT.NS", "bosch": "BOSCHLTD.NS", "hero motocorp": "HEROMOTOCO.NS", "fortis healthcare": "FORTIS.NS",
    "nestle india": "NESTLEIND.NS", "nestle india limited": "NESTLEIND.NS", "nestle india ltd": "NESTLEIND.NS", "canara bank": "CANBK.NS", "canara bank limited": "CANBK.NS", "canara bank ltd": "CANBK.NS",
    "tcs": "TCS.NS", "sbi": "SBIN.NS", "paytm": "PAYTM.NS", "dmart": "DMART.NS", "d mart": "DMART.NS", "indigo": "INDIGO.NS", "zomato": "ETERNAL.NS", "reliance": "RELIANCE.NS", "l and t": "LT.NS",
}

DISPLAY_NAMES = {"NESTLEIND.NS": "Nestle India", "CANBK.NS": "Canara Bank", "INFY.NS": "Infosys", "TRENT.NS": "Trent"}


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", value.lower().replace("&", " and ")).strip()


def resolve_company(query: str) -> tuple[str, str] | None:
    """Resolve an exact known company phrase or ticker in a longer question."""
    raw = query.strip().upper()
    if re.fullmatch(r"[A-Z0-9&.-]+\.(?:NS|BO)", raw):
        return DISPLAY_NAMES.get(raw, raw), raw
    ticker_match = re.search(r"\b([A-Z0-9&.-]+\.(?:NS|BO))\b", query.upper())
    if ticker_match:
        ticker = ticker_match.group(1)
        return DISPLAY_NAMES.get(ticker, ticker), ticker
    normalized = f" {_normalize(query)} "
    for alias, ticker in sorted(SYMBOLS.items(), key=lambda pair: len(pair[0]), reverse=True):
        if f" {alias} " in normalized:
            return DISPLAY_NAMES.get(ticker, alias.title()), ticker
    return None


def symbol_for(stock: str) -> str | None:
    """Return the preferred NSE ticker for a supported stock or ticker input."""
    raw = stock.strip().upper()
    if re.fullmatch(r"[A-Z0-9&.-]+\.(?:NS|BO)", raw):
        return raw
    return SYMBOLS.get(_normalize(stock))


def symbol_candidates_for(stock: str) -> list[str]:
    """Use NSE first, then BSE for the same security if NSE returns no data."""
    preferred = symbol_for(stock)
    if not preferred:
        return []
    if preferred.endswith(".NS"):
        return [preferred, f"{preferred[:-3]}.BO"]
    if preferred.endswith(".BO"):
        return [preferred, f"{preferred[:-3]}.NS"]
    return [preferred]


def _history(stock: str, period: str, interval: str = "1d") -> tuple[str | None, Any, list[str], str | None]:
    candidates = symbol_candidates_for(stock)
    if not candidates:
        return None, None, [], f"No Yahoo Finance symbol mapping for {stock}."
    attempts: list[str] = []
    call: dict[str, Any]
    if ":" in period:
        start_text, end_text = period.split(":", 1)
        start_date, end_date = date.fromisoformat(start_text), date.fromisoformat(end_text)
        # Include a week before the requested date so weekends/holidays can be matched
        # to the prior available close; Yahoo's end bound is exclusive.
        call = {"start": (start_date - timedelta(days=7)).isoformat(), "end": (end_date + timedelta(days=1)).isoformat()}
    else:
        call = {"period": period}
    for ticker in candidates:
        try:
            history = yf.Ticker(ticker).history(**call, interval=interval, auto_adjust=True)
            if not history.empty and "Close" in history:
                return ticker, history, attempts, None
            attempts.append(f"{ticker}: empty response")
        except Exception as exc:
            attempts.append(f"{ticker}: {type(exc).__name__}: {exc}")
    return None, None, attempts, f"Yahoo Finance returned no usable data for {', '.join(candidates)}."


def quote(stock: str) -> dict[str, Any]:
    """Fetch the latest available daily close, trying NSE then BSE."""
    ticker, history, attempts, error = _history(stock, "5d")
    if error:
        return {"error": error, "attempts": attempts}
    close = history["Close"].dropna()
    if close.empty:
        return {"error": f"No closing prices returned for {ticker}.", "attempts": attempts}
    last = float(close.iloc[-1])
    previous = float(close.iloc[-2]) if len(close) > 1 else None
    return {"symbol": ticker, "price": last, "previous_close": previous, "change": last - previous if previous is not None else None, "change_pct": (last / previous - 1) * 100 if previous else None, "currency": "INR", "data_date": str(close.index[-1].date()), "source": "Yahoo Finance via yfinance", "delayed_note": "Latest available daily data; may be delayed."}


def performance(stock: str, period: str = "1y") -> dict[str, Any]:
    """Calculate adjusted-close return over a Yahoo Finance period."""
    ticker, history, attempts, error = _history(stock, period)
    if error:
        return {"error": error, "attempts": attempts}
    close = history["Close"].dropna()
    if len(close) < 2:
        return {"error": f"Insufficient historical data for {ticker} over {period}.", "attempts": attempts}
    start, end = float(close.iloc[0]), float(close.iloc[-1])
    high = float(history["High"].dropna().max()) if "High" in history and not history["High"].dropna().empty else None
    low = float(history["Low"].dropna().min()) if "Low" in history and not history["Low"].dropna().empty else None
    delta = end - start
    return {"symbol": ticker, "period": period, "history_call": ({"start": (date.fromisoformat(period.split(":")[0]) - timedelta(days=7)).isoformat(), "end": (date.fromisoformat(period.split(":")[1]) + timedelta(days=1)).isoformat()} if ":" in period else {"period": period, "interval": "1d", "auto_adjust": True}), "start_date": str(close.index[0].date()), "end_date": str(close.index[-1].date()), "start_price": start, "end_price": end, "latest_date": str(close.index[-1].date()), "latest_price": end, "price_change": delta, "return_pct": (end / start - 1) * 100, "period_high": high, "period_low": low, "currency": "INR", "source": "Yahoo Finance via yfinance", "retrieved_at": datetime.now(timezone.utc).isoformat()}
