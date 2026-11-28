"""Ephemeral Telegram activity for a foreground owner request only."""
import threading
import time


class TypingIndicator:
    def __init__(self, send, *, clock=time.monotonic, interval=4):
        self.send, self.clock, self.interval = send, clock, interval
        self.condition = threading.Condition()
        self.deadline = 0
        self.next_pulse = 0
        self.closed = False
        self.thread = None

    @property
    def active(self):
        with self.condition:
            return not self.closed and self.deadline > self.clock()

    def start(self, deadline):
        with self.condition:
            if self.closed:
                return
            now = self.clock()
            if self.deadline <= now:
                self.next_pulse = now
            self.deadline = min(deadline, now + 180)
            if self.deadline <= now:
                self.condition.notify_all()
                return
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name='telegram-typing', daemon=True)
                self.thread.start()
            self.condition.notify_all()

    def stop(self):
        # Synchronize with any in-flight pulse, so it cannot appear after the
        # real reply. The chat-action HTTP request has its own two-second cap.
        with self.condition:
            self.deadline = 0
            self.condition.notify_all()

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        if self.thread:
            self.thread.join(timeout=3)

    def _run(self):
        with self.condition:
            while not self.closed:
                remaining = self.deadline - self.clock()
                if remaining <= 0:
                    self.condition.wait()
                    continue
                delay = self.next_pulse - self.clock()
                if delay > 0:
                    self.condition.wait(timeout=min(delay, remaining))
                    continue
                try:
                    self.send()
                except Exception:
                    # A cosmetic failure must never prevent the actual answer.
                    pass
                self.next_pulse = self.clock() + self.interval
