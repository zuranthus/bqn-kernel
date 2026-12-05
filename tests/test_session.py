import signal
import subprocess
from unittest.mock import Mock, call, patch

import pytest

from bqn_kernel.session import Session


@pytest.mark.parametrize("retry_result", [None, ProcessLookupError()])
def test_kill_reaps_exited_worker_and_retries_group(retry_result):
    process = Mock(pid=1234)
    with patch("bqn_kernel.session.os.killpg", side_effect=[PermissionError(), retry_result]) as kill:
        Session._kill(process)

    process.wait.assert_called_once_with(timeout=1)
    assert kill.call_args_list == [call(1234, signal.SIGKILL)] * 2


def test_kill_reports_permission_error_for_running_worker():
    process = Mock(pid=1234)
    process.wait.side_effect = subprocess.TimeoutExpired("worker", 1)
    with patch("bqn_kernel.session.os.killpg", side_effect=PermissionError()) as kill:
        with pytest.raises(PermissionError):
            Session._kill(process)

    kill.assert_called_once_with(1234, signal.SIGKILL)
