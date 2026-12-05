from pathlib import Path
import sys

from conftest import execute, finish, outputs, plain, wait_message

from bqn_kernel.worker import MAX_STREAM_BYTES


def test_zed_kernelspec_and_multiline_state(running_kernel):
    manager, client, workdir = running_kernel
    spec = manager.kernel_spec
    assert spec.language.casefold() == "BQN".casefold()
    assert spec.interrupt_mode == "message"
    assert spec.argv == [sys.executable, "-m", "bqn_kernel", "-f", "{connection_file}"]
    if "BQN_KERNEL_CBQN_LIB" in spec.env:
        assert Path(spec.env["BQN_KERNEL_CBQN_LIB"]).is_absolute()
    info = wait_message(
        client.get_shell_msg, client.kernel_info(), lambda m: m["msg_type"] == "kernel_info_reply",
    )["content"]["language_info"]
    assert info["file_extension"] == ".bqn"
    assert isinstance(info["version"], str)  # Required by Zed's Jupyter decoder.

    (workdir / "example.txt").write_text("BQN!", encoding="utf-8")
    reply, messages = execute(client, 'n ← 4\nF ← {n+𝕩}\nF 3')
    assert reply["status"] == "ok"
    assert plain(messages) == "7"
    assert plain(execute(client, "n ← 8\nF 3")[1]) == "11"
    assert plain(execute(client, '•file.Chars "example.txt"')[1]) == '"BQN!"'


def test_stream_errors_and_reset(running_kernel):
    _, client, _ = running_kernel
    execute(client, "x ← 41")
    reply, messages = execute(client, '•Out "λ" ⋄ !0')
    assert outputs(messages, "stream") == [{"name": "stdout", "text": "λ\n"}]
    assert reply["status"] == "error"
    assert outputs(messages, "error")[0]["evalue"] == "Assertion error"
    assert plain(execute(client, "x + 1")[1]) == "42"
    reply, _ = execute(client, "%reset")
    assert reply["status"] == "ok"
    reply, messages = execute(client, "x")
    assert "Undefined identifier" in reply["evalue"]
    assert outputs(messages, "error")


def test_message_interrupt_and_recovery(running_kernel):
    manager, client, _ = running_kernel
    execute(client, "x ← 41")
    request = client.execute("{𝕩+1} •_while_ {1⊣𝕩} 0")
    wait_message(client.get_iopub_msg, request, lambda m: m["msg_type"] == "execute_input")
    manager.interrupt_kernel()
    reply, messages = finish(client, request)
    assert reply["ename"] == "KeyboardInterrupt"
    assert outputs(messages, "error")[0]["ename"] == "KeyboardInterrupt"
    assert execute(client, "x")[0]["status"] == "error"
    assert plain(execute(client, "6×7")[1]) == "42"


def test_matrix_preview_and_escaped_notebook_output(running_kernel):
    _, client, _ = running_kernel
    reply, messages = execute(client, '2‿3⥊"<&>abc"')
    assert reply["status"] == "ok"
    result = outputs(messages, "execute_result")[0]
    assert result["metadata"]["bqn"]["shape"] == [2, 3]
    data = result["data"]
    table = data["application/vnd.dataresource+json"]
    headers = [field["name"] for field in table["schema"]["fields"]]
    assert headers == ["Row", "0", "1", "2"]
    assert outputs(messages, "display_data") == [{
        "data": {"text/plain": "Shape 2 × 3"}, "metadata": {},
    }]
    payloads = [message["msg_type"] for message in messages if message["msg_type"] != "status"]
    assert payloads == ["execute_input", "display_data", "execute_result"]
    assert [table["data"][0][key] for key in headers] == ["0", "'<'", "'&'", "'>'"]
    assert "&lt;" in data["text/html"]
    assert "&amp;" in data["text/html"]
    assert "<&>" in data["text/plain"]


def test_lists_use_bounded_text_without_tables_or_captions(running_kernel):
    _, client, _ = running_kernel
    for code, shape in [
        ('⟨1, 2, 3⟩', [3]),
        ('⟨⟨1, 2⟩, ⟨3, 4⟩⟩', [2]),
        ('↕2000', [2000]),
    ]:
        reply, messages = execute(client, code)
        assert reply["status"] == "ok"
        result = outputs(messages, "execute_result")[0]
        assert result["metadata"]["bqn"] == {"shape": shape}
        assert set(result["data"]) == {"text/plain"}
        assert len(result["data"]["text/plain"]) < 200
        assert not outputs(messages, "display_data")


def test_large_arrays_and_higher_rank_previews_are_bounded(running_kernel):
    _, client, _ = running_kernel
    _, messages = execute(client, "100‿30⥊↕3000")
    result = outputs(messages, "execute_result")[0]
    table = result["data"]["application/vnd.dataresource+json"]
    assert result["metadata"]["bqn"]["shape"] == [100, 30]
    assert len(table["data"]) == 20
    assert len(table["schema"]["fields"]) == 13
    assert table["data"][-1]["11"] == "581"
    assert "first 20 of 100 rows, 12 of 30 columns" in result["data"]["text/plain"]
    assert outputs(messages, "display_data")[0]["data"]["text/plain"] == (
        "Shape 100 × 30 · first 20 of 100 rows, 12 of 30 columns"
    )

    _, messages = execute(client, "2‿2‿3⥊↕12")
    result = outputs(messages, "execute_result")[0]
    assert result["metadata"]["bqn"]["shape"] == [2, 2, 3]
    table = result["data"]["application/vnd.dataresource+json"]
    assert len(table["data"]) == 2
    assert table["data"][1]["2"] == "5"
    assert table["schema"]["fields"][0]["name"] == "Row"
    assert outputs(messages, "display_data")[0]["data"]["text/plain"] == (
        "Shape 2 × 2 × 3 · leading indices 0"
    )

    for code, shape in [('2000⥊"λ"', [2000]), ('0‿3⥊0', [0, 3]), ('<1', [])]:
        _, messages = execute(client, code)
        result = outputs(messages, "execute_result")[0]
        assert result["metadata"]["bqn"]["shape"] == shape
        assert set(result["data"]) == {"text/plain"}
        assert len(result["data"]["text/plain"]) < 200
        assert not outputs(messages, "display_data")


def test_trace_returns_the_value_and_reports_before_errors(running_kernel):
    _, client, _ = running_kernel
    reply, messages = execute(client, '+´ "incremented" •Trace 1+↕3')
    assert reply["status"] == "ok"
    assert plain(messages) == "6"
    trace, = outputs(messages, "display_data")
    assert trace["data"]["text/plain"] == "incremented\n⟨ 1 2 3 ⟩"
    assert trace["metadata"]["bqn"] == {"shape": [3]}
    assert set(trace["data"]) == {"text/plain"}

    reply, messages = execute(client, '"outer" •Trace 10 + "inner" •Trace 2 ⋄ !0')
    assert reply["ename"] == "BQNError"
    payloads = [message["msg_type"] for message in messages if message["msg_type"] != "status"]
    assert payloads == ["execute_input", "display_data", "display_data", "error"]
    assert [trace["data"]["text/plain"] for trace in outputs(messages, "display_data")] == [
        "inner\n2", "outer\n12",
    ]


def test_many_traces_and_silent_requests(running_kernel):
    _, client, _ = running_kernel
    _, messages = execute(client, "•Trace¨↕50")
    traces = outputs(messages, "display_data")
    assert len(traces) == 33
    assert traces[-1]["data"]["text/plain"] == "[Further trace output omitted]"

    reply, messages = execute(
        client, '•Out "hidden" ⋄ •Trace x←41 ⋄ •Trace 2‿3⥊↕6', silent=True,
        user_expressions={"ok": 'x+1', "fail": '!0', "array": '2‿3⥊↕6'},
    )
    assert reply["status"] == "ok"
    assert reply["user_expressions"]["ok"]["data"]["text/plain"] == "42"
    assert reply["user_expressions"]["fail"]["ename"] == "BQNError"
    assert {message["msg_type"] for message in messages} == {"status"}


def test_streams_preserve_trace_boundaries_before_errors(running_kernel):
    _, client, _ = running_kernel
    reply, messages = execute(
        client,
        '•Out "before" ⋄ •Trace 1 ⋄ •term.ErrRaw "err" ⋄ '
        '•Trace 2 ⋄ •Out "after" ⋄ !0',
    )
    assert reply["ename"] == "BQNError"
    observed = []
    for message in messages:
        content = message["content"]
        if message["msg_type"] == "stream":
            observed.append((content["name"], content["text"]))
        elif message["msg_type"] == "display_data":
            observed.append(("trace", content["data"]["text/plain"]))
    assert observed == [
        ("stdout", "before\n"), ("trace", "Trace\n1"), ("stderr", "err"),
        ("trace", "Trace\n2"), ("stdout", "after\n"),
    ]


def test_large_streams_are_drained_truncated_and_reset(running_kernel):
    _, client, _ = running_kernel
    reply, messages = execute(
        client,
        '•Out 1048576⥊"λ" ⋄ •term.ErrRaw 1048576⥊"y" ⋄ '
        '•Trace 7 ⋄ •Out "discarded" ⋄ 0',
    )
    assert reply["status"] == "ok"
    streams = outputs(messages, "stream")
    for name, prefix in (("stdout", "λ" * (MAX_STREAM_BYTES // 2)),
                         ("stderr", "y" * MAX_STREAM_BYTES)):
        text = "".join(stream["text"] for stream in streams if stream["name"] == name)
        assert text == prefix + "\n[BQN output truncated]\n"
    assert outputs(messages, "display_data")[0]["data"]["text/plain"] == "Trace\n7"
    assert plain(messages) == "0"

    reply, messages = execute(client, '•Out "fresh" ⋄ 42')
    assert reply["status"] == "ok"
    assert outputs(messages, "stream") == [{"name": "stdout", "text": "fresh\n"}]
    assert plain(messages) == "42"


def test_compile_error_source_and_worker_restart(running_kernel):
    manager, client, _ = running_kernel
    execute(client, "x ← 41")
    reply, messages = execute(client, "x\nunbound")
    assert reply["ename"] == "BQNError"
    error = outputs(messages, "error")[0]
    assert error["evalue"] == reply["evalue"]
    assert any("<cell 2>:2:" in line for line in error["traceback"])
    assert "unbound" in error["evalue"]

    reply, _ = execute(client, "•Exit 0")
    assert reply["ename"] == "CBQNWorkerError"
    assert plain(execute(client, "x ← 2")[1]) == "2"
    manager.restart_kernel(now=False)
    client.wait_for_ready(timeout=10)
    assert execute(client, "x")[0]["ename"] == "BQNError"
    assert plain(execute(client, "6×7")[1]) == "42"
