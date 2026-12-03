"""VendorGate FastAPI application entrypoint."""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager

from app.core.settings import PROJECT_ROOT

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.cases import router as cases_router
from app.api.clock import router as clock_router
from app.api.health import router as health_router
from app.api.lab import router as lab_router
from app.api.ledger import router as ledger_router
from app.api.rulebook import router as rulebook_router
from app.api.runs import router as runs_router
from app.api.scenarios import router as scenarios_router
from app.api.vendor import router as vendor_router
from app.core.db import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="VendorGate",
    version="0.1.0",
    description="Deterministic-first, audit-by-construction vendor onboarding pipeline.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(ledger_router)
app.include_router(runs_router)
app.include_router(cases_router)
app.include_router(vendor_router)
app.include_router(clock_router)
app.include_router(rulebook_router)
app.include_router(scenarios_router)
app.include_router(lab_router)

frontend_dist = PROJECT_ROOT / "frontend" / "dist"
if frontend_dist.exists():
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="API endpoint not found")
        candidate = (frontend_dist / full_path).resolve()
        if full_path and candidate.is_file() and frontend_dist.resolve() in candidate.parents:
            return FileResponse(str(candidate))
        return FileResponse(str(frontend_dist / "index.html"))
