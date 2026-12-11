"""Start the dashboard from any folder: `python scripts/run_dashboard.py`.

Streamlit reads .streamlit/config.toml from the folder it is started in, so this
script switches to the project root first. Extra arguments go to Streamlit,
e.g. `python scripts/run_dashboard.py --server.port 8502`.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    os.chdir(ROOT)
    command = [sys.executable, "-m", "streamlit", "run", "app/streamlit_app.py", *sys.argv[1:]]
    raise SystemExit(subprocess.call(command))
