from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.db.session import dispose_engine, platform_session
from app.ingest.models import warm_up
from app.routes import admin, schema, session, workspace


@asynccontextmanager
async def lifespan(_: FastAPI):
    import asyncio

    await asyncio.to_thread(warm_up)  # load the local search models once at start-up
    yield
    await dispose_engine()


app = FastAPI(title="AI DocSense API", version="0.1.0", lifespan=lifespan)

API = "/api/v1"
app.include_router(session.router, prefix=API)
app.include_router(workspace.router, prefix=API)
app.include_router(schema.router, prefix=API)
app.include_router(admin.router, prefix=API)


@app.get(f"{API}/live")
async def live():
    """For the hosting probe: the API is up. Doesn't touch the database, so Neon can sleep."""
    return {"ok": True}


@app.get(f"{API}/health")
async def health(response: Response):
    # The landing page on pallavijain.com calls this to wake the demo and see when it's ready. No data, no cookies.
    response.headers["Access-Control-Allow-Origin"] = "*"
    try:
        async with platform_session() as s:
            await s.execute(text("SELECT 1"))
        return {"ok": True}
    except Exception:
        return JSONResponse({"ok": False}, status_code=503)
