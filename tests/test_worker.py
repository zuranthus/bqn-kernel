import os

import pytest

from bqn_kernel import worker


@pytest.fixture
def capture():
    capture = worker.OutputCapture()
    try:
        yield capture
    finally:
        capture.close()


def test_capture_decodes_utf8_across_drain_boundaries(capture):
    capture.begin()
    os.write(capture.writers["stdout"], b"\xce")
    capture.trace({"data": {"text/plain": "between"}})
    os.write(capture.writers["stdout"], b"\xbb")
    assert capture.finish() == [
        ("display_data", {"data": {"text/plain": "between"}}),
        ("stream", {"name": "stdout", "text": "λ"}),
    ]


def test_capture_handles_truncation_inside_utf8_and_resets(capture, monkeypatch):
    monkeypatch.setattr(worker, "MAX_STREAM_BYTES", 3)
    capture.begin()
    os.write(capture.writers["stdout"], "abλ".encode())
    assert capture.finish() == [
        ("stream", {"name": "stdout", "text": "ab�\n[BQN output truncated]\n"}),
    ]

    capture.begin()
    os.write(capture.writers["stdout"], b"ok")
    assert capture.finish() == [("stream", {"name": "stdout", "text": "ok"})]
