"""Fair, process-wide admission for Hy-MT3. The loopback channel carries no PDF text."""
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Callable
import logging
import os
import secrets
import socket
import socketserver
import threading
import time

log = logging.getLogger("zotero_pdf2zh.hymt")


@dataclass
class _Job:
    workers: int
    qps: int
    automatic: bool
    cancelled: Callable[[], bool]
    waiting: deque = field(default_factory=deque)
    active: int = 0
    next_request: float = 0

    def cap(self, limit):
        return min(self.workers, limit) if self.automatic else self.workers


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        try:
            token = self.rfile.readline(64).strip().decode("ascii")
            with self.server.admit(token):
                self.connection.sendall(b"+")
                # A killed PDF subprocess releases its slot via EOF.
                self.connection.settimeout(1260)
                result = self.rfile.readline(16)
                if result.strip().isdigit():
                    self.server.complete(int(result))
        except (OSError, ValueError, InterruptedError):
            return


class Scheduler(socketserver.ThreadingTCPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, slots):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.cv = threading.Condition()
        self.jobs = {}
        self.aborted = False
        self.turns = deque()
        self.slots = slots
        self.limit = min(2, slots)
        self.pressure = slots
        self.active = self.peak = 0
        self.next_request = 0
        self.rate = 0
        self.previous = None
        self.ceiling = slots
        self.reset_window()
        self.thread = threading.Thread(target=self.serve_forever, args=(.05,), daemon=True)
        self.thread.start()

    def reset_window(self):
        self.started = None
        self.chars = self.count = 0

    def register(self, workers, qps, automatic, cancelled):
        token = secrets.token_hex(20)
        with self.cv:
            if self.aborted:
                raise InterruptedError("Hy-MT3 queue closed")
            if not self.jobs:
                self.previous, self.rate, self.peak = None, 0, 0
                self.limit, self.ceiling = min(2, self.slots), self.slots
            self.jobs[token] = _Job(workers, max(1, qps), automatic, cancelled)
            self.reset_window()
            self.cv.notify_all()
        return {"ZOTERO_HY_QUEUE": str(self.server_address[1]), "ZOTERO_HY_TICKET": token}

    def remove(self, token):
        with self.cv:
            self.jobs.pop(token, None)
            if token in self.turns:
                self.turns.remove(token)
            self.reset_window()
            self.cv.notify_all()

    def budget(self):
        if self.aborted or not self.jobs:
            return 0
        # Shared limits never add. Check each document separately at admission.
        requested = max(job.cap(self.limit) for job in self.jobs.values())
        return min(self.slots, requested, self.pressure)

    def _next_turn(self, now):
        # Keep a throttled job's position without blocking other documents.
        for token in self.turns:
            job = self.jobs[token]
            if job.active < job.cap(self.limit) and now >= job.next_request:
                return token
        return None

    @contextmanager
    def admit(self, token):
        ticket = object()
        with self.cv:
            if self.aborted or token not in self.jobs:
                raise InterruptedError()
            job = self.jobs[token]
            waiting = job.waiting
            if not waiting:
                self.turns.append(token)
            waiting.append(ticket)
            try:
                while True:
                    if self.aborted or token not in self.jobs or job.cancelled():
                        raise InterruptedError()
                    now = time.monotonic()
                    ready = max(self.next_request, job.next_request)
                    if (waiting[0] is ticket and now >= ready and self.active < self.budget()
                            and self._next_turn(now) == token):
                        self.turns.remove(token)
                        waiting.popleft()
                        if waiting:
                            self.turns.append(token)
                        self.active += 1
                        job.active += 1
                        job.next_request = now + 1 / job.qps
                        self.peak = max(self.peak, self.active)
                        self.next_request = now + 1 / max(j.qps for j in self.jobs.values())
                        if self.active >= self.budget() and self.started is None:
                            self.started = now
                        self.cv.notify_all()
                        break
                    self.cv.wait(min(.25, ready - now) if ready > now else .25)
            except BaseException:
                waiting.remove(ticket)
                if not waiting and token in self.turns:
                    self.turns.remove(token)
                self.cv.notify_all()
                raise
        try:
            yield
        finally:
            with self.cv:
                self.active -= 1
                job.active -= 1
                self.cv.notify_all()

    def complete(self, chars):
        with self.cv:
            if not self.started or not self.jobs:
                return
            self.chars += chars
            self.count += 1
            elapsed = time.monotonic() - self.started
            if self.count < max(4, self.budget()) or elapsed < 5:
                return
            self.rate = round(self.chars / elapsed, 1)
            if (self.pressure == self.slots and all(job.automatic for job in self.jobs.values())
                    and self.budget() == self.limit):
                if self.previous and self.rate < self.previous * .9:
                    self.limit = max(1, self.limit - 1)
                    self.ceiling = self.limit
                elif self.turns or self.active >= self.limit:
                    self.limit = min(self.limit + 1, self.ceiling)
                self.previous = self.rate
            log.info("Hy-MT3 · %.1f chars/s · concurrent=%d/%d · jobs=%d", self.rate, self.budget(), self.slots, len(self.jobs))
            self.reset_window()

    def restrict(self, limit):
        with self.cv:
            if self.pressure != limit:
                log.info("Hy-MT3 · resource limit=%d/%d", limit, self.slots)
                self.pressure = limit
                self.reset_window()
                self.cv.notify_all()

    def status(self):
        with self.cv:
            return dict(slots=self.slots, limit=self.budget(), active=self.active, peak=self.peak,
                        queued=sum(len(j.waiting) for j in self.jobs.values()), jobs=len(self.jobs),
                        charsPerSecond=self.rate)

    def abort(self):
        # The process is gone. Wake waiters now, before session teardown,
        # which itself waits for the engine subprocess to finish.
        with self.cv:
            self.aborted = True
            self.cv.notify_all()

    def close(self):
        self.abort()
        self.shutdown()
        self.server_close()


@contextmanager
def slot(chars):
    port = os.getenv("ZOTERO_HY_QUEUE")
    if not port:
        yield
        return
    with socket.create_connection(("127.0.0.1", int(port)), timeout=5) as client:
        client.sendall(os.environ["ZOTERO_HY_TICKET"].encode("ascii") + b"\n")
        client.settimeout(1200)
        if client.recv(1) != b"+":
            raise InterruptedError("Hy-MT3 queue closed")
        yield
        try:
            client.sendall(str(chars).encode("ascii") + b"\n")
        except OSError:
            pass  # Never discard completed translations over a metrics sample.
