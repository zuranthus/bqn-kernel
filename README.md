# bqn-kernel

> [!WARNING]
> This project is entirely vibe-coded. I built it for personal use with Zed.
> Use at your own risk.

A Jupyter kernel for BQN, backed by CBQN. Works in Jupyter and the
[Zed REPL](https://zed.dev/docs/repl).

macOS 11+ and Linux (glibc 2.28+), x86_64 and arm64; Python 3.10+. Tested only
on Apple Silicon macOS.

## Install

Requires Git, GNU Make, and a C compiler. From the project directory:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python tools/build_cbqn.py
.venv/bin/python -m bqn_kernel install --lib .build/native/libcbqn.*
```

Options: `--user` (default), `--sys-prefix`, `--prefix DIR`. Re-run the last
command if the directory moves.

## Features

- Definitions persist across runs. `%reset` or an interrupt clears them.
- Matrices render as tables (up to 20 × 12); other values as BQN text.
- `"label" •Trace x` displays `x` and returns it.
- Output appears when execution finishes. Stdin, completion, and debugging are
  not supported.

## Development

```sh
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/ruff check .
.venv/bin/python -m pytest -q -x
```

To release, update the version in `pyproject.toml` and
`src/bqn_kernel/kernel.py`, then publish a GitHub release tagged `v<version>`.

## License

MIT. Bundled CBQN components are listed in
[THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES).
