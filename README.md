# 🏔️ Serra Nevada Tycoon

**A data-driven management simulation where real historical weather and LLM-narrated
agents drive an autonomous resort economy — built as a study in data engineering and
real-time systems architecture.**

You manage a Spanish ski resort: set prices, run marketing, fire up snow cannons,
and build new lifts. Hundreds of simulated guests — each a persona with their own
price sensitivity, skill, and tolerance — arrive, ski, spend, and leave, then post
LLM-generated reviews to a live social feed. The weather is **real** (fetched from
the Open-Meteo archive for Serra Nevada), and it is merciless.

> The interesting part isn't the game — it's the engineering required to run a
> deterministic, testable, 60 fps-class simulation *alongside* high-latency LLM
> calls and a real-world data pipeline, without any of them blocking the others.

---

## The architectural challenge

A management sim needs a **responsive, deterministic** core loop. LLMs are
**slow and non-deterministic**. Real weather APIs are **flaky and rate-limited**.
Naively combining them produces a game that freezes on every API call, can't be
balanced or tested, and falls over when the network hiccups.

The whole system is designed around one principle: **isolate the deterministic
core from everything slow or non-deterministic, and let them communicate through
queues and pre-computed tables.** The simulation never awaits the network or the
LLM — not once.

```mermaid
flowchart LR
    subgraph PIPE["Weather Pipeline (out-of-band)"]
        OM[Open-Meteo API] --> BR[Bronze: raw JSON]
        BR --> SV[Silver: clean + normalize]
        SV --> GD[(Gold: daily, game-ready)]
    end

    subgraph CORE["Deterministic Sim Core — single writer, ~20ms tick"]
        GD --> PV[WeatherProvider]
        PV --> TICK[Vectorized NumPy ECS<br/>500 agents · 2 zones · economy]
    end

    TICK -- salient events --> RQ[[request queue<br/>bounded, drops]]
    RQ -. async .-> WK[LLM Workers<br/>Claude · cache · semaphore]
    WK -. async .-> RS[[results queue]]
    RS -- applied on tick boundary --> TICK

    TICK --> API[FastAPI<br/>/state · /control]
    WK --> WS[(WebSocket /events)]
    API --> UI[React + Vite Dashboard]
    WS --> UI

    SAVE[(SQLite save/load<br/>full ECS + RNG state)] <--> TICK
```

---

## Engineering highlights

### 1 · Medallion data pipeline (Bronze → Silver → Gold, SQLite)

Real historical weather for Serra Nevada is ingested through a classic **Medallion
architecture**, fully decoupled from the game loop:

| Layer | Table | Responsibility |
|-------|-------|----------------|
| **Bronze** | `weather_bronze` | Raw Open-Meteo JSON stored *verbatim* with provenance (URL, fetch time, coordinates) |
| **Silver** | `weather_silver_hourly` | Cleaned hourly rows: unit normalization (snow depth m→cm), linear interpolation of gaps, imputation flags |
| **Gold** | `weather_gold_daily` | Daily aggregates shaped for the game: max/min/mean temp, snow accumulation, base depth, storm probability, and pre-derived `snow_quality` / `lifts_open` |

The game **never calls the weather API** — it reads the frozen Gold table through a
`WeatherProvider` interface. This makes the simulation deterministic and reproducible,
isolates it from network failures, and means a 91-day season loads in milliseconds.
The fetch handles real-world friction too: a **certifi**-backed TLS context (fixing
stale system trust stores), an offline API-shaped fixture for tests, and graceful
fallback so the system always lands a populated DB.

> **Data-driven game design:** a `find_grace_start()` utility scans the Gold table
> for the coldest, snowiest two-week window and starts the player there — turning a
> raw analytical query into a gameplay feature.

### 2 · Deterministic vectorized ECS engine (NumPy)

The simulation is an **Entity-Component-System built on NumPy structure-of-arrays** —
agents are columns, systems are vectorized passes. No per-object Python loops in the
hot path.

- **500 agents simulated in ~15–30 ms per tick** — comfortably inside a 100 ms budget,
  with headroom to spare.
- **Fully deterministic**: a fixed seed (including the persisted RNG bit-generator
  state) reproduces an identical trajectory, tick for tick. This is what makes the
  economy balanceable, the bugs reproducible, and the test suite meaningful.
- Models a real economy across **two weather zones** (sheltered *Lower Slopes* vs.
  cold, exposed, wind-prone *High Peak*), persona-driven arrivals and purchases,
  ancillary spend, daily P&L, snow cannons, and buildable infrastructure.

### 3 · Async LLMOps architecture (non-blocking, back-pressured)

LLM calls run on a **separate async worker pool** and communicate with the core
through two `asyncio.Queue`s. The core emits "salient events" (a guest had a
remarkable day) and drains finished reviews on a tick boundary — it **never awaits
the model**.

- **Back-pressure, not blocking:** under a 500-agent review flood the bounded queue
  *drops* low-priority requests rather than stalling the loop (verified: ~1,000
  drops, zero stalls, cadence held).
- **Cost discipline:** the LLM is a **narrator, not the simulation** — 99% of agent
  behavior is free vectorized math; the model is only invoked for the handful of
  reviews a human will actually read. Plus an exact-match cache, a hard daily review
  budget, and structured JSON output.
- **Provider-agnostic & offline-first:** a mock client (with injectable latency)
  drives the whole system with zero API cost; the real Claude client is a drop-in.

### 4 · Full-stack real-time dashboard (React + Vite + FastAPI + WebSocket)

A minimalist dark-mode **"Manager's Terminal"**:

- **FastAPI** serves a `/state` snapshot and live **control endpoints** (adjust
  levers, build infrastructure, save/load) over a thin layer above the engine.
- A **WebSocket** streams LLM reviews to a terminal-style feed, sentiment color-coded.
- **React + Vite + Tailwind + Recharts** render KPI cards, an independent per-zone
  topology panel, a live Cash-vs-Profit chart, and a command panel. Vite proxies API
  + WebSocket traffic to FastAPI, so there's no CORS friction.

---

## Key design decisions

- **The LLM is a narrator, not the brain.** Driving 500 agents' moment-to-moment
  decisions with an LLM would cost ~$30+/hour and be imperceptible to the player.
  Reserving it for player-facing text made the concept economically viable.
- **Determinism is a feature.** Keeping the LLM and the weather network strictly
  *outside* the deterministic core is what makes the game testable and balanceable.
- **The data is honest.** Real Serra Nevada weather for early 2024 was a warm,
  snowless anomaly — and the simulation faithfully reproduces a resort that *cannot
  turn a profit* in that window. Not a bug; a testament to the pipeline's fidelity
  (and the reason the grace-period start finder exists).

---

## Tech stack

| Area | Tools |
|------|-------|
| Core sim | Python 3.11, NumPy (vectorized ECS) |
| Data pipeline | SQLite (Medallion), Open-Meteo archive, `certifi`, APScheduler-ready |
| LLM | Anthropic Claude (`claude-haiku-4-5`), `asyncio`, structured outputs, prompt caching |
| Backend | FastAPI, Uvicorn, WebSockets |
| Frontend | React 18, Vite 5, Tailwind CSS 3, Recharts 2 |
| Testing | Pytest (39 tests: determinism, back-pressure, pipeline, economy, zones, save/load) |

---

## Quickstart

> Requires Python 3.11+ and Node 18+. Runs fully offline by default (mock LLM +
> synthetic-weather fallback) — no API key needed to try it.

**1 · Backend** (from the project root):

```bash
python -m venv .venv
# Windows:  .\.venv\Scripts\Activate.ps1
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements-dev.txt
python run_server.py            # FastAPI on http://127.0.0.1:8000
```

**2 · Frontend** (from `frontend/`, in a second terminal):

```bash
npm install
npm run dev                     # Vite on http://localhost:5173
```

Open **http://localhost:5173**.

**3 · (Optional) Real weather** — populate the Gold table from Open-Meteo:

```bash
python -m pipeline.ingest --reset --start 2024-01-01 --end 2024-03-31
# add --insecure if a stale corporate CA still blocks TLS after `pip install -U certifi`
```

**Real Claude reviews** instead of the mock: set `ANTHROPIC_API_KEY` and
`USE_REAL_LLM=1` before launching the server.

## Headless engine (no UI)

The simulation runs standalone with a diagnostic report — useful for balancing and
for seeing the architecture's guarantees directly:

```bash
python run_headless.py --weather gold --agents 500 --cannons --price 40
# levers: --price, --marketing, --cannons, --peak, --start-day N (-1 = auto grace)
```

The report proves the core invariants: stable tick cadence under injected LLM
latency, bounded cost per game-day, and back-pressure drops without stalls.

## Tests

```bash
pytest -q          # 39 tests, ~7s, no network required
```

Coverage includes **determinism** (same seed → identical trajectory), **back-pressure**
(latency absorbed, drops not stalls), the **medallion pipeline** (offline fixture),
**economy** balance invariants, **two-zone topology** + persona coupling, and
**save/load** byte-identical round-trips.

## Project structure

```
config.py            constants + EngineConfig
sim/
  state.py           GameState + deterministic step()  ← the single writer
  zones.py           two-zone topology from one weather reading
  weather.py         DayWeather + WeatherProvider interface + synthetic model
  personas.py        persona = parameter vector (Tier-0 agent model)
  engine.py          fixed-tick loop, queues, worker pool, save/load, snapshot
  events.py          queue payloads
llm/
  client.py          Mock + Claude clients (structured output, prompt caching)
  worker.py · cache.py · cost.py
pipeline/            Medallion weather pipeline
  bronze.py · silver.py · gold.py · provider.py · sample.py · ingest.py · saves.py
api/server.py        FastAPI: /state · WS /events · /control/*
frontend/            React + Vite + Tailwind + Recharts dashboard
run_server.py · run_headless.py · tests/
```

## Status & roadmap

**v1.0** — feature-complete: real-weather pipeline, deterministic 500-agent economy,
marketing & snow cannons, two-zone topology, buildable infrastructure, save/load,
and a live full-stack dashboard.

Possible future work: more buildable/upgradeable infrastructure, the Anthropic Batch
API to halve review cost at scale, and server-hosted multiplayer.

## License

MIT — see `LICENSE`. Weather data © Open-Meteo (CC BY 4.0).
