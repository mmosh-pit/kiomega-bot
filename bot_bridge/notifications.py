"""Stable backend facts for notifications; never compare the model's prose."""
import hashlib

from .state import encoded

VOLATILE = {'at', 'createdat', 'updatedat', 'checkedat', 'observedat',
            'lastcheckedat', 'lastseenat', 'traceid', 'requestid', 'logid'}


class NotificationError(Exception):
    """A failed delivery is not a backend availability change."""


def stable(value):
    if isinstance(value, dict):
        return {k: stable(v) for k, v in value.items()
                if k.replace('_', '').lower() not in VOLATILE}
    if isinstance(value, list):
        return sorted((stable(x) for x in value), key=encoded)
    return value


def digest(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def action_facts(actions):
    if any(not isinstance(a, dict) for a in actions):
        raise ValueError('Unexpected Action-list contract')
    return stable([{k: a[k] for k in ('id', 'title', 'status', 'stored_status',
                    'confirmation', 'rule_check', 'receipt', 'blocker') if k in a}
                   for a in actions])


def needs_approval(action):
    if (action.get('stored_status') or action.get('status')) in {'done', 'verified', 'closed', 'cancelled'}:
        return False
    confirmation = action.get('confirmation') or {}
    status = str(confirmation.get('status') or '').lower()
    if status in {'approved', 'confirmed', 'rejected', 'denied', 'expired', 'cancelled', 'closed'}:
        return False
    return (status in {'open', 'pending', 'required', 'needs_confirmation', 'awaiting_confirmation'}
            or (action.get('rule_check') or {}).get('result') == 'needs_confirmation')
