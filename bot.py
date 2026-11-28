#!/usr/bin/env python3
"""Private local setup and Docker lifecycle; Python standard library only."""
import argparse
import ast
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import subprocess

from bot_bridge.backend import ApiError, request
from bot_bridge.config import Settings, base_url

ROOT = Path(__file__).resolve().parent
COMPOSE = ['docker', 'compose', '--project-directory', str(ROOT), '--env-file', str(ROOT / '.env'),
           '-f', str(ROOT / 'compose.yaml')]


def quote(value):
    if any(c in value for c in '\r\n\0'):
        raise ValueError('Configuration values must be single-line')
    return "'" + value.replace("'", "\\'") + "'"


def private_file(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(text)


def setup():
    if (ROOT / '.env').exists() or (ROOT / '.env').is_symlink():
        raise ValueError('.env already exists; setup will not replace credentials')
    provider = input('Provider [OpenAI/Anthropic] (OpenAI): ').strip() or 'OpenAI'
    if provider not in ('OpenAI', 'Anthropic'):
        raise ValueError('Choose OpenAI or Anthropic')
    model = input('Exact model ID available to your API account: ').strip()
    if not re.fullmatch(r'[A-Za-z0-9_./:+-]+', model):
        raise ValueError('Provide a model ID with no shell syntax')
    owner = input('Your numeric Telegram user ID (private owner): ').strip()
    if not owner.isdigit() or int(owner) <= 0:
        raise ValueError('Provide your positive numeric user ID, not a username')
    token = getpass.getpass('Telegram token from BotFather (hidden): ').strip()
    api_key = getpass.getpass(provider + ' API key (hidden): ').strip()
    if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', token) or not api_key:
        raise ValueError('Bot token and provider API key are required')
    local = ROOT / '.local'
    if local.is_symlink():
        raise ValueError('.local may not be a symlink')
    local.mkdir(mode=0o700, exist_ok=True)
    key = local / 'bridge-key'
    if not key.exists() and not key.is_symlink():
        private_file(key, secrets.token_hex(32))
    values = {'TG_BOT_TOKEN': token, 'TG_OWNER_ID': owner, 'OMEGA_PROVIDER': provider,
              'OMEGA_MODEL': model, 'OPENAI_API_KEY' if provider == 'OpenAI' else 'ANTHROPIC_API_KEY': api_key,
              'KIDUNA_API_URL': '',
              'KIDUNA_BACKEND_URL': '', 'KIDUNA_KI_URL': '', 'KIDUNA_TOKEN': '',
              'KIDUNA_INTERNAL_KEY': '', 'KIDUNA_WRITES': 'off', 'KIDUNA_ALLOWED_DUNAS': '',
              'MAX_DAILY_MODEL_CALLS': '24', 'MAX_GOAL_MODEL_CALLS': '40'}
    values['TG_PUBLIC'] = 'off'
    private_file(ROOT / '.env', '# Private local credentials; never commit or paste into Telegram.\n' +
                 ''.join(k + '=' + quote(v) + '\n' for k, v in values.items()))
    print('Created private .env. Add backend URLs/token locally when available. Writes stay off.')


def runtime_config():
    for path in (ROOT / '.env', ROOT / '.local/bridge-key'):
        if path.is_symlink() or not path.is_file() or stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise ValueError('Run setup; .env and .local/bridge-key must be private regular files (0600)')
    result = subprocess.run(COMPOSE + ['config', '--format', 'json'], capture_output=True, text=True)
    if result.returncode:
        raise ValueError('Compose configuration failed; details suppressed to protect secrets')
    data = json.loads(result.stdout)
    b = data['services']['bridge']['environment']
    o = data['services']['omega']['environment']
    if b.get('TG_PUBLIC', 'off') not in ('on', 'off'):
        raise ValueError('TG_PUBLIC must be on or off')
    if (o['OMEGA_PROVIDER'] not in ('OpenAI', 'Anthropic') or
            not re.fullmatch(r'[A-Za-z0-9_./:+-]+', o['OMEGA_MODEL']) or
            not o.get('OPENAI_API_KEY' if o['OMEGA_PROVIDER'] == 'OpenAI' else 'ANTHROPIC_API_KEY')):
        raise ValueError('Unsupported provider, unsafe/missing model ID or missing API key')
    if not str(b['TG_OWNER_ID']).isdigit() or int(b['TG_OWNER_ID']) <= 0 or not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', b['TG_BOT_TOKEN']):
        raise ValueError('Invalid Telegram token or numeric owner')
    base_url(b.get('KIDUNA_BACKEND_URL', ''))
    base_url(b.get('KIDUNA_KI_URL', ''))
    base_url(b.get('KIDUNA_API_URL', ''))
    if b.get('KIDUNA_WRITES') not in ('on', 'off'):
        raise ValueError('KIDUNA_WRITES must be on or off')
    if b.get('TG_PUBLIC', 'off') == 'on' and b.get('KIDUNA_WRITES') == 'on':
        raise ValueError('Public QA demo requires KIDUNA_WRITES=off')
    connected = bool(b.get('KIDUNA_TOKEN')) and (bool(b.get('KIDUNA_API_URL')) or all(b.get(x) for x in ('KIDUNA_BACKEND_URL', 'KIDUNA_KI_URL', 'KIDUNA_INTERNAL_KEY')))
    if b.get('KIDUNA_WRITES') == 'on' and not connected:
        raise ValueError('Writes require a public API URL and account token, or the legacy direct connection')
    for field in ('MAX_DAILY_MODEL_CALLS', 'MAX_GOAL_MODEL_CALLS'):
        if not str(b[field]).isdigit() or not 1 <= int(b[field]) <= 100:
            raise ValueError(field + ' must be 1–100')
    if len((ROOT / '.local/bridge-key').read_text().strip()) < 32:
        raise ValueError('Bridge key is too short')
    return data


def doctor():
    data = runtime_config()
    wanted = data['services']['bridge']['environment']['TG_BOT_TOKEN']
    ps = subprocess.run(['docker', 'ps', '-aq'], capture_output=True, text=True, check=True)
    containers = []
    if ps.stdout.split():
        inspected = subprocess.run(['docker', 'inspect', *ps.stdout.split()], capture_output=True, text=True, check=True)
        containers = json.loads(inspected.stdout)
    for c in containers:
        labels = c['Config'].get('Labels') or {}
        ours = labels.get('com.docker.compose.project') == 'kiduna-omega-bot' and labels.get('com.docker.compose.project.working_dir') == str(ROOT)
        env = dict(x.split('=', 1) for x in c['Config'].get('Env', []) if '=' in x)
        active = c.get('State', {}).get('Status') in ('running', 'restarting', 'paused')
        memory = any(m.get('Name') in ('kiduna-omega-bot_memory', 'kiduna-omega-bot_state') for m in c.get('Mounts', []))
        if active and not ours and (env.get('TG_BOT_TOKEN') == wanted or memory):
            raise ValueError('Another active local container uses this token or POC memory; stop it first')
    # getWebhookInfo is read only; never silently remove a webhook.
    _, payload = request('POST', 'https://api.telegram.org/bot' + wanted + '/getWebhookInfo', {}, timeout=15)
    if not payload.get('ok') or payload.get('result', {}).get('url'):
        raise ValueError('Bot token invalid or Telegram webhook configured; resolve it before polling')
    print('Private configuration, local container conflicts and Telegram webhook checks passed.')
    print('Remote/non-Docker pollers cannot be ruled out; ensure this token is used only here.')


def check():
    for path in list((ROOT / 'bot_bridge').glob('*.py')) + list((ROOT / 'omega').glob('*.py')) + [ROOT / 'bot.py']:
        ast.parse(path.read_text(), filename=str(path))
    if 'FROM singularitynet/omega:v0.1.23 AS omega' not in (ROOT / 'Dockerfile').read_text():
        raise ValueError('Revalidate the pinned release before changing the image')
    if (ROOT / '.env').is_file():
        runtime_config()
        print('Static source and private runtime configuration checks passed.')
    else:
        print('Static source checks passed. Runtime credentials are not configured; run setup.')


def main():
    # python.org macOS installs can lack their default CA file even though
    # macOS's public trust bundle exists. Keep certificate verification on.
    if (not os.environ.get('SSL_CERT_FILE') and not ssl.get_default_verify_paths().cafile
            and Path('/etc/ssl/cert.pem').is_file()):
        os.environ['SSL_CERT_FILE'] = '/etc/ssl/cert.pem'
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('setup', 'check', 'doctor', 'up', 'down', 'status', 'logs'))
    args = parser.parse_args()
    try:
        if args.command == 'setup': setup()
        elif args.command == 'check': check()
        elif args.command == 'doctor': doctor()
        elif args.command == 'up':
            doctor()
            subprocess.run(COMPOSE + ['up', '--build', '-d'], check=True)
        elif args.command == 'down':
            runtime_config()
            subprocess.run(COMPOSE + ['stop'], check=True)  # No rm, no down -v.
        elif args.command == 'status':
            runtime_config()
            subprocess.run(COMPOSE + ['ps', '-a'], check=True)
        else:
            runtime_config()
            subprocess.run(COMPOSE + ['logs', '--tail', '80', 'bridge'], check=True)
    except (ValueError, ApiError) as exc:
        parser.exit(1, str(exc) + '\n')
    except subprocess.SubprocessError:
        parser.exit(1, 'Docker command failed; raw diagnostics suppressed to protect credentials.\n')


if __name__ == '__main__':
    main()
