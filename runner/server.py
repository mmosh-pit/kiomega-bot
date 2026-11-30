"""Kimega's Omega runner: a small private HTTP service that Ki calls.

POST   /jobs           run one job (blocks until its result) -> result JSON
DELETE /jobs/<run_id>  stop a running job
GET    /health         engine, model and how many jobs run now

Every call needs `Authorization: Bearer <OMEGA_RUNNER_KEY>`. The service is
meant for Ki's private Docker network (or 127.0.0.1 locally), never the internet.
"""
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import time

import jobs

KEY = os.environ.get('OMEGA_RUNNER_KEY', '')
PORT = int(os.environ.get('OMEGA_RUNNER_PORT', '8030'))
MAX_JOBS = int(os.environ.get('OMEGA_MAX_JOBS', '2'))
WAIT_FOR_SLOT = int(os.environ.get('OMEGA_SLOT_WAIT_SECONDS', '20'))
MAX_BODY = 65536

slots = threading.BoundedSemaphore(MAX_JOBS)
lock = threading.Lock()
running = {}          # run_id -> threading.Event (stop)
notebooks_in_use = set()


class Handler(BaseHTTPRequestHandler):
    server_version = 'kimega-omega-runner'

    def log_message(self, fmt, *args):
        # Method, path and status only: job text never goes to the log.
        print(f'{self.command} {self.path.split("?")[0]} {args[1] if len(args) > 1 else ""}', flush=True)

    def _send(self, code, body):
        data = json.dumps(body, ensure_ascii=True).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self):
        given = self.headers.get('Authorization', '')
        if not KEY or not hmac.compare_digest(given.encode(), f'Bearer {KEY}'.encode()):
            self._send(401, {'error': 'unauthorized'})
            return False
        return True

    def do_GET(self):
        if not self._authorized():
            return
        if self.path != '/health':
            return self._send(404, {'error': 'not_found'})
        with lock:
            busy = len(running)
        self._send(200, {'ok': True, 'engine': 'Omega/v0.1.23', 'provider': jobs.PROVIDER, 'model': jobs.MODEL,
                         'embeddings': jobs.EMBEDDINGS, 'running': busy, 'max_jobs': MAX_JOBS})

    def do_DELETE(self):
        if not self._authorized():
            return
        prefix = '/jobs/'
        run_id = self.path[len(prefix):] if self.path.startswith(prefix) else ''
        with lock:
            stop = running.get(run_id)
        if stop is None:
            return self._send(404, {'status': 'not_running'})
        stop.set()
        self._send(202, {'status': 'cancel_requested', 'run_id': run_id})

    def do_POST(self):
        if not self._authorized():
            return
        if self.path != '/jobs':
            return self._send(404, {'error': 'not_found'})
        length = int(self.headers.get('Content-Length') or 0)
        if not 0 < length <= MAX_BODY:
            return self._send(413, {'error': 'body_size'})
        try:
            job = jobs.validate(json.loads(self.rfile.read(length)))
        except (ValueError, jobs.JobError) as problem:
            return self._send(400, {'status': 'refused', 'reason': str(problem) or 'invalid_json'})
        if not slots.acquire(timeout=WAIT_FOR_SLOT):
            return self._send(503, {'status': 'busy', 'reason': 'all_workers_busy', 'run_id': job['run_id']})
        stop = threading.Event()
        registered = False
        try:
            with lock:
                if job['run_id'] in running:
                    refusal = (409, {'status': 'refused', 'reason': 'run_id_in_use', 'run_id': job['run_id']})
                elif job['notebook'] and job['notebook'] in notebooks_in_use:
                    refusal = (503, {'status': 'busy', 'reason': 'notebook_in_use', 'run_id': job['run_id']})
                else:
                    running[job['run_id']] = stop
                    if job['notebook']:
                        notebooks_in_use.add(job['notebook'])
                    registered = True
            if not registered:
                return self._send(*refusal)
            try:
                result = jobs.run(job, stop)
            except jobs.JobError as problem:
                result = {'status': 'refused', 'reason': str(problem), 'run_id': job['run_id']}
            except Exception as problem:  # never the job's text in a reply or log
                print(f'job error {type(problem).__name__}', flush=True)
                result = {'status': 'failed', 'reason': 'runner_error', 'run_id': job['run_id']}
            self._send(200, result)
        finally:
            if registered:
                with lock:
                    running.pop(job['run_id'], None)
                    notebooks_in_use.discard(job['notebook'])
            slots.release()


def main():
    if not KEY:
        raise SystemExit('OMEGA_RUNNER_KEY is required')
    if not jobs.MODEL:
        raise SystemExit('OMEGA_MODEL is required')
    server = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
    server.daemon_threads = True
    print(f'Omega runner ready on {PORT} ({jobs.PROVIDER} {jobs.MODEL}, up to {MAX_JOBS} jobs) at {time.strftime("%H:%M:%S")}', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
