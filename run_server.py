"""Launch the Manager's Terminal (FastAPI + live feed).

  python run_server.py
then open http://127.0.0.1:8000

Mock LLM by default. For real Claude reviews:
  PowerShell:  $env:USE_REAL_LLM = "1"; python run_server.py
"""
from __future__ import annotations

import uvicorn

if __name__ == "__main__":
    uvicorn.run("api.server:app", host="127.0.0.1", port=8000, reload=False)
