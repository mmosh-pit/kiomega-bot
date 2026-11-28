"""Run the public-session native smoke using tmpfs and no network or volumes."""
from pathlib import Path
import secrets
import subprocess

root = Path(__file__).resolve().parents[1]
name = 'kiduna-omega-public-smoke-' + secrets.token_hex(4)
try:
    subprocess.run(['docker', 'run', '--rm', '--name', name, '--init', '--tty', '--network', 'none',
                    '--add-host', 'bridge:127.0.0.1', '--security-opt', 'no-new-privileges:true',
                    '--tmpfs', '/PeTTa/repos/Omega/memory:size=256m,mode=1777',
                    '--tmpfs', '/tmp:size=128m,mode=1777',
                    '-v', str(root/'scripts') + ':/smoke:ro', '--entrypoint', 'python3',
                    'kiduna/omega-public-test:v0.1.23', '/smoke/public_inside.py'], check=True, timeout=220)
finally:
    subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
