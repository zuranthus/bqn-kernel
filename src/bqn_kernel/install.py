"""Register a BQN kernelspec with Jupyter and Zed."""

import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from jupyter_client.kernelspec import KernelSpecManager


def install(*, prefix=None, library=None, user=None):
    if user is None:
        user = prefix is None
    if user and prefix is not None:
        raise ValueError("Choose either a user installation or a prefix, not both.")
    spec = {
        "argv": [sys.executable, "-m", "bqn_kernel", "-f", "{connection_file}"],
        "display_name": "BQN (CBQN)",
        "language": "bqn",
        "interrupt_mode": "message",
    }
    if library is not None:
        spec["env"] = {"BQN_KERNEL_CBQN_LIB": str(library)}
    with TemporaryDirectory() as directory:
        Path(directory, "kernel.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
        return KernelSpecManager().install_kernel_spec(
            directory, kernel_name="bqn", user=user, prefix=prefix,
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--user", action="store_true", help="Install for this user (default)")
    destination.add_argument("--sys-prefix", action="store_true", help="Install in this Python environment")
    destination.add_argument("--prefix", type=Path, help="Install under PREFIX/share/jupyter/kernels")
    parser.add_argument("--lib", type=Path, help="Absolute or relative path to the CBQN shared library")
    args = parser.parse_args(argv)
    library = args.lib.expanduser().resolve() if args.lib is not None else None
    if library is not None and not library.is_file():
        parser.error(f"CBQN shared library does not exist: {library}")
    prefix = Path(sys.prefix) if args.sys_prefix else args.prefix
    print(install(prefix=prefix, library=library))


if __name__ == "__main__":
    main()
