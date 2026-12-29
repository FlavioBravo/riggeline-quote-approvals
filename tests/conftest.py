from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.config import settings
from src.database import Base, make_engine
from src.main import app
from src.quotes.dependencies import build_stock_fetcher, get_db
from src.quotes.service import StockFetcher
from src.sap.client import load_snapshot
from src.stock.client import StockItem, StockSnapshot

REPORTING_DIR = Path("data-pack_platform/reporting_db")
FRESH_STOCK = datetime.fromisoformat("2026-10-12T08:00:00-05:00")


async def fresh_stock(part_numbers: list[str]) -> StockSnapshot:
    return StockSnapshot(
        unavailable=False,
        items={
            part: StockItem(
                part_number=part,
                warehouses={"DAL": 4, "PHX": 2, "ATL": 1},
                as_of=FRESH_STOCK,
            )
            for part in part_numbers
        },
        not_found=[],
    )


@pytest.fixture
async def session_factory(tmp_path: Path):
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with factory() as session:
        await load_snapshot(session, REPORTING_DIR)
        await session.commit()
    yield factory
    await engine.dispose()


@pytest.fixture
async def session(session_factory):
    async with session_factory() as db_session:
        yield db_session


@pytest.fixture
async def client(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setattr(settings, "OUTPUT_PATH", str(tmp_path / "routing_results.json"))

    async def override_db():
        async with session_factory() as db_session:
            yield db_session

    async def override_stock() -> StockFetcher:
        return fresh_stock

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[build_stock_fetcher] = override_stock
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as api:
        yield api
    app.dependency_overrides.clear()
