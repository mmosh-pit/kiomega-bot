"""Environment configuration; no credentials cross the bridge boundary."""
from dataclasses import dataclass
import os
import re
from urllib.parse import urlsplit

DUNA = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')


def base_url(value):
    if not value:
        return ''
    p = urlsplit(value)
    if (p.scheme not in ('http', 'https') or not p.hostname or p.username or p.password
            or p.path not in ('', '/') or p.query or p.fragment):
        raise ValueError('Use an http(s) origin without credentials, path or query')
    return value.rstrip('/')


@dataclass
class Settings:
    telegram_token: str = ''
    owner: str = ''
    backend_url: str = ''
    ki_url: str = ''
    token: str = ''
    internal_key: str = ''
    writes: bool = False
    allowed_dunas: tuple = ()
    daily_cap: int = 24
    goal_cap: int = 40
    api_url: str = ''
    public: bool = False

    @classmethod
    def environment(cls):
        return cls(
            telegram_token=os.getenv('TG_BOT_TOKEN', ''), owner=os.getenv('TG_OWNER_ID', ''),
            backend_url=base_url(os.getenv('KIDUNA_BACKEND_URL', '')),
            ki_url=base_url(os.getenv('KIDUNA_KI_URL', '')), token=os.getenv('KIDUNA_TOKEN', ''),
            internal_key=os.getenv('KIDUNA_INTERNAL_KEY', ''),
            api_url=base_url(os.getenv('KIDUNA_API_URL', '')),
            public=os.getenv('TG_PUBLIC', 'off') == 'on',
            writes=os.getenv('KIDUNA_WRITES', '').lower() == 'on',
            allowed_dunas=tuple(x.strip() for x in os.getenv('KIDUNA_ALLOWED_DUNAS', '').split(',') if x.strip()),
            daily_cap=max(1, min(int(os.getenv('MAX_DAILY_MODEL_CALLS', '24')), 100)),
            goal_cap=max(1, min(int(os.getenv('MAX_GOAL_MODEL_CALLS', '40')), 100)))

    def duna(self, value):
        if (not isinstance(value, str) or len(value) > 128 or not DUNA.fullmatch(value)
                or self.allowed_dunas and value not in self.allowed_dunas):
            raise ValueError('DUNA ID is invalid or outside the configured allowlist')
        return value
