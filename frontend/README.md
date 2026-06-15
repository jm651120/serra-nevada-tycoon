# Manager's Terminal — React frontend

A minimalist dark-mode analytics dashboard for Serra Nevada Tycoon.
React + Vite + Tailwind CSS + Recharts, wired to the FastAPI backend.

## Layout

- **Top bar (KPIs)** — Current Day, Cash, Last-Day Profit, Visitors, Runs status,
  Current Weather (temp / snow). Color-coded (cash red when negative, etc.).
- **Analytics chart** — Cash (line) vs. Daily Profit (bars, green = profit / red =
  loss) per game-day, from the backend's `/state` history.
- **Live review feed** — terminal-style sidebar over the `/events` WebSocket;
  green for 5★ praise, red for 1★ false-advertising complaints, amber for mixed.
- **Command panel** — Price slider, Marketing slider, Cannons toggle, with
  **Apply Levers** (live) and **Restart** (reset to day 0).

## Run it (two terminals)

**1 — backend** (FastAPI on :8000), from the project root `serra_nevada_tycoon/`:

```powershell
.\.venv\Scripts\Activate.ps1
python run_server.py
```

**2 — frontend** (Vite dev server on :5173), from `serra_nevada_tycoon/frontend/`:

```powershell
npm install      # first time only
npm run dev
```

Then open **http://localhost:5173**. Vite proxies `/state`, `/events`, and
`/control/*` to the backend on :8000, so there's no CORS setup.

Real Claude reviews instead of the mock: set `USE_REAL_LLM=1` (and
`ANTHROPIC_API_KEY`) before `python run_server.py`. Weather source is controlled
by `WEATHER_MODE` (`auto` / `gold` / `synthetic`).

## Build for production

```powershell
npm run build      # outputs dist/
npm run preview    # serve the built app
```
