import os
from pathlib import Path
from queue import Empty
from time import monotonic

from jupyter_client import KernelManager
from jupyter_client.kernelspec import KernelSpecManager
import pytest

import bqn_kernel
from bqn_kernel.install import install

ROOT = Path(__file__).resolve().parents[1]

# Source-tree runs use the library from tools/build_cbqn.py; installed wheels use their own.
if "BQN_KERNEL_CBQN_LIB" not in os.environ and ROOT / "src" in Path(bqn_kernel.__file__).parents:
    built = next((ROOT / ".build/native").glob("libcbqn.*"), None)
    if built is not None:
        os.environ["BQN_KERNEL_CBQN_LIB"] = str(built)


@pytest.fixture
def running_kernel(tmp_path):
    configured = os.environ.get("BQN_KERNEL_CBQN_LIB")
    library = Path(configured).expanduser().resolve() if configured else None
    kernelspec = Path(install(prefix=tmp_path, library=library))
    manager = KernelManager(
        kernel_name="bqn",
        kernel_spec_manager=KernelSpecManager(kernel_dirs=[str(kernelspec.parent)]),
        ip="127.0.0.1",
        connection_file=str(tmp_path / "connection.json"),
    )
    manager.start_kernel(cwd=str(tmp_path))
    client = manager.blocking_client()
    client.start_channels()
    try:
        client.wait_for_ready(timeout=10)
        yield manager, client, tmp_path
    finally:
        client.stop_channels()
        manager.shutdown_kernel(now=not manager.is_alive())


def wait_message(get_message, parent, predicate, timeout=10):
    deadline = monotonic() + timeout
    while (remaining := deadline - monotonic()) > 0:
        try:
            msg = get_message(timeout=remaining)
        except Empty:
            break
        if msg["parent_header"].get("msg_id") == parent and predicate(msg):
            return msg
    raise AssertionError(f"Timed out waiting for messages for {parent}")


def finish(client, request):
    messages = []

    def collect(message):
        messages.append(message)
        return message["msg_type"] == "status" and message["content"]["execution_state"] == "idle"

    wait_message(client.get_iopub_msg, request, collect)
    reply = wait_message(client.get_shell_msg, request, lambda m: m["msg_type"] == "execute_reply")
    return reply["content"], messages


def execute(client, code, **kwargs):
    return finish(client, client.execute(code, **kwargs))


def outputs(messages, msg_type):
    return [message["content"] for message in messages if message["msg_type"] == msg_type]


def plain(messages):
    return outputs(messages, "execute_result")[0]["data"]["text/plain"]
