"""What a Kimega job's model may write inside Omega v0.1.23, and nothing else.

Adapted from the kiomega-bot v0.1.23 plugin (Elias) and the Hive Mind Omega
kit (29 Nov 2026). Only these commands exist for a job:

- kiduna <json>: the task's one result, {"text", "source_refs"}. It ends the job.
- query <phrase> / remember <lesson>: the person's notebook, only when the job
  has one.
- weigh <expression>: Omega's logic engine on evidence, only in the weigh mode,
  and only one |- (NAL) or |~ (PLN) expression over statements that carry
  (stv frequency confidence). No other MeTTa can be written.

The final JSON is base64-encoded before Omega's text-to-MeTTa normalizer, so
its quotes cannot turn into a second command. Pure functions, no Omega imports.
"""
import base64
import json
import re

MAX_RAW = 18000
MAX_TEXT = 16000
MAX_REFS = 20
MAX_MEMORY_CHARS = 1500
MAX_WEIGH_CHARS = 2000
MAX_WEIGH_TOKENS = 240
MAX_WEIGH_DEPTH = 8

# Omega's normalizer turns these markers into quotes and new lines.
_MARKERS = ('_quote_', '_newline_')

# Logic-engine words (lib_nal.metta and lib_pln.metta in v0.1.23).
OPERATORS = frozenset({'|-', '|~'})
STATEMENTS = frozenset({
    '-->', '==>', '<->',                                     # NAL
    'Implication', 'Inheritance', 'Similarity', 'Evaluation',  # PLN
    'Member', 'Equivalence', 'Not',
})
TERMS = frozenset({'×', '[]', 'IntSet', 'ExtSet', 'Concept', 'Predicate', 'List'})
_NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_-]{0,47}$')
_VARIABLE = re.compile(r'^\$[1-9]$')
_NUMBER = re.compile(r'^(?:0(?:\.\d{1,4})?|1(?:\.0{1,4})?|\.\d{1,4})$')
_TOKEN = re.compile(r'\(|\)|[^\s()]+')
# An engine result carried into the next weighing (0.5714285714285715) is rounded, not refused.
_LONG_NUMBER = re.compile(r'(?<![\w.$])([01]?\.\d{5,})(?![\w.])')


def _short_number(match):
    return ('%.4f' % round(float(match.group(1)), 4)).rstrip('0').rstrip('.')


def encode_result(value):
    return 'kiduna ' + base64.b64encode(json.dumps(value, ensure_ascii=True).encode()).decode()


def decode_result(value):
    return json.loads(base64.b64decode(value, validate=True))


def _strip_fences(raw):
    lines = [line for line in raw.strip().splitlines() if not line.strip().startswith('```')]
    return '\n'.join(lines).strip()


def check_result(value, source_refs):
    if not isinstance(value, dict) or set(value) != {'text', 'source_refs'}:
        raise ValueError('result_shape')
    text = value['text']
    if not isinstance(text, str) or not 0 < len(text.strip()) <= MAX_TEXT:
        raise ValueError('result_text')
    refs = value['source_refs']
    if not isinstance(refs, list) or len(refs) > MAX_REFS:
        raise ValueError('result_sources')
    if not all(isinstance(ref, str) and ref in source_refs for ref in refs):
        raise ValueError('unknown_source')
    return {'text': text.strip(), 'source_refs': list(dict.fromkeys(refs))}


def _parse(tokens):
    """Nested lists from tokens; one top-level expression."""
    stack, depth = [[]], 0
    for token in tokens:
        if token == '(':
            depth += 1
            if depth > MAX_WEIGH_DEPTH:
                raise ValueError('weigh_too_deep')
            stack.append([])
        elif token == ')':
            if depth == 0:
                raise ValueError('weigh_parentheses')
            depth -= 1
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(token)
    if depth != 0 or len(stack) != 1 or len(stack[0]) != 1 or not isinstance(stack[0][0], list):
        raise ValueError('weigh_parentheses')
    return stack[0][0]


def _term(node):
    if isinstance(node, str):
        if _NAME.match(node) or _VARIABLE.match(node):
            return
        raise ValueError('weigh_word')
    if not node or node[0] not in TERMS or not 2 <= len(node) <= 5:
        raise ValueError('weigh_term')
    for part in node[1:]:
        _term(part)


def _statement(node):
    if not isinstance(node, list) or not node or node[0] not in STATEMENTS:
        raise ValueError('weigh_statement')
    if node[0] == 'Not':
        if len(node) != 2:
            raise ValueError('weigh_statement')
    elif len(node) != 3:
        raise ValueError('weigh_statement')
    for part in node[1:]:
        if isinstance(part, list) and part and part[0] in STATEMENTS:
            _statement(part)
        else:
            _term(part)


def _truth(node):
    if not isinstance(node, list) or len(node) != 3 or node[0] != 'stv':
        raise ValueError('weigh_truth')
    if not all(isinstance(x, str) and _NUMBER.match(x) for x in node[1:]):
        raise ValueError('weigh_truth')
    frequency, confidence = float(node[1]), float(node[2])
    if not (0.0 <= frequency <= 1.0 and 0.0 < confidence < 1.0):
        raise ValueError('weigh_truth')


def check_weigh(expression):
    """One (|- premise premise) or (|~ premise premise); each premise (statement (stv f c))."""
    if not isinstance(expression, str):
        raise ValueError('weigh_size')
    expression = _LONG_NUMBER.sub(_short_number, expression)
    if not 0 < len(expression) <= MAX_WEIGH_CHARS:
        raise ValueError('weigh_size')
    if any(marker in expression for marker in _MARKERS):
        raise ValueError('weigh_marker')
    tokens = _TOKEN.findall(expression)
    if len(tokens) > MAX_WEIGH_TOKENS:
        raise ValueError('weigh_size')
    top = _parse(tokens)
    if len(top) != 3 or top[0] not in OPERATORS:
        raise ValueError('weigh_operator')
    for premise in top[1:]:
        if not isinstance(premise, list) or len(premise) != 2:
            raise ValueError('weigh_premise')
        _statement(premise[0])
        _truth(premise[1])
    return ' '.join(expression.split())


MAX_COMMANDS = 4
_DECODER = json.JSONDecoder()


def _memory_words(rest):
    """A note's words, cleaned: no quotes, backslashes, markers or line breaks reach Omega."""
    words = rest
    for marker in _MARKERS:
        words = words.replace(marker, ' ')
    words = ' '.join(re.sub(r'["\\`]', '', words).split())
    if not words:
        raise ValueError('memory_empty')
    return words[:MAX_MEMORY_CHARS]


def _decode_result_json(payload):
    """Read JSON, tolerating only omitted quotes on the two result field names.

    Values still use the JSON decoder. Never rewrite answer text, evaluate code,
    or repair arbitrary syntax. Return an offset in the original input so later
    commands and command-like words inside the answer keep their boundaries.
    """
    try:
        return _DECODER.raw_decode(payload)
    except ValueError:
        pass
    if not payload.startswith('{'):
        raise ValueError('result_json')
    value, pos = {}, 1
    while True:
        field = re.match(r'\s*("(?:text|source_refs)"|text|source_refs)\s*:\s*', payload[pos:])
        if field is None:
            raise ValueError('result_json')
        key = field.group(1).strip('"')
        if key in value:
            raise ValueError('result_json')
        pos += field.end()
        item, used = _DECODER.raw_decode(payload[pos:])
        value[key] = item
        pos += used
        while pos < len(payload) and payload[pos].isspace():
            pos += 1
        if payload[pos:pos + 1] == '}':
            return value, pos + 1
        if payload[pos:pos + 1] != ',':
            raise ValueError('result_json')
        pos += 1


def _result_value(payload):
    """The result JSON at the start of payload and how many characters it used.
    A JSON string that holds the JSON is read once more (some models quote it)."""
    stripped = payload.lstrip()
    try:
        value, end = _decode_result_json(stripped)
        if isinstance(value, str):
            value = _decode_result_json(value.strip())[0]
    except ValueError:
        raise ValueError('result_json')
    return value, len(payload) - len(stripped) + end


# Where a command starts: at a line start, or glued right after the end of the
# previous command ("...)))weigh (|- ..." or "..._weigh"), never mid-sentence; and
# a weigh that opens a logic expression wherever it is glued ("evidenceweigh (|- ...",
# "command.weigh (|~ ..."), since no sentence holds that.
# Omega sometimes returns its command in one or two outer MeTTa list wrappers.
# Recognize only the same four commands; the wrappers grant no new capability.
_START = re.compile(r'(?:^[ \t>*-]*|(?<=[)\]}_]))(?P<wrappers>\({0,2})'
                    r'(?P<command>kiduna|weigh|query|remember)\b'
                    r'|(?P<glued_weigh>weigh)(?=\s*["\'`]?\(\s*\|[-~])', re.I | re.M)


def restrict_reply(raw, job, weighed=0, lessons=0, seen=()):
    """(commands for Omega's loop, their kinds) or ValueError with a short reason code.

    A reply may hold a few commands, before or after a kiduna result (its JSON is
    read as text, never as commands). Anything that is not one of this job's
    commands is dropped, never run. In the weigh mode the engine must answer
    first: weigh commands run before any result, and a result is refused while no
    engine result exists (`weighed` = 0); an expression already weighed in this
    job (`seen`) is not weighed again. With a notebook, what a query returns is
    read before any result (a result in the same reply waits), and when no lesson
    was kept (`lessons` = 0) one short lesson, the task and the answer, is kept
    with the result."""
    if not isinstance(raw, str) or not raw.strip() or len(raw) > MAX_RAW:
        raise ValueError('empty_or_too_long')
    text = _strip_fences(raw)
    refs = [context['ref'] for context in job['contexts']]
    starts = list(_START.finditer(text))
    done = {' '.join(str(expression).split()) for expression in seen}
    commands, kinds, problems, result, skip_to = [], [], [], None, 0
    for number, match in enumerate(starts):
        if match.start() < skip_to:
            continue                        # inside the result's JSON: words, not commands
        word = (match.group('command') or match.group('glued_weigh')).lower()
        stop = len(text) if number + 1 == len(starts) else starts[number + 1].start()
        rest = text[match.end():stop].strip()
        try:
            if word == 'kiduna':
                try:
                    value, used = _result_value(text[match.end():])
                except ValueError as problem:
                    problems.append(str(problem))
                    break                   # unreadable JSON: nothing after it is read
                skip_to = match.end() + used
                if result is None:
                    result = encode_result(check_result(value, refs))
                continue
            if len(commands) >= MAX_COMMANDS:
                continue
            wrappers = len(match.group('wrappers') or '')
            if wrappers:
                if not rest.endswith(')' * wrappers):
                    raise ValueError('command_parentheses')
                rest = rest[:-wrappers].rstrip()
            if word in ('query', 'remember'):
                if not job['notebook']:
                    raise ValueError('no_notebook')
                commands.append(f'{word} {_memory_words(rest.splitlines()[0] if rest else "")}')
                kinds.append(word)
            elif word == 'weigh':
                if job['mode'] != 'weigh':
                    raise ValueError('weigh_not_offered')
                expression = check_weigh(rest.strip().strip('`"\'').rstrip(':;,.'))
                if expression in done:
                    raise ValueError('weigh_repeat')
                done.add(expression)
                commands.append('weigh ' + expression)
                kinds.append('weigh')
        except ValueError as problem:
            problems.append(str(problem))
    if job['mode'] == 'weigh' and 'weigh' in kinds:
        result = None                       # the engine answers before any result is written
    if job['notebook'] and 'query' in kinds:
        result = None                       # the notes a query returns are read before any result
    if result is not None:
        if job['mode'] == 'weigh' and not weighed:
            raise ValueError('weigh_first')
        if job['notebook'] and not lessons and 'remember' not in kinds:
            answer = decode_result(result.split(' ', 1)[1])['text']
            commands.append('remember ' + _memory_words(f"Earlier task: {job['task'][:300]} Answer then: {answer[:600]}"))
            kinds.append('remember')
        commands.append(result)
        kinds.append('result')
    if not commands:
        raise ValueError(problems[0] if problems else 'unsupported_command')
    return '\n'.join(commands), kinds


def turn_note(job, calls, weighed):
    """A line for this call's prompt, from the job's own counters (never model text)."""
    if job['max_calls'] - calls <= 1:
        return ('LAST_CALL: this is the last reply this task allows. Write the result now with kiduna'
                + (', using only the numbers the engine returned.' if weighed else '.'))
    if job['mode'] == 'weigh' and weighed:
        return (f'ENGINE_RESULTS_SO_FAR: {weighed}. Weigh the next piece of evidence together with the merged '
                'statement, or, when every piece is in, write the result with kiduna.')
    return ''


def restrict_command(raw, job, weighed=0, lessons=1):
    """A reply's commands and the first kind (for tests and older callers)."""
    commands, kinds = restrict_reply(raw, job, weighed, lessons)
    return commands, kinds[0]


def skills_text(job):
    lines = ['kiduna JSON_with_exactly_text_and_source_refs (the result; ends the task)']
    if job['notebook']:
        lines.append('query short_phrase (search this person\'s notebook)')
        lines.append('remember one_short_lesson (keep it in this person\'s notebook)')
    if job['mode'] == 'weigh':
        lines.append('weigh expression (one |- or |~ logic expression; see WEIGHING in PROMPT)')
    return '; '.join(lines)


def restricted_prompt(prompt, job):
    """Replace Omega's own skill list and output rules with this job's commands."""
    head, marker, rest = prompt.partition(' SKILLS: ')
    _, feedback, tail = rest.partition(' LAST_SKILL_USE_RESULTS: ')
    if not marker or not feedback:
        raise ValueError('pinned_prompt_changed')
    return (head + ' SKILLS: ' + skills_text(job) + '. OUTPUT_FORMAT: exactly one command, no other text.'
            + ' LAST_SKILL_USE_RESULTS: ' + tail)
