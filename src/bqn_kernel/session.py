"""Parent-side lifecycle for a kernel's CBQN worker."""

import json
import os
import signal
import subprocess
import sys
from threading import Lock


class WorkerError(Exception):
    pass


class Interrupted(WorkerError):
    pass


class Session:
    def __init__(self):
        self._lock = Lock()
        self._process = None
        self._active = False
        self._request = False
        self._interrupted = False
        self._closed = False

    def begin_request(self):
        with self._lock:
            self._request = True
            self._interrupted = False

    def end_request(self):
        with self._lock:
            self._request = False

    def evaluate(self, code, name):
        with self._lock:
            if self._closed:
                raise WorkerError("The kernel is shutting down.")
            if self._interrupted:
                self._discard()
                raise Interrupted("Execution interrupted. The BQN session was reset.")
            if self._process is None:
                try:
                    self._process = subprocess.Popen(
                        [sys.executable, "-m", "bqn_kernel.worker"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        start_new_session=True,
                    )
                except OSError as exc:
                    raise WorkerError(f"Could not launch CBQN: {exc}") from exc
            process = self._process
            self._active = True

        line = b""
        try:
            process.stdin.write(json.dumps({"code": code, "name": name}).encode() + b"\n")
            process.stdin.flush()
            line = process.stdout.readline()
        except OSError:
            line = b""
        finally:
            with self._lock:
                interrupted = self._interrupted
                self._active = False
                if interrupted or not line:
                    self._discard()

        if interrupted:
            raise Interrupted("Execution interrupted. The BQN session was reset.")
        if not line:
            raise WorkerError("CBQN exited during execution. The BQN session was reset.")
        reply = json.loads(line)
        if "startup_error" in reply:
            self.reset()
            raise WorkerError(reply["startup_error"])
        return reply

    def interrupt(self):
        with self._lock:
            if self._request:
                self._interrupted = True
                if self._active:
                    self._kill(self._process)

    @staticmethod
    def _kill(process):
        # The worker is its own group, so children of •SH can be stopped too.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError as exc:
            # macOS can reject a group kill while its leader is still exiting.
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                raise exc from None
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def _discard(self):
        process = self._process
        self._process = None
        if process is not None:
            self._kill(process)
            process.wait()
            try:
                process.stdin.close()
            except BrokenPipeError:
                pass
            process.stdout.close()

    def reset(self, *, shutdown=False):
        with self._lock:
            self._closed |= shutdown
            if self._active:
                # The thread reading the reply owns its pipes until it unwinds.
                self._interrupted = True
                self._kill(self._process)
            else:
                self._discard()
