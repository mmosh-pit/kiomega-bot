#!/usr/bin/env python3
"""Use the built image with tmpfs and no external network, secrets or volumes."""
from pathlib import Path
import secrets
import subprocess

root = Path(__file__).resolve().parents[1]
name = 'kiduna-omega-native-smoke-' + secrets.token_hex(4)
try:
    subprocess.run(['docker', 'run', '--rm', '--name', name, '--init', '--tty', '--network', 'none',
                    '--add-host', 'bridge:127.0.0.1', '--security-opt', 'no-new-privileges:true',
                    '--tmpfs', '/PeTTa/repos/Omega/memory:size=128m,mode=1777',
                    '--tmpfs', '/tmp:size=128m,mode=1777',
                    '-v', str(root / 'scripts') + ':/smoke:ro', '--entrypoint', 'python3',
                    'kiduna/omega-telegram-poc:v0.1.23', '/smoke/native_inside.py'], check=True, timeout=150)
finally:
    subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
