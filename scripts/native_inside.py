"""Runs inside an offline ephemeral container, under the pinned sandbox."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time

target = Path('/PeTTa/repos/Omega')
plugin = target / 'plugins/kiduna'
plugin.mkdir(parents=True, exist_ok=True)
for name in ('kiduna_plugin.py', 'kiduna_skill.metta'):
    shutil.copy('/poc/omega/' + name, plugin / name)
shutil.copy('/smoke/native_fixture.py', plugin / 'native_fixture.py')
(target / 'config/bridge.key').write_text('offline-smoke-key-not-a-real-credential')
(target / 'config/bridge.key').chmod(0o444)
(target / 'config/plugins.yaml').write_text('''- name: native_fixture
  loader: python
  location: "{REPO}/plugins/kiduna"
- name: kiduna_plugin
  loader: python
  location: "{REPO}/plugins/kiduna"
- name: kiduna_skill
  loader: metta
  location: "{REPO}/plugins/kiduna"
''')
shutil.copy('/poc/omega/config.yaml', target / 'config/kiduna.yaml')
shutil.copy('/poc/omega/prompt.txt', target / 'memory/prompt.txt')
(target / 'memory/chroma_db').mkdir(exist_ok=True)
for path in (target / 'memory').rglob('*'):
    os.chown(path, 65534, 65534)
os.chown(target / 'memory', 65534, 65534)
env = {k: v for k, v in os.environ.items() if k in ('PATH', 'HOME', 'HF_HOME', 'SENTENCE_TRANSFORMERS_HOME')}
env.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1')
env['CHROMA_DB_PATH'] = str(target / 'memory/chroma_db')
args = 'exec sh run.sh run.metta commchannel=KidunaTelegram provider=KidunaBounded kidunaProvider=Fixture embeddingprovider=Local config=/PeTTa/repos/Omega/config/kiduna.yaml securityPolicyPath=/PeTTa/repos/Omega/profile/policy.yaml'
with open('/tmp/native-smoke.log', 'w') as log:
    process = subprocess.Popen(['su', '--group', 'nogroup', 'nobody', '-s', '/bin/sh', '-c', args],
                               cwd='/PeTTa', env=env, stdout=log, stderr=log, start_new_session=True)
    try:
        for _ in range(240):
            result = Path('/tmp/native-smoke-result.json')
            if result.exists():
                data = json.loads(result.read_text())
                assert len(data['seen']) == 4, data
                assert data['dispatch']['op'] == 'reply', data
                history = (target / 'memory/history.metta').read_text()
                assert 'omega-native-smoke-memory-marker' in history
                print('PASS: pinned native loop loaded the plugin, executed kiduna, remember, query and reply with an offline scripted provider.')
                print('This is a runtime plumbing check, not live model, Telegram or backend evidence.')
                break
            if process.poll() is not None:
                raise RuntimeError('Native Omega exited before all fixture commands ran')
            time.sleep(.5)
        else:
            raise TimeoutError('Native smoke timed out')
    except Exception:
        # Synthetic-only logs; this container has no real credentials/data.
        lines = Path('/tmp/native-smoke.log').read_text().splitlines()
        errors = [line[:1800] for line in lines if any(x in line for x in ('ERROR', 'Exception', 'Errno', 'Traceback'))]
        print('\n'.join(errors[-18:]))
        raise
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
