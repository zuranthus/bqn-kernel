"""Jupyter transport for the CBQN session."""

import asyncio
import atexit

from ipykernel.kernelbase import Kernel

from .render import TABLE
from .session import Interrupted, Session, WorkerError


class BQNKernel(Kernel):
    implementation = "bqn-kernel"
    implementation_version = "0.1.0"
    language = "bqn"
    language_info = {
        "name": "bqn",
        "version": "",  # BQN has no independent language release number. Zed requires this key.
        "mimetype": "text/x-bqn",
        "file_extension": ".bqn",
    }
    banner = "BQN (CBQN)"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bqn = Session()
        atexit.register(self.bqn.reset, shutdown=True)

    def _send_interrupt_children(self):
        self.bqn.interrupt()

    async def execute_request(self, stream, ident, parent):
        # Mark the request before ipykernel broadcasts execute_input.
        self.bqn.begin_request()
        try:
            await super().execute_request(stream, ident, parent)
        finally:
            self.bqn.end_request()

    async def do_shutdown(self, restart):
        await asyncio.to_thread(self.bqn.reset, shutdown=True)
        return {"status": "ok", "restart": restart}

    def publish(self, msg_type, content):
        if msg_type in {"display_data", "execute_result"} and TABLE in content["data"]:
            self.send_response(self.iopub_socket, "display_data", {
                "data": {"text/plain": content["metadata"]["bqn"]["caption"]},
                "metadata": {},
            })
        self.send_response(self.iopub_socket, msg_type, content)

    @staticmethod
    def error(name, message):
        return {"ename": name, "evalue": message, "traceback": f"{name}: {message}".splitlines()}

    async def execute_bqn(self, code, silent):
        try:
            result = await asyncio.to_thread(self.bqn.evaluate, code, f"<cell {self.execution_count}>")
        except Interrupted as exc:
            return {"status": "error", **self.error("KeyboardInterrupt", str(exc))}
        except WorkerError as exc:
            return {"status": "error", **self.error("CBQNWorkerError", str(exc))}

        if not silent:
            for msg_type, content in result["events"]:
                self.publish(msg_type, content)
        if "error" in result:
            return {"status": "error", **self.error("BQNError", result["error"])}
        return {"status": "ok", "data": result["data"], "metadata": result["metadata"]}

    async def do_execute(self, code, silent, store_history=True,
                         user_expressions=None, allow_stdin=False):
        reply = {
            "status": "ok",
            "execution_count": self.execution_count,
            "payload": [],
            "user_expressions": {},
        }
        if code.strip() == "%reset":
            await asyncio.to_thread(self.bqn.reset)
        elif any(line.strip() and not line.lstrip().startswith("#") for line in code.splitlines()):
            outcome = await self.execute_bqn(code, silent)
            if outcome["status"] == "error":
                error = {key: value for key, value in outcome.items() if key != "status"}
                if not silent:
                    self.publish("error", error)
                return {**reply, **outcome}
            if not silent:
                self.publish("execute_result", {
                    "execution_count": self.execution_count,
                    "data": outcome["data"], "metadata": outcome["metadata"],
                })

        for name, expression in (user_expressions or {}).items():
            reply["user_expressions"][name] = await self.execute_bqn(expression, True)
        return reply

    def do_is_complete(self, code):
        # The editor supplies a selection. The CBQN C API has no completeness check.
        return {"status": "unknown"}
