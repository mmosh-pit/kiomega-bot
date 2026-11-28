"""Fixed routes matching the checked-in Kiduna contracts. No generic HTTP tool."""
import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request


class ApiError(ValueError):
    def __init__(self, status):
        self.status = status
        super().__init__(f'Backend request failed (HTTP {status}); response details withheld')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def request(method, url, body=None, headers=None, timeout=55):
    payload = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=payload, method=method,
        headers={'Content-Type': 'application/json', **(headers or {})})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r:
            raw = r.read(200001)
            if len(raw) > 200000:
                raise ApiError('response_too_large')
            return r.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        if exc.code == 409:
            try:
                return 409, json.loads(exc.read(200000))
            except (ValueError, UnicodeError):
                pass
        raise ApiError(exc.code) from None
    except (OSError, ValueError) as exc:
        if isinstance(exc, ApiError):
            raise
        raise ApiError('unavailable') from None


class Backend:
    def __init__(self, config, transport=request):
        self.config, self.transport = config, transport

    def public(self, method, path, body=None, *, request_key=None):
        if not self.config.api_url or not self.config.token:
            raise ValueError('Set KIDUNA_API_URL and your own KIDUNA_TOKEN privately to connect to Ki')
        headers = {'Authorization': 'Bearer ' + self.config.token}
        if request_key: headers['Idempotency-Key'] = request_key
        if path == '/v1/chat':
            return self.transport(method, self.config.api_url + path, body, headers, timeout=120)
        return self.transport(method, self.config.api_url + path, body, headers)

    def call(self, method, path, body=None, *, ki=False, internal=False):
        c = self.config
        base = c.ki_url if ki else c.backend_url
        secret = c.internal_key if internal else c.token
        if not base or not secret:
            raise ValueError('Backend connection is not configured in private .env')
        headers = {'x-internal-key': secret} if internal else {'Authorization': 'Bearer ' + secret}
        return self.transport(method, base + path, body, headers)

    def identity(self):
        if self.config.api_url:
            status, result = self.public('GET', '/v1/me')
            data, user = {'is_auth': status == 200}, result
        else:
            status, result = self.call('GET', '/is-auth')
            data = result.get('data') or {}
            user = data.get('user') or {}
        wallet = user.get('wallet') or user.get('wallet_address') or user.get('walletAddress')
        if status != 200 or not data.get('is_auth') or not isinstance(wallet, str) or not wallet:
            raise ValueError('Kiduna login is invalid or expired; configure a fresh test token locally')
        return wallet

    def dunas(self):
        if self.config.api_url: return self.public('GET', '/v1/dunas')[1]
        _, result = self.call('GET', '/dunas/mine')
        return result

    def decide(self, duna, point, message):
        if self.config.api_url:
            status, result = self.public('POST', f'/v1/dunas/{duna}/decisions/actions', {'point': point, 'message': message})
        else:
            status, result = self.call('POST', f'/api/dunas/{duna}/decisions/actions',
                {'point': point, 'as': 'me', 'message': message}, ki=True)
        if status != 200 or result.get('guideLive') is not True:
            raise ValueError('A live Guide decision is required; no draft-Guide proposals may be published')
        return result

    def steps(self, duna):
        if self.config.api_url: return self.public('GET', f'/v1/dunas/{duna}/actions')[1]
        status, result = self.call('GET', '/activities/' + urllib.parse.quote('guide:' + duna, safe='') + '/actions')
        if status != 200:
            raise ApiError(status)
        return result

    def publish(self, duna, wallet, proposal):
        if not self.config.writes:
            raise ValueError('Backend writes are off; enable KIDUNA_WRITES locally for the test account')
        if self.config.api_url:
            status, result = self.public('POST', f'/v1/dunas/{duna}/actions', {'proposal_id': proposal['id']})
            if status in (400, 401, 402, 403, 404, 409, 422, 429): raise ApiError(status)
            if status != 200 or not isinstance(result.get('action'), dict):
                raise ValueError('Publish outcome requires receipt reconciliation; no direct backend write will be attempted')
            return result
        # Same idempotency convention as app/services/guide_join.py:step_key.
        who = hashlib.sha256(wallet.encode()).hexdigest()[:16]
        body = {'wallet': wallet, 'duna_id': duna,
                'idempotency_key': f'gde02:{duna}:{who}:{proposal["id"]}'[:200]}
        for field in ('kind', 'title', 'what_will_happen', 'for_whom', 'next_owner',
                      'sharing_rule', 'blocker', 'confirmation_rule', 'effect_class',
                      'urgency', 'chapter_id', 'activity_id', 'payload', 'came_from'):
            if proposal.get(field) is not None:
                body[field] = proposal[field]
        body.update(description=proposal.get('reason'), confirmer=proposal.get('proposed_confirmer'))
        payload = proposal.get('payload') or {}
        if payload.get('template'):
            for source, target in (('tool', 'tool'), ('skill', 'skill'), ('button', 'button_label')):
                if payload.get(source):
                    body[target] = payload[source]
            if payload.get('runs') in ('writer', 'researcher'):
                body['actor_kind'] = payload['runs']
        status, result = self.call('POST', '/internal/guide-steps', body, internal=True)
        if status == 409 and result.get('error') != 'key_used':
            raise ApiError(409)
        if status not in (201, 409) or not isinstance(result.get('action'), dict) or not result['action'].get('id'):
            raise ValueError('No matching stored Action receipt; outcome requires reconciliation')
        return result

    def reconcile(self, duna, wallet, proposal_id):
        if self.config.api_url:
            status, result = self.public('GET', f'/v1/dunas/{duna}/action-receipts/' + urllib.parse.quote(proposal_id, safe=''))
            if status != 200 or not isinstance(result.get('action'), dict):
                raise ValueError('No completed matching API receipt yet; outcome remains held without replay')
            return result['action']
        query = urllib.parse.urlencode({'wallet': wallet, 'duna_id': duna})
        _, result = self.call('GET', '/internal/guide-steps?' + query, internal=True)
        who = hashlib.sha256(wallet.encode()).hexdigest()[:16]
        key = f'gde02:{duna}:{who}:{proposal_id}'[:200]
        return next((a for a in result.get('actions', []) if a.get('idempotency_key') == key), None)

    def ask(self, message, request_key, duna=None):
        body = {'message': message}
        if duna: body['duna_id'] = duna
        status, value = self.public('POST', '/v1/chat', body, request_key=request_key)
        if status == 202:
            return {'status': value.get('status', 'uncertain'), 'request_id': value.get('request_id'),
                    'note': 'Ki outcome is not confirmed; do not repeat with a new request key or claim it completed.'}
        if status != 200 or not isinstance(value.get('response'), str):
            raise ValueError('Ki API did not return a checked chat response')
        return {'response': value['response'], 'action_cards': value.get('actionCards', []),
                'request_id': value.get('request_id'), 'source': 'Kiduna Ki API'}
