import json
from pathlib import Path
import subprocess
import sys

import pytest

from bqn_kernel.install import install, main


def test_module_installs_kernelspec_with_explicit_library(tmp_path):
    library = tmp_path / "libcbqn.so"
    library.touch()
    prefix = tmp_path / "jupyter"
    result = subprocess.run(
        [sys.executable, "-m", "bqn_kernel", "install", "--prefix", str(prefix),
         "--lib", str(library)],
        check=True, capture_output=True, text=True,
    )
    spec_path = Path(result.stdout.strip()) / "kernel.json"
    spec = json.loads(spec_path.read_text())
    assert spec["argv"] == [sys.executable, "-m", "bqn_kernel", "-f", "{connection_file}"]
    assert spec["env"] == {"BQN_KERNEL_CBQN_LIB": str(library.resolve())}
    assert spec["interrupt_mode"] == "message"


def test_user_install_and_environment_install(tmp_path, monkeypatch):
    monkeypatch.setenv("JUPYTER_DATA_DIR", str(tmp_path / "user"))
    main(["--user"])
    assert (tmp_path / "user/kernels/bqn/kernel.json").is_file()
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "environment"))
    main(["--sys-prefix"])
    assert (tmp_path / "environment/share/jupyter/kernels/bqn/kernel.json").is_file()


@pytest.mark.parametrize("arguments", [
    ["--user", "--sys-prefix"],
    ["--user", "--prefix", "/unused"],
    ["--lib", "/nonexistent/bqn-kernel-test-library"],
])
def test_invalid_install_arguments(arguments):
    with pytest.raises(SystemExit) as error:
        main(arguments)
    assert error.value.code == 2


def test_library_override_is_not_inherited_into_default_spec(tmp_path, monkeypatch):
    monkeypatch.setenv("BQN_KERNEL_CBQN_LIB", "/temporary/build/library")
    directory = install(prefix=tmp_path)
    spec = json.loads(Path(directory, "kernel.json").read_text())
    assert "env" not in spec
