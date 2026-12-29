import httpx

from src.approvals.rules import load_rules
from src.stock.client import fetch_stock

RULES = load_rules()


async def _no_sleep(_seconds: float) -> None:
    return None


async def test_stock_retries_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(
                503, json={"error": "service_unavailable", "retry_after_seconds": 2}
            )
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "part_number": "RL1",
                        "warehouses": {"DAL": 3, "PHX": 0, "ATL": 1},
                        "as_of": "2026-10-12T08:00:00-05:00",
                    }
                ],
                "not_found": [],
            },
        )

    snapshot = await fetch_stock(
        ["RL1"],
        base_url="http://stock.test",
        rules=RULES,
        transport=httpx.MockTransport(handler),
        sleeper=_no_sleep,
    )
    assert calls["n"] == 2
    assert snapshot.unavailable is False
    assert snapshot.items["RL1"].warehouses["DAL"] == 3


async def test_stock_unavailable_after_retries_are_exhausted() -> None:
    calls = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503, json={"error": "service_unavailable", "retry_after_seconds": 2})

    snapshot = await fetch_stock(
        ["RL1"],
        base_url="http://stock.test",
        rules=RULES,
        transport=httpx.MockTransport(handler),
        sleeper=_no_sleep,
    )
    assert calls["n"] == RULES.stock_retry.attempts
    assert snapshot.unavailable is True
    assert snapshot.items == {}
