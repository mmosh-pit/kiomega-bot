"""Readiness probe; produces no response body or credentials in logs."""
from pathlib import Path
from .backend import request

key = Path('/run/secrets/bridge_key').read_text().strip()
status, _ = request('POST', 'http://127.0.0.1:8091/snapshot', {}, {'Authorization': 'Bearer ' + key}, timeout=2)
raise SystemExit(0 if status == 200 else 1)
