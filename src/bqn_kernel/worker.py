"""Evaluate cells in one isolated, disposable native runtime."""

from array import array
import codecs
from contextlib import ExitStack
import ctypes
import fcntl
import json
import os
from queue import SimpleQueue
import select
import signal
import termios
from threading import Event, Lock, Thread

from .cbqn import CBQN

MAX_STREAM_BYTES = 128 * 1024


class OutputCapture:
    """Continuously drain native output; synchronize stream delivery at traces.

    Separate stdout/stderr pipes preserve each stream's order, not the exact
    order of writes across descriptors when both pipes become readable together.
    """

    def __init__(self):
        self._lock = Lock()
        self._stopped = Event()
        self._wake = os.pipe()
        self._readers = {}
        self.writers = {}
        for name in ("stdout", "stderr"):
            reader, writer = os.pipe()
            os.set_blocking(reader, False)
            self._readers[reader] = name
            self.writers[name] = writer
        self._active = False
        self._flush = ctypes.CDLL(None).fflush
        self._flush.argtypes = [ctypes.c_void_p]
        self._flush.restype = ctypes.c_int
        self._thread = Thread(target=self._receive, daemon=True)
        self._thread.start()

    def _receive(self):
        while not self._stopped.is_set():
            select.select([*self._readers, self._wake[0]], [], [])
            if self._stopped.is_set():
                return
            with self._lock:
                self._drain()

    def _drain(self):
        # Snapshot queue sizes so even a continuously writing child cannot hold
        # the lock forever or prevent a trace/end-of-cell barrier from finishing.
        for fd, name in self._readers.items():
            available = array("i", [0])
            fcntl.ioctl(fd, termios.FIONREAD, available, True)
            remaining = available[0]
            while remaining:
                data = os.read(fd, min(remaining, 65536))
                if not data:
                    break
                remaining -= len(data)
                if self._active:
                    self._record(name, data)

    def _append_text(self, name, text):
        if not text:
            return
        if (self._events and self._events[-1][0] == "stream"
                and self._events[-1][1]["name"] == name):
            self._events[-1][1]["text"] += text
        else:
            self._events.append(("stream", {"name": name, "text": text}))

    def _record(self, name, data):
        remaining = MAX_STREAM_BYTES - self._sizes[name]
        if remaining < 0:
            return
        kept = data[:remaining]
        truncated = len(data) > remaining
        self._sizes[name] += len(kept)
        self._append_text(name, self._decoders[name].decode(kept, final=truncated))
        if truncated:
            self._append_text(name, "\n[BQN output truncated]\n")
            self._sizes[name] = MAX_STREAM_BYTES + 1

    def begin(self):
        self._flush(None)
        with self._lock:
            self._drain()
            self._events = []
            self._sizes = dict.fromkeys(self.writers, 0)
            self._decoders = {
                name: codecs.getincrementaldecoder("utf-8")(errors="replace")
                for name in self.writers
            }
            self._active = True

    def trace(self, content):
        self._flush(None)
        with self._lock:
            self._drain()
            self._events.append(("display_data", content))

    def finish(self):
        self._flush(None)
        with self._lock:
            self._drain()
            for name in self.writers:
                if self._sizes[name] <= MAX_STREAM_BYTES:
                    self._append_text(name, self._decoders[name].decode(b"", final=True))
            self._active = False
            return self._events

    def close(self):
        self._stopped.set()
        os.write(self._wake[1], b"\0")
        self._thread.join()
        for fd in (*self._readers, *self.writers.values(), *self._wake):
            os.close(fd)


def main():
    with ExitStack() as stack:
        requests = stack.enter_context(os.fdopen(os.dup(0), "rb"))
        replies = stack.enter_context(os.fdopen(os.dup(1), "wb"))
        # Native •GetLine sees EOF and cannot consume requests from the parent.
        with open(os.devnull, "rb") as devnull:
            os.dup2(devnull.fileno(), 0)
        capture = OutputCapture()
        stack.callback(capture.close)
        os.dup2(capture.writers["stdout"], 1)
        os.dup2(capture.writers["stderr"], 2)

        def send(message):
            replies.write(json.dumps(message, allow_nan=False).encode() + b"\n")
            replies.flush()

        try:
            runtime = CBQN(trace_callback=capture.trace)
        except (OSError, AttributeError) as exc:
            send({"startup_error": str(exc)})
            return

        pending = SimpleQueue()

        def receive():
            for request in requests:
                pending.put(request)
            # EOF also arrives when the frontend force-kills the kernel.
            # A worker blocked inside CBQN must then stop, along with its children.
            if os.getpgrp() == os.getpid():
                os.killpg(os.getpgrp(), signal.SIGKILL)
            os._exit(0)

        Thread(target=receive, daemon=True).start()
        while True:
            request = pending.get()
            capture.begin()
            reply = runtime.evaluate(**json.loads(request))
            reply.pop("traces")
            reply["events"] = capture.finish()
            send(reply)


if __name__ == "__main__":
    main()
