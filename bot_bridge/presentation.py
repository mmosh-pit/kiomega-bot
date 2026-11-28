"""Human Telegram replies; structured bridge/model contracts stay unchanged."""
import math
import time

from .notifications import needs_approval


def text(value, fallback='', limit=300):
    value = ' '.join(value.split()) if isinstance(value, str) else fallback
    return value if len(value) <= limit else value[:limit - 1] + '…'


def label(value):
    return text(value, 'Not reported', 60).replace('_', ' ').capitalize()


def dunas(result):
    rows = result.get('memberships')
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError('Kiduna returned an unexpected DUNA list; please try again later.')
    if not rows:
        return 'You have no DUNA memberships yet. Join a DUNA in Kiduna, then send /dunas again.'
    lines = ['Your DUNAs']
    for row in rows[:6]:
        slug = text(row.get('dunaId') or row.get('duna_id') or row.get('id'), 'Unknown DUNA', 128)
        name = text(row.get('name') or row.get('dunaName'), slug.replace('-', ' ').title(), 70)
        votes = 'Yes' if row.get('votes') is True else 'Not currently granted' if row.get('votes') is False else 'Not reported'
        lines += ['', name + ' (' + slug + ')',
                  'Role: ' + label(row.get('role')) + ' · Standing: ' + label(row.get('standing')),
                  'Membership: ' + label(row.get('status')) + ' · Voting: ' + votes]
        if row.get('says'):
            lines.append(text(row['says'], limit=160))
    if len(rows) > 6:
        lines += ['', 'Showing 6 of ' + str(len(rows)) + ' memberships. Your full list is available in Kiduna.']
    lines += ['', 'To start a goal: /goal <duna-id> <objective>']
    return '\n'.join(lines)


NEXT = {
    'inspect': 'Check the current Actions.',
    'plan': 'Prepare a plan.',
    'decide': 'Ask the Guide for suitable Actions.',
    'reconcile_pending_publish': 'Send /reconcile to check the interrupted publication before resuming.',
    'owner_control_required': 'Waiting for your instruction.',
    'review_changed_backend_and_decide_or_wait': 'Review the changed Actions and ask the Guide or wait.',
    'explain_no_actions_and_wait': 'No new Actions were proposed; wait for a change.',
    'review_proposals_and_receipts_then_act_or_wait': 'Review the proposals and Action receipts.',
}


def status(snapshot, now=None):
    budget = snapshot.get('budget') or {}
    lines = ['Ki connection: ' + ('Configured' if snapshot.get('ki_api_configured') else 'Not configured'),
             'Publishing: ' + ('On' if snapshot.get('writes_enabled') else 'Off'),
             ('Shared bot model calls today (UTC): ' if budget.get('shared') else 'Model calls today (UTC): ')
             + str(budget.get('daily_calls', 0)) + '/' + str(budget.get('daily_cap', 24))]
    goal = snapshot.get('goal')
    if not goal:
        return '\n'.join(lines + ['', 'No saved goal. Ask Ki a question or start with /goal <duna-id> <objective>.'])
    receipts, observed = goal.get('receipts') or {}, goal.get('observed') or {}
    actions = list(observed.values()) or [row['action'] for row in receipts.values() if isinstance(row.get('action'), dict)]
    lines += ['', 'Goal status: ' + label(goal.get('status')), 'DUNA: ' + text(goal.get('duna')),
              'Objective: ' + text(goal.get('objective'), limit=500),
              'Goal model calls: ' + str(goal.get('calls', 0)) + '/' + str(budget.get('goal_cap', 40)),
              'Proposals: ' + str(len(goal.get('proposals') or {})) + ' · Published Actions: ' + str(len(receipts))]
    if any(needs_approval(action) for action in actions):
        lines.append('Approval needed: review the pending Action in Kiduna’s Action Center.')
    if goal.get('waiting_reason'):
        lines += ['', 'Waiting: ' + text(goal['waiting_reason'])]
    next_step = snapshot.get('recommended_next_step')
    if next_step in NEXT:
        lines.append('Next: ' + NEXT[next_step])
    if goal.get('status') == 'active' and goal.get('next_check'):
        minutes = max(0, math.ceil((goal['next_check'] - (time.time() if now is None else now)) / 60))
        lines.append('Automatic check: ' + ('due now' if not minutes else 'in ' + str(minutes) + ' minute' + ('s' if minutes != 1 else '')) + '.')
    plan = goal.get('plan') or []
    if plan:
        lines += ['', 'Plan:'] + [str(i) + '. ' + text(step, limit=170) for i, step in enumerate(plan[:5], 1)]
    if actions:
        lines += ['', 'Last known Actions (publication does not mean execution):']
        for action in actions[:3]:
            state = 'Waiting for approval in Kiduna' if needs_approval(action) else label(action.get('stored_status') or action.get('status'))
            lines.append('• ' + text(action.get('title'), 'Action', 130) + ' — ' + state)
    return '\n'.join(lines)


def reconciled(result):
    if not result.get('ok'):
        return 'The publication is still unconfirmed. Review the Action in Kiduna before continuing.'
    return ('Found the matching Action receipt. No publication was repeated. '
            'Review the Action in Kiduna, then send /resume when ready. '
            'A publication receipt does not mean the Action has been carried out.')
