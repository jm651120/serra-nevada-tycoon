"""FastAPI transport + control layer (Phase 5).

Thin layer over the sim:
  GET  /state            -> snapshot (KPIs, economy, per-day history, recent feed)
  WS   /events           -> live LLM review stream
  POST /control/levers   -> live-adjust price / marketing / cannons on the running sim
  POST /control/restart  -> reset the resort to day 0 with the given levers
  GET  /                 -> the no-build vanilla dashboard (the React app runs on :5173)

The engine runs as a background task started in the lifespan. Mutations from the
control endpoints are safe: everything is single-threaded asyncio, so a handler
only runs between ticks, never mid-tick.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from config import EngineConfig
from llm.client import make_client
from pipeline.config import DEFAULT_DB
from pipeline.provider import make_weather_provider
from pipeline.saves import list_saves, load_game, save_game
from sim.engine import GameEngine

_STATIC = Path(__file__).resolve().parent.parent / "static"

engine: GameEngine | None = None
_weather = None   # reusable, read-only weather provider
_client = None    # reusable, stateless LLM client
_weather_mode = "auto"
_weather_db = str(DEFAULT_DB)


def _make_cfg(lift_price=None, marketing_per_day=None, cannons=None) -> EngineConfig:
    cfg = EngineConfig(tick_interval=0.25)
    if lift_price is not None:
        cfg.lift_price = float(lift_price)
    if marketing_per_day is not None:
        cfg.marketing_per_day = max(0.0, float(marketing_per_day))
    if cannons is not None:
        cfg.cannons_owned = bool(cannons)
    return cfg


@asynccontextmanager
async def lifespan(app: FastAPI):
    global engine, _weather, _client, _weather_mode, _weather_db
    use_real = os.getenv("USE_REAL_LLM", "0") == "1"
    latency = float(os.getenv("MOCK_LATENCY", "5"))
    _weather_mode = os.getenv("WEATHER_MODE", "auto")
    _weather_db = os.getenv("WEATHER_DB", str(DEFAULT_DB))
    sd = os.getenv("WEATHER_START_DAY", "auto")  # "auto" -> grace-period start
    start_day = None if sd == "auto" else int(sd)

    _client = make_client(use_real, latency, EngineConfig().seed)
    _weather = make_weather_provider(_weather_mode, _weather_db, EngineConfig().seed, start_day)
    engine = GameEngine(_make_cfg(), _client, weather=_weather)
    await engine.start()
    try:
        yield
    finally:
        await engine.stop()


app = FastAPI(title="Serra Nevada Tycoon — Manager's Terminal", lifespan=lifespan)
app.add_middleware(  # dev convenience: allow the Vite dev server to call directly
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class Levers(BaseModel):
    lift_price: float | None = None
    marketing_per_day: float | None = None
    cannons: bool | None = None


@app.get("/state")
async def state() -> JSONResponse:
    assert engine is not None
    return JSONResponse(engine.snapshot())


@app.post("/control/levers")
async def set_levers(levers: Levers) -> JSONResponse:
    """Adjust the running simulation live (no reset)."""
    assert engine is not None
    s, cfg = engine.state, engine.cfg
    if levers.lift_price is not None:
        cfg.lift_price = float(levers.lift_price)
        s.lift_price = float(levers.lift_price)
    if levers.marketing_per_day is not None:
        cfg.marketing_per_day = max(0.0, float(levers.marketing_per_day))
    if levers.cannons is not None:
        if levers.cannons and not cfg.cannons_owned:
            s.cash = round(s.cash - cfg.cannon_capex, 2)  # buying now -> pay the capex
        cfg.cannons_owned = bool(levers.cannons)
    return JSONResponse({"ok": True, "economy": engine.snapshot()["economy"]})


@app.post("/control/restart")
async def restart(levers: Levers) -> JSONResponse:
    """Reset the resort to day 0 with the given levers (keeps the live socket)."""
    assert engine is not None
    engine.reset(_make_cfg(levers.lift_price, levers.marketing_per_day, levers.cannons))
    return JSONResponse({"ok": True})


@app.post("/control/build_peak")
async def build_peak() -> JSONResponse:
    """Spend capital to build the High Peak lift (unlock the zone)."""
    assert engine is not None
    built = engine.state.build_peak()
    return JSONResponse({"ok": True, "built": built, "economy": engine.snapshot()["economy"]})


class SaveName(BaseModel):
    name: str = "autosave"


@app.post("/control/save")
async def save(body: SaveName) -> JSONResponse:
    assert engine is not None
    saved_at = save_game(body.name, engine.to_save_dict(), _weather_db)
    return JSONResponse({"ok": True, "name": body.name, "saved_at": saved_at})


@app.post("/control/load")
async def load(body: SaveName) -> JSONResponse:
    assert engine is not None
    payload = load_game(body.name, _weather_db)
    if payload is None:
        return JSONResponse({"ok": False, "error": "save not found"}, status_code=404)
    start_day = payload.get("weather_start_day", 0)
    weather = make_weather_provider(_weather_mode, _weather_db, EngineConfig().seed, start_day)
    engine.load_save_dict(payload, weather)
    return JSONResponse({"ok": True, "loaded": body.name})


@app.get("/control/saves")
async def saves() -> JSONResponse:
    return JSONResponse({"saves": list_saves(_weather_db)})


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(_STATIC / "index.html")


@app.websocket("/events")
async def events(ws: WebSocket) -> None:
    assert engine is not None
    await ws.accept()
    q = engine.broadcaster.subscribe()
    try:
        for rr in list(engine.feed)[-10:]:  # backfill recent feed on connect
            await ws.send_json({**rr.review, "game_day": rr.game_day, "cached": rr.cached})
        while True:
            rr = await q.get()
            await ws.send_json({**rr.review, "game_day": rr.game_day, "cached": rr.cached})
    except WebSocketDisconnect:
        pass
    finally:
        engine.broadcaster.unsubscribe(q)
