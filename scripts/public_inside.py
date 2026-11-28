"""Real pinned sandbox, two sequential chats, no network/models/real secrets."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

root = Path('/PeTTa/repos/Omega')
plugin = root / 'plugins/kiduna'
plugin.mkdir(parents=True, exist_ok=True)
for name in ('kiduna_plugin.py', 'kiduna_skill.metta'):
    shutil.copy('/poc/omega/' + name, plugin / name)
shutil.copy('/smoke/native_fixture.py', plugin / 'native_fixture.py')
(root/'config/bridge.key').write_text('offline-smoke-key-not-a-real-credential')
(root/'config/bridge.key').chmod(0o444)
(root/'config/plugins.yaml').write_text('''- name: native_fixture
  loader: python
  location: "{REPO}/plugins/kiduna"
- name: kiduna_plugin
  loader: python
  location: "{REPO}/plugins/kiduna"
- name: kiduna_skill
  loader: metta
  location: "{REPO}/plugins/kiduna"
''')
spec = importlib.util.spec_from_file_location('public_runner', '/poc/omega/public_runner.py')
runner = importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
runner.scope_native_memory()
os.environ.update(OMEGA_PROVIDER='Fixture', OMEGA_MODEL='synthetic-model', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
for session in ('111', '222'):
    cmd, env = runner.prepare(session)
    assert 'OPENAI_API_KEY' not in env and 'ANTHROPIC_API_KEY' not in env
    log_path = Path('/tmp/public-smoke-' + session + '.log')
    with log_path.open('w') as log:
        process = subprocess.Popen(cmd, env=env, stdout=log, stderr=log, start_new_session=True)
        try:
            for _ in range(180):
                result = Path('/tmp/native-smoke-result-' + session + '.json')
                if result.exists():
                    data = json.loads(result.read_text())
                    if data.get('failed'): raise RuntimeError('Native fixture reported a failed skill/provider')
                    assert len(data['seen']) == 4
                    break
                if process.poll() is not None: raise RuntimeError('Pinned public worker exited')
                time.sleep(.5)
            else: raise TimeoutError('Pinned public worker did not finish')
        except Exception:
            lines = log_path.read_text().splitlines()
            errors = [line for line in lines if any(word in line for word in ('ERROR', 'Exception', 'Traceback', 'kidunaSession', 'memoryDirectory', 'REMEMBER', 'bound', 'Permission', 'fixture'))]
            print('\n'.join((lines[:15] + errors[-35:] + lines[-8:])))  # synthetic-only fixture
            raise
        finally:
            runner.stop(process)
    memory = root / 'memory/sessions' / session
    history = (memory/'history.metta').read_text()
    assert 'omega-native-smoke-memory-marker-' + session in history
    other = '222' if session == '111' else '111'
    assert 'omega-native-smoke-memory-marker-' + other not in history
    connection = sqlite3.connect(memory/'chroma_db/chroma.sqlite3')
    documents = '\n'.join(str(row[0]) for row in connection.execute('SELECT string_value FROM embedding_metadata WHERE string_value IS NOT NULL'))
    connection.close()
    assert 'omega-native-smoke-memory-marker-' + session in documents, 'Own native vector memory missing'
    assert 'omega-native-smoke-memory-marker-' + other not in documents, 'Another chat entered vector memory'
print('PASS: both public sessions ran the pinned nobody sandbox with fixed session headers, separate histories and separate real Chroma documents; no model, Telegram, backend or external network was used.')
