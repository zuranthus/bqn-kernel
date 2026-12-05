from unittest.mock import Mock, call

import pytest

from bqn_kernel import cbqn


@pytest.mark.parametrize("source", ["configured", "bundled"])
@pytest.mark.parametrize("fails", [False, True])
def test_library_preferred_paths_do_not_fall_back(monkeypatch, tmp_path, source, fails):
    monkeypatch.delenv("BQN_KERNEL_CBQN_LIB", raising=False)
    monkeypatch.setattr(cbqn, "__file__", str(tmp_path / "cbqn.py"))
    filename = "libcbqn.dylib" if cbqn.sys.platform == "darwin" else "libcbqn.so"
    bundled = tmp_path / "_native" / filename
    configured = tmp_path / "configured" / filename
    monkeypatch.setattr(cbqn.Path, "is_file", lambda self: self == bundled)
    if source == "configured":
        monkeypatch.setenv("BQN_KERNEL_CBQN_LIB", str(configured))
    expected = configured if source == "configured" else bundled
    load = Mock(side_effect=OSError("cannot load") if fails else None)
    discover = Mock()
    monkeypatch.setattr(cbqn.C, "CDLL", load)
    monkeypatch.setattr(cbqn, "find_library", discover)

    if fails:
        with pytest.raises(OSError, match="cannot load"):
            cbqn.library()
    else:
        assert cbqn.library() is load.return_value
    load.assert_called_once_with(str(expected))
    discover.assert_not_called()


def test_library_retains_system_fallback(monkeypatch):
    monkeypatch.delenv("BQN_KERNEL_CBQN_LIB", raising=False)
    monkeypatch.setattr(cbqn.Path, "is_file", lambda self: False)
    monkeypatch.setattr(cbqn, "find_library", Mock(return_value="discovered"))
    result = object()
    load = Mock(side_effect=[OSError("not found"), result])
    monkeypatch.setattr(cbqn.C, "CDLL", load)

    assert cbqn.library() is result
    filename = "libcbqn.dylib" if cbqn.sys.platform == "darwin" else "libcbqn.so"
    assert load.call_args_list == [call("discovered"), call(filename)]


def test_missing_library_explains_installation_choices(monkeypatch):
    monkeypatch.delenv("BQN_KERNEL_CBQN_LIB", raising=False)
    monkeypatch.setattr(cbqn.Path, "is_file", lambda self: False)
    monkeypatch.setattr(cbqn, "find_library", Mock(return_value=None))
    monkeypatch.setattr(cbqn.C, "CDLL", Mock(side_effect=OSError("not found")))

    with pytest.raises(OSError, match="Install a platform wheel or set BQN_KERNEL_CBQN_LIB"):
        cbqn.library()
