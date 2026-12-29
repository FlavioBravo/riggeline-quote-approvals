from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.approvals.rules import load_rules
from src.config import settings
from src.database import get_db
from src.quotes.service import StockFetcher
from src.reporting.models import Approver
from src.stock.client import fetch_stock

SessionDep = Annotated[AsyncSession, Depends(get_db)]


async def require_user(
    session: SessionDep,
    x_user_id: Annotated[str, Header()],
) -> Approver:
    user = await session.get(Approver, x_user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown user")
    return user


UserDep = Annotated[Approver, Depends(require_user)]


async def build_stock_fetcher() -> StockFetcher:
    rules = load_rules()

    async def fetch(part_numbers: list[str]):
        return await fetch_stock(part_numbers, base_url=settings.STOCK_API_URL, rules=rules)

    return fetch


StockDep = Annotated[StockFetcher, Depends(build_stock_fetcher)]
