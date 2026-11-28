#!/usr/bin/env python3
"""Packaged HTTP boundary check, offline and with synthetic credentials only."""
from pathlib import Path
import secrets
import subprocess
import tempfile

name = 'kiduna-omega-bridge-smoke-' + secrets.token_hex(4)
with tempfile.TemporaryDirectory() as directory:
    key = Path(directory) / 'key'
    key.write_text('synthetic-smoke-capability-key-0123456789')
    key.chmod(0o600)
    try:
        subprocess.run(['docker', 'run', '-d', '--name', name, '--init', '--network', 'none',
                        '--read-only', '--security-opt', 'no-new-privileges:true',
                        '--tmpfs', '/data:size=16m,mode=700', '--tmpfs', '/tmp:size=16m,mode=1777',
                        '-v', str(key) + ':/run/secrets/bridge_key:ro',
                        '-e', 'TG_BOT_TOKEN=123:synthetic', '-e', 'TG_OWNER_ID=123',
                        'kiduna/omega-kiduna-bridge:poc'], check=True, capture_output=True)
        code = '''
import json,time,urllib.request,urllib.error
from pathlib import Path
key=Path('/run/secrets/bridge_key').read_text().strip()
def call(path,body,auth=True):
 req=urllib.request.Request('http://127.0.0.1:8091/'+path,data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+key} if auth else {})
 try:
  with urllib.request.urlopen(req,timeout=2) as r:return r.status,json.load(r)
 except urllib.error.HTTPError as e:return e.code,json.load(e)
for _ in range(60):
 try:
  status,body=call('snapshot',{})
  break
 except OSError:time.sleep(.1)
else:raise RuntimeError('Bridge did not start')
assert status==200 and body['goal'] is None and body['writes_enabled'] is False
assert call('snapshot',{},False)[0]==401
assert call('dispatch',{'op':'http','url':'https://invalid.test'})[0]==409
assert call('approve',{})[0]==404
assert key not in json.dumps(body)
print('PASS: packaged bridge readiness, authentication, operation allowlist and no credential exposure (offline synthetic test).')
'''
        subprocess.run(['docker', 'exec', '-i', name, 'python3', '-'], input=code, text=True, check=True, timeout=30)
        subprocess.run(['docker', 'exec', name, 'python3', '-m', 'bot_bridge.health'], check=True, timeout=5)
    finally:
        subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
