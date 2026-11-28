"""Run one native Omega process at a time with a separate memory per chat."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time
import urllib.request

ROOT = Path('/PeTTa/repos/Omega')
SOURCE = Path('/poc/omega')
SESSION = re.compile(r'^[1-9][0-9]{0,19}$')


def scope_native_memory():
    """v0.1.23 has hardcoded history and vector paths; fail closed on drift."""
    replacements = {
        ROOT / 'src/memory.metta': [
            ('(library Omega (py-str ("./memory/prompt_" $provider ".txt")))', '(let $name (py-str ("prompt_" $provider ".txt")) (py-call (helper.kiduna_memory_file $name)))', 1),
            ('(library Omega ./memory/prompt.txt)', '(py-call (helper.kiduna_memory_file "prompt.txt"))', 1),
            ('(library Omega ./memory/history.metta)', '(py-call (helper.kiduna_memory_file "history.metta"))', 2),
        ],
        ROOT.parent / 'petta_lib_chromadb/lib_chromadb.py': [
            ('import uuid\nimport chromadb', 'import uuid\nimport os\nimport chromadb', 1),
            ('chromadb.PersistentClient(path="./chroma_db")', 'chromadb.PersistentClient(path=os.environ.get("CHROMA_DB_PATH", "./chroma_db"))', 1),
        ],
        ROOT / 'src/helper.py': [
            ('    filename = "repos/Omega/memory/history.metta"',
             '    filename = kiduna_memory_file("history.metta")', 1),
        ],
    }
    for path, items in replacements.items():
        data = path.read_text()
        for old, new, expected in items:
            if old not in data and new in data: continue
            if data.count(old) != expected:
                raise RuntimeError('Pinned Omega memory implementation changed; public mode refused')
            data = data.replace(old, new)
        if path == ROOT / 'src/helper.py' and 'def kiduna_memory_file(' not in data:
            data += ('\n\ndef kiduna_memory_file(name):\n'
                     '    from config import config_get_by_key\n'
                     '    from pathlib import Path\n'
                     '    return str(Path(config_get_by_key("memoryDirectory", "repos/Omega/memory")) / name)\n')
        path.write_text(data)


def controller(path, body):
    key = (ROOT / 'config/bridge.key').read_text().strip()
    req = urllib.request.Request('http://bridge:8091/' + path, data=json.dumps(body).encode(),
                                headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)


def prepare(session):
    if not isinstance(session, str) or not SESSION.fullmatch(session):
        raise ValueError('Invalid native worker session')
    memory = ROOT / 'memory/sessions' / session
    memory.mkdir(parents=True, exist_ok=True)
    (memory / 'chroma_db').mkdir(exist_ok=True)
    shutil.copyfile(SOURCE / 'prompt.txt', memory / 'prompt.txt')
    for base, dirs, files in os.walk(memory):
        os.chown(base, 65534, 65534)
        for name in dirs + files: os.chown(Path(base) / name, 65534, 65534)
    template = (SOURCE / 'config.yaml').read_text()
    template = template.replace('memoryDirectory: ./repos/Omega/memory', 'memoryDirectory: ' + str(memory))
    template = template.replace('chromaDbPath: /PeTTa/repos/Omega/memory/chroma_db', 'chromaDbPath: ' + str(memory / 'chroma_db'))
    config = ROOT / 'config' / ('public-' + session + '.yaml')
    config.write_text(template)
    # Match v0.1.23's native environment scrub. A session is a fixed config
    # argument; the upstream entrypoint would scrub arbitrary session env vars.
    safe = ('HOME USER PATH HOSTNAME TERM LANG LC_ALL PYTHONDONTWRITEBYTECODE PYTHONUNBUFFERED '
            'HF_HOME SENTENCE_TRANSFORMERS_HOME HF_HUB_OFFLINE TRANSFORMERS_OFFLINE '
            'CHROMA_DB_PATH EMBEDDING_PROVIDER OMEGA_DIR MEMORY_DIR TEST_SERVER_IP').split()
    env = {k: v for k, v in os.environ.items() if k in safe}
    env.update(CHROMA_DB_PATH=str(memory / 'chroma_db'), EMBEDDING_PROVIDER='Local')
    cmd = ['/bin/sh', str(SOURCE / 'public_worker.sh'), 'commchannel=KidunaTelegram', 'provider=KidunaBounded',
           'kidunaProvider=' + os.environ.get('OMEGA_PROVIDER', 'OpenAI'), 'model=' + os.environ['OMEGA_MODEL'],
           'kidunaSession=' + session, 'embeddingprovider=Local', 'config=' + str(config),
           'securityPolicyPath=' + str(ROOT / 'profile/policy.yaml')]
    return cmd, env


def stop(process):
    if process is None or process.poll() is not None: return
    os.killpg(process.pid, signal.SIGTERM)
    try: process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)


def main():
    scope_native_memory()
    # The pinned entrypoint starts Nginx before dropping model-worker authority.
    # Start its credential proxy once, not once per user/process switch.
    env = {**os.environ, 'EMBEDDING_PROVIDER': 'Local', 'EMBEDDING_MODEL': '',
           'OPENAIAPI_URL': 'http://localhost:8080/', 'MM_URL': 'http://localhost:8080/',
           'OPENCLAW_URL': 'http://localhost:8080/'}
    subprocess.run(['su', 'www-data', '-s', '/bin/sh', '-c', 'sh /opt/nginx/nginx.sh'], env=env, check=True)
    process, current = None, None
    closing = False
    def shutdown(*_):
        nonlocal closing
        closing = True
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    try:
        while not closing:
            if process is not None and process.poll() is not None:
                try: controller('worker-exit', {'session': current})
                except Exception: pass
                process, current = None, None
            try: selected = controller('session', {'running': current}).get('session')
            except Exception:
                time.sleep(2)
                continue
            if selected != current:
                stop(process)
                process, current = None, None
                if selected:
                    cmd, env = prepare(selected)
                    # User conversations must not be mixed in shared container logs.
                    process = subprocess.Popen(cmd, env=env, start_new_session=True,
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    current = selected
            time.sleep(2)
    finally:
        stop(process)


if __name__ == '__main__': main()
