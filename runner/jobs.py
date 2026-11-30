"""One Kimega job = one native Omega v0.1.23 process with its own folder.

- No notebook: a fresh folder that is deleted afterwards (nothing is kept).
- Notebook: the person's own folder under /data/notebooks/<id>, where Omega
  keeps its history and Chroma memory between jobs. Only that folder is
  writable for the job (Omega's own Landlock file policy).

Every job runs as `nobody`, with no model key (the key stays in Omega's local
proxy), no shell, files, web or messages (see plugin/boundary.py).
"""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time

ROOT = Path('/PeTTa/repos/Omega')
PLUGIN = ROOT / 'plugins/kiduna'
JOB_CONFIG = Path('/opt/kimega/job.yaml')
DATA = Path(os.environ.get('OMEGA_DATA', '/data'))
NOTEBOOKS = DATA / 'notebooks'
JOBS = DATA / 'jobs'
LOGS = DATA / 'logs'
NOBODY = 65534

PROVIDER = os.environ.get('OMEGA_PROVIDER', 'OpenAI')
MODEL = os.environ.get('OMEGA_MODEL', '')
EMBEDDINGS = os.environ.get('EMBEDDING_PROVIDER', 'OpenAI')
KEEP_LOGS = os.environ.get('OMEGA_KEEP_LOGS', 'off') == 'on'
STARTUP_SECONDS = int(os.environ.get('OMEGA_STARTUP_SECONDS', '40'))

RUN_ID = re.compile(r'^omega:[a-f0-9]{32}$')
NOTEBOOK_ID = re.compile(r'^[a-f0-9]{64}$')
REF = re.compile(r'^[A-Za-z0-9][A-Za-z0-9:._/#@-]{0,199}$')
MODES = ('think', 'weigh')
DEFAULT_CALLS = {'think': 4, 'weigh': 6}

READ_ONLY = ['/bin', '/usr', '/lib', '/proc', '/dev/urandom', '/etc', '/opt', '/var/log',
             '/sys/devices/system', '/PeTTa']
SAFE_ENV = ('PATH', 'LANG', 'LC_ALL', 'HF_HOME', 'SENTENCE_TRANSFORMERS_HOME', 'OMEGA_DIR')


class JobError(ValueError):
    """The request is not a valid job; nothing was started."""


def _text(value, low, high):
    return isinstance(value, str) and low <= len(value.strip()) and len(value) <= high


def _int(body, key, low, high, default):
    value = body.get(key, default)
    if type(value) is not int or not low <= value <= high:
        raise JobError(f'invalid_{key}')
    return value


def validate(body):
    """A clean job from the request body, or JobError."""
    if not isinstance(body, dict):
        raise JobError('invalid_body')
    allowed = {'run_id', 'notebook', 'mode', 'task', 'contexts', 'max_calls', 'max_output_tokens', 'timeout_seconds'}
    if set(body) - allowed:
        raise JobError('unknown_fields')
    run_id, notebook, mode = body.get('run_id'), body.get('notebook'), body.get('mode', 'think')
    if not isinstance(run_id, str) or not RUN_ID.match(run_id):
        raise JobError('invalid_run_id')
    if notebook is not None and (not isinstance(notebook, str) or not NOTEBOOK_ID.match(notebook)):
        raise JobError('invalid_notebook')
    if mode not in MODES:
        raise JobError('invalid_mode')
    task = body.get('task')
    if not _text(task, 1, 8000):
        raise JobError('invalid_task')
    contexts = body.get('contexts', [])
    if not isinstance(contexts, list) or len(contexts) > 20:
        raise JobError('invalid_contexts')
    clean = []
    for item in contexts:
        if not isinstance(item, dict) or set(item) != {'ref', 'revision', 'text'}:
            raise JobError('invalid_context')
        if not (isinstance(item['ref'], str) and REF.match(item['ref'])):
            raise JobError('invalid_context_ref')
        if not (_text(item['revision'], 1, 200) and _text(item['text'], 1, 16000)):
            raise JobError('invalid_context')
        clean.append({'ref': item['ref'], 'revision': item['revision'].strip(), 'text': item['text'].strip()})
    if len({c['ref'] for c in clean}) != len(clean):
        raise JobError('duplicate_context_ref')
    if len(json.dumps(clean, ensure_ascii=True)) > 24000:
        raise JobError('contexts_too_long')
    return {
        'run_id': run_id, 'notebook': notebook, 'mode': mode, 'task': task.strip(), 'contexts': clean,
        'max_calls': _int(body, 'max_calls', 1, 8, DEFAULT_CALLS[mode]),
        # The model's reasoning and its reply share this limit (1 Dec: 1400 left no room for a weighed result).
        'max_output_tokens': _int(body, 'max_output_tokens', 128, 4000, 4000),
        'timeout_seconds': _int(body, 'timeout_seconds', 10, 170, 110),
    }


def _own(path):
    os.chown(path, NOBODY, NOBODY, follow_symlinks=False)


def _own_tree(path):
    for base, dirs, files in os.walk(path, followlinks=False):
        _own(base)
        for name in dirs + files:
            _own(Path(base) / name)


def _prompt(job):
    parts = [(PLUGIN / 'prompt-base.txt').read_text().strip()]
    if job['notebook']:
        parts.append((PLUGIN / 'prompt-notebook.txt').read_text().strip())
    if job['mode'] == 'weigh':
        parts.append((PLUGIN / 'prompt-weigh.txt').read_text().strip())
    return '\n\n'.join(parts) + '\n'


def _prepare(job):
    """The job's folder, its settings and file policy; returns (folder, config, policy, ephemeral)."""
    for path in (NOTEBOOKS, JOBS, LOGS):
        path.mkdir(parents=True, exist_ok=True)
        path.chmod(0o711)
    hex_id = job['run_id'].split(':', 1)[1]
    ephemeral = job['notebook'] is None
    folder = (JOBS / hex_id) if ephemeral else (NOTEBOOKS / job['notebook'])
    if ephemeral and folder.exists():
        raise JobError('run_id_in_use')
    folder.mkdir(mode=0o700, exist_ok=True)
    folder.chmod(0o700)
    (folder / 'chroma_db').mkdir(exist_ok=True)
    (folder / 'tmp').mkdir(exist_ok=True)
    for name in ('_job.json', '_result.json', '_result.tmp'):
        (folder / name).unlink(missing_ok=True)
    (folder / 'prompt.txt').write_text(_prompt(job))
    (folder / '_job.json').write_text(json.dumps(job, ensure_ascii=True))
    settings = JOB_CONFIG.read_text().replace('__MEMORY__', str(folder)).replace('__CHROMA__', str(folder / 'chroma_db'))
    run_dir = JOBS / f'{hex_id}.run'
    run_dir.mkdir(mode=0o755, exist_ok=True)
    config = run_dir / 'omega.yaml'
    config.write_text(settings)
    policy = run_dir / 'policy.yaml'
    policy.write_text(json.dumps({
        'version': 1,
        'filesystem_policy': {'include_workdir': False, 'read_only': READ_ONLY + [str(run_dir)],
                              'read_write': [str(folder), '/dev/null']},
        'landlock': {'compatibility': 'best_effort'},
    }))
    for path in (config, policy):
        path.chmod(0o644)
    _own_tree(folder)
    return folder, config, policy, ephemeral, run_dir


def _stop(process):
    if process is None or process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
    except (ProcessLookupError, PermissionError):
        return
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)


def _read_result(folder):
    path = folder / '_result.json'
    if not path.exists() or path.stat().st_size > 131072:
        return None
    try:
        value = json.loads(path.read_text())
    except ValueError:
        return None
    return value if isinstance(value, dict) and value.get('status') in ('completed', 'failed', 'limited') else None


def run(job, cancelled, on_start=None):
    """Run one validated job to its end; `cancelled` is a threading.Event."""
    started = time.monotonic()
    folder, config, policy, ephemeral, run_dir = _prepare(job)
    env = {key: os.environ[key] for key in SAFE_ENV if key in os.environ}
    env.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1', PYTHONUNBUFFERED='1',
               CHROMA_DB_PATH=str(folder / 'chroma_db'), EMBEDDING_PROVIDER=EMBEDDINGS, TMPDIR=str(folder / 'tmp'))
    args = ['GATEWAY_URL=http://localhost:8080', 'commchannel=KidunaJob', 'provider=KidunaBounded',
            f'kidunaProvider={PROVIDER}', f'model={MODEL}', f'embeddingprovider={EMBEDDINGS}',
            f'config={config}', f'securityPolicyPath={policy}']
    command = ['su', '--group', 'nogroup', 'nobody', '-s', '/bin/sh', '-c', 'exec sh run.sh run.metta "$@"', 'sh', *args]
    log = None
    if KEEP_LOGS:
        log = open(LOGS / f"{job['run_id'].split(':', 1)[1]}.log", 'wb')
        os.chmod(log.name, 0o600)
    process = None
    outcome = {'status': 'unknown', 'reason': 'not_finished'}
    try:
        process = subprocess.Popen(command, cwd='/PeTTa', env=env, start_new_session=True,
                                   stdout=log or subprocess.DEVNULL, stderr=subprocess.STDOUT if log else subprocess.DEVNULL)
        if on_start:
            on_start(process)
        deadline = started + job['timeout_seconds'] + STARTUP_SECONDS
        while True:
            result = _read_result(folder)
            if result is not None:
                outcome = result
                break
            if cancelled.is_set():
                outcome = {'status': 'cancelled', 'reason': 'stopped_by_request'}
                break
            if process.poll() is not None:
                outcome = {'status': 'failed', 'reason': f'omega_exited:{process.returncode}'}
                break
            if time.monotonic() >= deadline:
                outcome = {'status': 'unknown', 'reason': 'timeout'}
                break
            time.sleep(0.1)
    finally:
        _stop(process)
        if log:
            log.close()
        for name in ('_job.json', '_result.json', '_result.tmp'):
            (folder / name).unlink(missing_ok=True)
        shutil.rmtree(run_dir, ignore_errors=True)
        if ephemeral:
            shutil.rmtree(folder, ignore_errors=True)
    outcome['seconds'] = round(time.monotonic() - started, 1)
    outcome['run_id'] = job['run_id']
    outcome.setdefault('engine', 'Omega/v0.1.23')
    if job['notebook'] and outcome['status'] in ('unknown', 'cancelled'):
        outcome['notebook_may_have_changed'] = True
    return outcome
