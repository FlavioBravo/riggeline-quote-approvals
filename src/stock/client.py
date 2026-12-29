import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

import httpx

from src.approvals.rules import ApprovalRules

logger = logging.getLogger(__name__)

Sleeper = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class StockItem:
    part_number: str
    warehouses: dict[str, int]
    as_of: datetime


@dataclass(frozen=True)
class StockSnapshot:
    unavailable: bool
    items: dict[str, StockItem]
    not_found: list[str]


def _parse_snapshot(payload: dict) -> StockSnapshot:
    items: dict[str, StockItem] = {}
    for raw in payload.get("items", []):
        item = StockItem(
            part_number=raw["part_number"],
            warehouses={name: int(qty) for name, qty in raw.get("warehouses", {}).items()},
            as_of=datetime.fromisoformat(raw["as_of"]),
        )
        items[item.part_number] = item
    return StockSnapshot(
        unavailable=False,
        items=items,
        not_found=list(payload.get("not_found", [])),
    )


async def _fetch_chunk(
    part_numbers: list[str],
    *,
    base_url: str,
    rules: ApprovalRules,
    transport: httpx.BaseTransport | None,
    sleeper: Sleeper,
) -> StockSnapshot:
    retry = rules.stock_retry
    url = f"{base_url.rstrip('/')}/v1/stock"
    params = {"part_numbers": ",".join(part_numbers)}
    timeout = httpx.Timeout(retry.timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
        for attempt in range(1, retry.attempts + 1):
            try:
                response = await client.get(url, params=params)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                logger.warning("stock API attempt %s failed: %s", attempt, exc)
                if attempt == retry.attempts:
                    break
                await sleeper(retry.backoff_seconds * (2 ** (attempt - 1)))
                continue
            if response.status_code == 503 or response.status_code >= 500:
                logger.warning("stock API attempt %s returned %s", attempt, response.status_code)
                if attempt == retry.attempts:
                    break
                await sleeper(retry.backoff_seconds * (2 ** (attempt - 1)))
                continue
            if response.status_code >= 400:
                logger.warning("stock API attempt %s returned %s", attempt, response.status_code)
                if attempt == retry.attempts:
                    break
                await sleeper(retry.backoff_seconds * (2 ** (attempt - 1)))
                continue
            return _parse_snapshot(response.json())
    return StockSnapshot(unavailable=True, items={}, not_found=[])


async def fetch_stock(
    part_numbers: list[str],
    *,
    base_url: str,
    rules: ApprovalRules,
    transport: httpx.BaseTransport | None = None,
    sleeper: Sleeper = asyncio.sleep,
) -> StockSnapshot:
    """Call the stock API in batches of 50. Retry timeouts and 503s, then mark stock unavailable."""
    if not part_numbers:
        return StockSnapshot(unavailable=False, items={}, not_found=[])

    unique = list(dict.fromkeys(part_numbers))
    merged: dict[str, StockItem] = {}
    missing: list[str] = []
    for start in range(0, len(unique), 50):
        chunk = unique[start : start + 50]
        snapshot = await _fetch_chunk(
            chunk, base_url=base_url, rules=rules, transport=transport, sleeper=sleeper
        )
        if snapshot.unavailable:
            return snapshot
        merged.update(snapshot.items)
        missing.extend(snapshot.not_found)
    return StockSnapshot(unavailable=False, items=merged, not_found=missing)
