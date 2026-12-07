"""Typed records shared by the query, retrieval, market, and response layers."""
from dataclasses import asdict, dataclass, field
from typing import Any
import uuid


@dataclass
class QueryPlan:
    """Normalized query intent and entities used to decide which tools to call."""
    raw_query: str
    intent: str = "general_question"
    fund_houses: list[str] = field(default_factory=list)
    stock_names: list[str] = field(default_factory=list)
    period: str | None = None
    needs_market_data: bool = False


@dataclass
class EvidenceItem:
    """A source-attributed fact eligible for context assembly."""
    content: str
    source_type: str
    source_name: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class MarketSnapshot:
    """Normalized market lookup result, including errors and cache status."""
    ticker: str
    period: str
    data: dict[str, Any]
    status: str
    cache_hit: bool = False
    latency_ms: float = 0.0
    trace: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExecutionTrace:
    """Persistable record of one end-to-end user query."""
    query: str
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str = ""
    timestamp: str = ""
    intent: dict[str, Any] = field(default_factory=dict)
    active_sources: list[str] = field(default_factory=list)
    retrieval: list[dict[str, Any]] = field(default_factory=list)
    api_calls: list[dict[str, Any]] = field(default_factory=list)
    context_metadata: dict[str, Any] = field(default_factory=dict)
    response: str = ""
    generation_mode: str = "fallback"
    token_usage: int | None = None
    latency_ms: float = 0.0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable representation."""
        payload = asdict(self)
        # Keep historical field names while exposing trace terminology used by the UI/API.
        payload["external_calls"] = payload["api_calls"]
        plan = payload.get("intent", {})
        payload["entities"] = {key: plan.get(key) for key in ("stock_name", "stock_names", "fund_houses", "period") if key in plan}
        errors = list(payload.get("errors", []))
        errors.extend(call["error"] for call in payload["api_calls"] if call.get("error") and call["error"] not in errors)
        if errors or any(call.get("status") == "error" for call in payload["api_calls"]):
            payload["status"] = "error"
        elif plan.get("intent") == "market_data_unresolved":
            payload["status"] = "unresolved"
        else:
            payload["status"] = "ok"
        payload["error"] = "; ".join(errors) if errors else None
        return payload
