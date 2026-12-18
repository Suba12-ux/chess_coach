"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import FRONTEND_DIST
from app.db import init_db
from app.errors import ServiceError
from app.routers import analysis, coach, games, learning, rooms, system, tts
from app.services.engine import shutdown_engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield
    shutdown_engine()


app = FastAPI(title="Chess Trainer", version="1.0.0", lifespan=lifespan)


@app.exception_handler(ServiceError)
async def service_error_handler(_: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, "code": exc.code})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [
        {"loc": list(err.get("loc", [])), "msg": str(err.get("msg", ""))}
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={"detail": "Некорректные данные запроса", "code": "validation_error", "errors": errors},
    )


app.include_router(system.router)
app.include_router(games.router)
app.include_router(learning.router)
app.include_router(analysis.router)
app.include_router(rooms.router)
app.include_router(coach.router)
app.include_router(tts.router)

if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa(full_path: str) -> object:
    if full_path.startswith(("api/", "ws/")):
        return JSONResponse(status_code=404, content={"detail": "Not found", "code": "not_found"})
    if FRONTEND_DIST.exists():
        dist_root = FRONTEND_DIST.resolve()
        candidate = (dist_root / full_path).resolve()
        if candidate.is_file() and dist_root in candidate.parents:
            return FileResponse(str(candidate))
        index = dist_root / "index.html"
        if index.exists():
            return FileResponse(str(index))
    return JSONResponse(
        {
            "service": "chess-trainer",
            "message": "Backend is running. Build the frontend with 'npm run build' in frontend/ or run Vite dev server.",
            "docs": "/docs",
        }
    )
