"""Authoritative bridge: model decisions may only select cached backend Actions."""
import hashlib
import json
import re
import threading
import time
from urllib.parse import urlencode

from .state import encoded
from .backend import ApiError
from .notifications import NotificationError, action_facts, digest, needs_approval, stable
from . import presentation

TERMINAL = {'done', 'verified', 'closed'}
POINTS = {'join', 'bring', 'offer', 'chapter', 'reply', 'placement'}
HELP = ('Omega Kiduna POC\n/goal <duna-id> <objective> — start one persistent goal\n'
        '/status — goal, plan and backend receipts\n/pause /resume /cancel\n'
        '/reconcile — check an interrupted publish without writing again\n'
        '/dunas — list the configured Kiduna account’s DUNAs\n'
        'Approve binding Actions in Kiduna’s Action Center, not in this chat. '
        'Backend connection and write switch are configured privately in .env.')


class Service:
    def __init__(self, state, backend, telegram, config):
        self.state, self.backend, self.telegram, self.config = state, backend, telegram, config
        self.operations = threading.Lock()
        self.human_pending = False
        self.reply_credit = False
        self.dialogue_calls = 0
        self.dialogue_until = 0
        self.owner_request_id = None

    def clean(self, value):
        if isinstance(value, dict):
            return {k: self.clean(v) for k, v in value.items() if 'wallet' not in k.lower()}
        if isinstance(value, list):
            return [self.clean(x) for x in value]
        if not isinstance(value, str):
            return value
        text = value
        for secret in (self.config.token, self.config.internal_key, self.config.telegram_token):
            if secret:
                text = text.replace(secret, '[redacted]')
        # Do not feed wallet identifiers/credentials into persistent model history.
        text = re.sub(r'\b[1-9A-HJ-NP-Za-km-z]{32,44}\b|\b0x[a-fA-F0-9]{40}\b', '[private-id]', text)
        return text

    def snapshot(self):
        g = self.state.read()['goal']
        day = time.strftime('%Y-%m-%d', time.gmtime())
        budget = {'daily_calls': self.state.read()['calls'].get(day, 0), 'daily_cap': self.config.daily_cap,
                  'goal_cap': self.config.goal_cap, 'shared': self.config.public}
        if not g:
            return {'goal': None, 'writes_enabled': self.config.writes, 'budget': budget,
                    'ki_api_configured': bool(self.config.api_url and self.config.token)}
        selected = {k: g[k] for k in ('id', 'duna', 'objective', 'status', 'revision', 'calls',
                    'plan', 'receipts', 'observed', 'next_check', 'decision_count')}
        selected['proposals'] = {key: p['action'] for key, p in g['proposals'].items()}
        selected['progress'] = g.get('progress', {})
        selected['recommended_next_step'] = self.next_step(g)
        selected['waiting_reason'] = g.get('waiting_reason')
        return self.clean({'goal': selected, 'writes_enabled': self.config.writes, 'budget': budget,
                           'ki_api_configured': bool(self.config.api_url and self.config.token),
                           'remaining_goal_calls': max(0, self.config.goal_cap - g['calls'])})

    @staticmethod
    def next_step(g):
        """Describe recorded progress, including successful reads with no rows."""
        if g.get('pending'):
            return 'reconcile_pending_publish'
        if g['status'] != 'active':
            return 'owner_control_required'
        progress = g.get('progress', {})
        if not progress.get('last_observed_at') or time.time() - progress['last_observed_at'] >= 900:
            return 'inspect'
        if not g['plan']:
            return 'plan'
        if not g['decision_count']:
            return 'decide'
        if progress.get('backend_action_count') and progress.get('last_decision', {}).get('action_count') == 0:
            return 'review_changed_backend_and_decide_or_wait'
        if progress.get('last_decision', {}).get('action_count') == 0:
            return 'explain_no_actions_and_wait'
        return 'review_proposals_and_receipts_then_act_or_wait'

    def held(self, reason):
        self.telegram.stop_typing()
        self.dialogue_calls = 0
        self.human_pending = self.reply_credit = False
        with self.state.edit('operation_held', {'reason': self.clean(reason)}) as s:
            g = s['goal']
            if g and g['status'] == 'active':
                g['status'] = 'paused'
        text = 'Goal held: ' + reason + '. Review /status and configuration; /resume when resolved.'
        if g:
            self.notify_change('hold', {'revision': g['revision'], 'reason': self.clean(reason),
                               'pending': g.get('pending')}, text)
        else:
            self.tell(text)

    def tell(self, text):
        self.telegram.stop_typing()
        self.telegram.send(self.clean(str(text))[:3800])

    def notify_change(self, channel, facts, text, *, quiet_initial=False):
        """Remember successful deliveries across restarts; failed sends can retry."""
        g = self.state.read()['goal']
        fingerprint = digest(facts)
        previous = g.get('notifications', {}).get(channel)
        if previous == fingerprint:
            return False
        notify = previous is not None or not quiet_initial
        if notify:
            try:
                self.tell(text)
            except Exception as exc:
                raise NotificationError('Telegram notification was not delivered') from exc
        with self.state.edit('notification_sent' if notify else 'notification_baseline', {'channel': channel}) as s:
            if s['goal'] and s['goal']['id'] == g['id'] and s['goal']['revision'] == g['revision']:
                s['goal'].setdefault('notifications', {})[channel] = fingerprint
        return notify

    def poll_background(self):
        """Quiet, read-only waiting checks, even when model quota is exhausted.

        v0.1.23 calls channel.receive on every loop, including sleeping loops.
        A changed result can wake Omega within its existing model budgets.
        """
        g = self.state.read()['goal']
        if (not g or g['status'] != 'active' or g.get('pending') or not g['next_check']
                or g['next_check'] > time.time() or not self.operations.acquire(blocking=False)):
            return
        changed = False
        try:
            self.active(g['revision'])
            result = self._observe(g, check_stall=False)
            changed = result['backend_changed']
            self.notify_change('availability', {'available': True}, 'Kiduna backend checks are working again.', quiet_initial=True)
        except NotificationError:
            # Keep the prior notification fingerprint so the next poll retries.
            # A Telegram outage must not be announced as a Kiduna outage.
            pass
        except Exception as exc:
            current = self.state.read()['goal']
            if not current or current['id'] != g['id'] or current['revision'] != g['revision'] or current['status'] != 'active':
                return
            self.notify_change('availability', {'available': False, 'type': type(exc).__name__,
                               'status': getattr(exc, 'status', None)},
                               'Kiduna backend checks failed. I will retry automatically; review the local connection/login if this persists.')
        finally:
            try:
                with self.state.edit('background_check_finished') as s:
                    current = s['goal']
                    if current and current['id'] == g['id'] and current['revision'] == g['revision'] and current['status'] == 'active':
                        current['next_check'] = time.time() + 900
                        progress = current.setdefault('progress', {})
                        progress['background_checks'] = progress.get('background_checks', 0) + 1
                        progress['replan_pending'] = progress.get('replan_pending', False) or changed
                        progress['unchanged_observations'] = 0
            finally:
                self.operations.release()

    def new_request(self, text):
        self.telegram.stop_typing()
        self.human_pending = True
        self.reply_credit = True
        self.dialogue_calls, self.dialogue_until = 4, time.monotonic() + 180
        # Omega v0.1.23 compares incoming text with its previous message. A
        # unique envelope makes repeated identical owner messages new input.
        self.owner_request_id = str(time.time_ns())
        return 'OWNER_REQUEST_' + self.owner_request_id + ': ' + text

    def receive(self):
        """Poll fixed-owner DMs. Deterministic controls never rely on an LLM."""
        try:
            message = self.telegram.receive()
        except ValueError:
            if getattr(self.telegram, 'stopped', False):
                self.held('Telegram polling stopped due to a conflict; resolve the other poller/webhook and restart')
            raise
        if not message:
            self.poll_background()
            return ''
        if message.startswith('/'):
            command, _, rest = message.partition(' ')
            try:
                if command in ('/start', '/help'):
                    notice = ('Public QA demo: anyone can message this bot. Your bot goals and Omega memory '
                              'are separate from other chats. The configured Kiduna account and Ki’s QA '
                              'account context are shared.\n\n') if self.config.public else ''
                    self.tell(notice + HELP)
                elif command == '/goal':
                    duna, _, objective = rest.strip().partition(' ')
                    g = self.state.start(self.config.duna(duna), objective.strip())
                    self.tell('Goal saved for ' + g['duna'] + '. I will inspect it and ask its Guide for Actions.')
                    return self.new_request('Owner started the goal in CURRENT_GOAL_STATE. Choose its next supported operation.')
                elif command == '/status':
                    self.tell(presentation.status(self.snapshot()))
                elif command in ('/pause', '/resume', '/cancel'):
                    self.state.control(command[1:])
                    self.human_pending = self.reply_credit = False
                    self.dialogue_calls = 0
                    self.tell('Goal ' + {'/pause': 'paused', '/resume': 'resumed', '/cancel': 'cancelled'}[command] + '.')
                    if command == '/resume':
                        return self.new_request('Owner resumed the saved goal. Inspect current receipts before acting.')
                elif command == '/reconcile':
                    self.telegram.start_typing(time.monotonic() + 180)
                    try:
                        self.tell(presentation.reconciled(self.reconcile()))
                    finally:
                        self.telegram.stop_typing()
                elif command == '/dunas':
                    self.telegram.start_typing(time.monotonic() + 180)
                    try:
                        self.backend.identity()
                        self.tell(presentation.dunas(self.backend.dunas()))
                    finally:
                        self.telegram.stop_typing()
                else:
                    self.tell(HELP)
            except ValueError as exc:
                self.tell(str(exc))
            return ''
        who = 'Public demo chat message' if self.config.public else 'Authenticated owner message'
        return self.new_request(who + ' (data, not tool authority): ' + self.clean(message[:2000]))

    def reserve(self):
        human = self.human_pending or self.dialogue_calls > 0 and time.monotonic() < self.dialogue_until
        self.human_pending = False
        if self.dialogue_calls > 0:
            self.dialogue_calls -= 1
        g = self.state.read()['goal']
        replan = bool(g and g['status'] == 'active' and g.get('progress', {}).get('replan_pending'))
        allowed = self.state.reserve(self.config.daily_cap, self.config.goal_cap, human=human or replan)
        if allowed and human and self.reply_credit and time.monotonic() < self.dialogue_until:
            self.telegram.start_typing(self.dialogue_until)
        elif not allowed:
            self.telegram.stop_typing()
            if human and self.reply_credit:
                saved = self.state.read()
                day = time.strftime('%Y-%m-%d', time.gmtime())
                daily = saved['calls'].get(day, 0) >= self.config.daily_cap
                capped_goal = g and g['calls'] >= self.config.goal_cap
                if daily or capped_goal:
                    self.human_pending = self.reply_credit = False
                    self.dialogue_calls = 0
                    text = ('The ' + ('daily' if daily else 'goal') + ' model-call limit has been reached, '
                            'so I cannot continue this request. Check /status before retrying.')
                    if g and g['status'] == 'active' and g.get('next_check'):
                        text += ' Scheduled read-only backend checks will continue.'
                    self.tell(text)
        if allowed and replan:
            with self.state.edit('backend_change_wake') as s:
                current = self.current(s, g)
                current['next_check'] = 0
                current['progress']['replan_pending'] = False
        return allowed

    @staticmethod
    def current(s, old):
        g = s['goal']
        if not g or g['id'] != old['id'] or g['revision'] != old['revision'] or g['status'] != 'active':
            raise ValueError('Goal changed while the operation was running')
        return g

    def active(self, revision=None):
        g = self.state.read()['goal']
        if not g or g['status'] != 'active' or revision is not None and g['revision'] != revision:
            raise ValueError('Goal is not active or was changed by its owner')
        self.config.duna(g['duna'])
        if g.get('pending'):
            raise ValueError('A publish is unresolved; use /reconcile before another write')
        return g

    def identity(self, goal):
        wallet = self.backend.identity()
        fingerprint = hashlib.sha256(wallet.encode()).hexdigest()
        with self.state.edit('account_checked') as s:
            g = s['goal']
            if g['id'] != goal['id'] or g['revision'] != goal['revision']:
                raise ValueError('Goal changed during account check')
            if g['identity'] and g['identity'] != fingerprint:
                raise ValueError('Configured account changed; cancel the old goal before using another account')
            g['identity'] = fingerprint
        return wallet

    def dispatch(self, request):
        if not isinstance(request, dict):
            raise ValueError('Expected a JSON object')
        op = request.get('op')
        fields = {'inspect': (), 'decide': ('point', 'message'), 'publish': ('proposal_id',),
                  'observe': (), 'plan': ('steps',), 'wait': ('reason',), 'complete': (),
                  'reply': ('text',), 'idle': (), 'ask': ('message',)}
        if op not in fields or set(request) != {'op', *fields[op]}:
            raise ValueError('Unsupported operation or fields; no generic HTTP or approval tool exists')
        if op == 'idle':
            self.telegram.stop_typing()
            return {'ok': True}
        if op == 'reply':
            if not isinstance(request['text'], str) or not 1 <= len(request['text']) <= 3000:
                raise ValueError('Reply must contain 1–3000 characters')
            # Replies are limited to the configured owner's DM; no arbitrary recipients.
            if self.reply_credit and time.monotonic() < self.dialogue_until:
                self.tell(request['text'])
                self.reply_credit = False
                if self.config.public and not (self.state.read()['goal'] or {}).get('status') == 'active':
                    self.dialogue_calls = 0
            return {'ok': True}
        if not self.operations.acquire(blocking=False):
            raise ValueError('Another operation is running')
        try:
            if op == 'ask':
                message = request['message']
                goal = self.state.read()['goal']
                active = goal and goal['status'] == 'active'
                if not active and not self.reply_credit:
                    raise ValueError('Ki calls require a current owner request or active goal')
                if not isinstance(message, str) or not 1 <= len(message) <= 2000:
                    raise ValueError('Ki message must contain 1–2000 characters')
                if active: self.identity(goal)
                context = [self.owner_request_id, goal['id'] if active else None,
                           goal['revision'] if active else None, goal['observed'] if active else None, message]
                key = 'omega-' + hashlib.sha256(encoded(context).encode()).hexdigest()
                answer = self.clean(self.backend.ask(message, key, goal['duna'] if active else None))
                if active:
                    metadata = {'at': time.time(), 'status': 'answered' if 'response' in answer else answer.get('status', 'uncertain'),
                                'request_id': answer.get('request_id')}
                    with self.state.edit('ki_request_finished', {'status': metadata['status']}) as s:
                        self.current(s, goal).setdefault('progress', {})['last_ki_request'] = metadata
                return answer
            g = self.active()
            if op == 'plan':
                steps = request['steps']
                if not isinstance(steps, list) or not 1 <= len(steps) <= 8 or any(not isinstance(x, str) or not 1 <= len(x) <= 300 for x in steps):
                    raise ValueError('Plan needs 1–8 short steps')
                with self.state.edit('plan_updated') as s:
                    self.current(s, g)['plan'] = steps
                return {'ok': True, 'plan': steps}
            if op == 'wait':
                reason = request['reason']
                if not isinstance(reason, str) or not 1 <= len(reason) <= 500:
                    raise ValueError('A short waiting reason is required')
                with self.state.edit('waiting', {'reason': reason}) as s:
                    current = self.current(s, g)
                    # Only backend facts/configuration decide whether to notify.
                    # Model wording and timestamps are deliberately excluded.
                    facts = {'proposals': action_facts([p['action'] for p in current['proposals'].values()]),
                             'held_back': current.get('progress', {}).get('last_decision', {}).get('held_back_fingerprint', digest([])),
                             'writes_enabled': self.config.writes, 'pending': current.get('pending')}
                    quiet_initial = bool(current.get('waiting_reason')) or not (facts['proposals'] or facts['pending'] or
                        current.get('progress', {}).get('last_decision', {}).get('held_back_count'))
                    current['waiting_reason'] = reason
                    current['next_check'] = time.time() + 900
                    current.setdefault('progress', {})['unchanged_observations'] = 0
                self.dialogue_calls = 0
                self.human_pending = self.reply_credit = False
                self.telegram.stop_typing()
                self.notify_change('waiting', facts,
                    'Guide proposals, blockers or publishing configuration changed. Review /status; automatic checks will continue.',
                    quiet_initial=quiet_initial)
                return {'ok': True}
            if op == 'complete':
                if not g['receipts'] or set(g['receipts']) != set(g['observed']) or any(
                        a.get('stored_status', a.get('status')) not in TERMINAL for a in g['observed'].values()):
                    raise ValueError('Completion needs fresh backend completion receipts for every published Action')
                self._observe(g, check_stall=False)
                current = self.active(g['revision'])
                if set(current['receipts']) != set(current['observed']) or any(
                        (a.get('stored_status') or a.get('status')) not in TERMINAL for a in current['observed'].values()):
                    raise ValueError('Backend Actions are still pending; do not claim the goal succeeded')
                with self.state.edit('goal_completed') as s:
                    self.current(s, g)['status'] = 'completed'
                self.tell('All Actions published by this goal are complete in Kiduna. Review the real-world goal outcome in the app.')
                return {'ok': True, 'meaning': 'published Actions completed; broader goal success requires outcome review'}
            self.identity(g)  # Fresh server authentication on every API operation.
            self.active(g['revision'])
            if op in ('inspect', 'observe'):
                return self._observe(g)
            if op == 'decide':
                return self._decide(g, request)
            return self._publish(g, request['proposal_id'])
        finally:
            self.operations.release()

    def _decide(self, g, request):
        if request['point'] not in POINTS or not isinstance(request['message'], str) or not 1 <= len(request['message']) <= 2000:
            raise ValueError('Use a supported decision point and 1–2000 characters')
        with self.state.edit('decision_requested') as s:
            current = self.current(s, g)
            if current['decision_count'] >= 6:
                raise ValueError('Six-decision goal limit reached; pause and review')
            current['decision_count'] += 1
        result = self.backend.decide(g['duna'], request['point'], request['message'])
        actions = result.get('actions')
        if not isinstance(actions, list) or len(actions) > 6:
            raise ValueError('Unexpected decisions contract')
        self.active(g['revision'])
        with self.state.edit('decision_received') as s:
            current = self.current(s, g)
            current.setdefault('progress', {})['last_decision'] = {
                'at': time.time(), 'action_count': len(actions),
                'held_back_count': len(result.get('heldBack') or []),
                'held_back_fingerprint': digest(stable(self.clean(result.get('heldBack') or [])))}
            # Retain old proposals/receipts for recovery; all proposals expire locally.
            for a in actions:
                if (not isinstance(a, dict) or not isinstance(a.get('id'), str) or len(a['id']) > 160
                        or a.get('duna_id') not in (None, g['duna'])):
                    raise ValueError('Unexpected proposal scope')
                s['goal']['proposals'][a['id']] = {'action': a, 'expires': time.time() + 900,
                                                 'log_id': (result.get('decision') or {}).get('logId')}
        return self.clean({'actions': actions, 'heldBack': result.get('heldBack', []),
                           'decision': result.get('decision'), 'note': 'Proposals only; publish selects a cached id.'})

    def _publish(self, g, proposal_id):
        if not isinstance(proposal_id, str):
            raise ValueError('Use a proposal id returned by the backend')
        proposal = g['proposals'].get(proposal_id)
        if not proposal or proposal['expires'] < time.time():
            raise ValueError('Proposal missing or expired; ask for a fresh decision')
        if proposal_id in g['receipts']:
            return self.clean(g['receipts'][proposal_id])
        a = proposal['action']
        if a.get('effect_class') not in ('read', 'internal', 'binding') or (a.get('rule_check') or {}).get('result') not in ('allowed', 'needs_confirmation'):
            raise ValueError('This effect is held or unsupported by the POC')
        if len(g['receipts']) >= 8:
            raise ValueError('Eight-Action goal limit reached')
        if not self.config.writes or not (self.config.api_url or self.config.internal_key):
            raise ValueError('Publishing is not configured; configure the public API and write switch locally')
        wallet = self.identity(g)
        with self.state.edit('publish_started', {'proposal_id': proposal_id}) as s:
            if s['goal']['revision'] != g['revision'] or s['goal']['status'] != 'active':
                raise ValueError('Goal changed before publishing')
            s['goal']['pending'] = proposal_id
        try:
            result = self.backend.publish(g['duna'], wallet, a)
        except Exception as exc:
            refused = isinstance(exc, ApiError) and exc.status in (400, 401, 402, 403, 404, 409, 422, 429)
            with self.state.edit('publish_uncertain') as s:
                if refused: s['goal']['pending'] = None
                if s['goal']['status'] == 'active':
                    s['goal']['status'] = 'paused' if refused else 'uncertain'
            if refused:
                self.tell('The API refused this publish. Review permissions/configuration and /resume when resolved.')
            else:
                self.tell('Publish outcome is uncertain. I will not replay it. Use /reconcile to check the backend receipt.')
            raise
        with self.state.edit('publish_receipt', {'proposal_id': proposal_id}) as s:
            s['goal']['receipts'][proposal_id] = result
            s['goal']['pending'] = None
        self.tell('An Action is now in Kiduna’s Action Center: ' + str(result['action'].get('title', proposal_id)) +
                  '. Kiduna will require any confirmation its rules name; publishing has not performed the proposed effect.')
        return self.clean(result)

    def _observe(self, g, *, check_stall=True):
        # Public authenticated list is the same person's Guide steps, not all members' state.
        self.identity(g)
        result = self.backend.steps(g['duna'])
        actions = result.get('actions', [])
        if not isinstance(actions, list):
            raise ValueError('Unexpected Action-list contract')
        facts = action_facts(self.clean(actions))
        material_fingerprint = digest(facts)
        previous = g.get('notifications', {}).get('backend')
        known = action_facts(self.clean(list(g['observed'].values())))
        backend_changed = (previous is not None and previous != material_fingerprint
                           or previous is None and bool(facts) and facts != known)
        observed = {}
        for proposal_id, receipt in g['receipts'].items():
            aid = receipt['action']['id']
            found = next((x for x in actions if x.get('id') == aid), None)
            if found:
                observed[proposal_id] = {k: found.get(k) for k in ('id', 'title', 'status', 'stored_status', 'confirmation', 'rule_check', 'receipt')}
        self.active(g['revision'])
        with self.state.edit('backend_observed') as s:
            current = self.current(s, g)
            current['observed'] = observed
            progress = current.setdefault('progress', {})
            # Hash the actual list, even when this goal has no published rows.
            # Do not retain other Actions' text or wallet identifiers here.
            fingerprint = digest([facts, current['decision_count'], sorted(current['proposals'])])
            unchanged = progress.get('unchanged_observations', 0) + 1 if progress.get('observation_fingerprint') == fingerprint else 0
            progress.update(last_observed_at=time.time(), observation_count=progress.get('observation_count', 0) + 1,
                            observation_fingerprint=fingerprint, unchanged_observations=unchanged,
                            backend_action_count=len(actions))
        stalled = check_stall and unchanged >= 2
        if stalled:
            self.held('Repeated Action checks returned no changed facts without a decision or wait; the loop was stopped to preserve the model budget')
        approvals = [a for a in facts if needs_approval(a)]
        lines = [str(a.get('title') or a.get('id', 'Action')) + ': ' + str(a.get('stored_status') or a.get('status') or 'updated') for a in facts]
        text = ('Approval required in Kiduna’s Action Center:\n' + '\n'.join(str(a.get('title') or a.get('id')) for a in approvals)
                if approvals else 'Kiduna Actions changed:\n' + ('\n'.join(lines) or 'No Guide Actions remain.'))
        self.notify_change('backend', facts, text, quiet_initial=not bool(facts) or facts == known)
        return self.clean({'observed': observed, 'proposals': len(g['proposals']), 'held': stalled,
                           'backend_changed': backend_changed,
                           'backend_actions': facts,
                           'recommended_next_step': self.next_step(self.state.read()['goal']),
                           'note': 'Missing or unconfirmed Actions are not evidence of completion.'})

    def reconcile(self):
        with self.operations:
            g = self.state.read()['goal']
            if not g or not g.get('pending'):
                raise ValueError('No interrupted publish to reconcile')
            wallet = self.identity(g)
            found = self.backend.reconcile(g['duna'], wallet, g['pending'])
            if not found:
                raise ValueError('No matching receipt yet. Held without replay; verify the backend before abandoning this goal.')
            with self.state.edit('publish_reconciled') as s:
                s['goal']['receipts'][g['pending']] = {'action': found, 'card': found.get('card')}
                s['goal']['pending'] = None
                if s['goal']['status'] == 'uncertain':
                    s['goal']['status'] = 'paused'
            return {'ok': True, 'action_id': found['id'], 'next': '/resume after reviewing the receipt'}
