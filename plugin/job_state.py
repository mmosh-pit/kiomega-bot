"""This job's counters, shared by both copies of kiduna_plugin in one Omega process.

Omega's plugin loader imports kiduna_plugin from its file path (a module that is
not in sys.modules), while MeTTa's py-call imports it again by name. Both copies
import this module by name, so they share one STATE.
"""
import time

STATE = {'job': None, 'calls': 0, 'queries': 0, 'lessons': 0, 'weighing': [],
         'format_errors': 0, 'finished': False, 'started': time.monotonic()}
