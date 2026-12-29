from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from sqlalchemy import inspect

import src.models  # noqa: F401
from src.config import settings
from src.database import SessionFactory, engine
from src.quotes.router import router
from src.sap.client import load_snapshot


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with engine.connect() as connection:
        ready = await connection.run_sync(lambda sync: inspect(sync).has_table("approver"))
    if ready:
        async with SessionFactory() as session:
            await load_snapshot(session, Path(settings.REPORTING_DB_DIR))
            await session.commit()
    yield


app = FastAPI(title="Ridgeline Quote Approvals", lifespan=lifespan)
app.include_router(router)
