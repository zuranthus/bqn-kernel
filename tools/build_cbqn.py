"""Build the pinned CBQN library and its redistributable notices and sources."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.request import urlopen


REVISION = "b4db324a99d6590d91b9b09bc36847f3254c1543"
BYTECODE_REVISION = "156b47caf895f6706811c5c34bbbbaf192b8018b"
BQN_REVISION = "64448624f9ccf05f34e0d015640079b5cab7dff9"
ROOT = Path(__file__).resolve().parents[1]


def run(*arguments, cwd=None):
    return subprocess.run(arguments, cwd=cwd, check=True, text=True, capture_output=False)


def git_output(source, *arguments):
    return subprocess.check_output(["git", "-C", str(source), *arguments]).decode().strip()


def copy_library(source, destination):
    with NamedTemporaryFile(prefix=".cbqn-", dir=destination.parent, delete=False) as temporary:
        staged = Path(temporary.name)
    try:
        shutil.copy2(source, staged)
        os.replace(staged, destination)
    finally:
        staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / ".build/CBQN")
    parser.add_argument("--output", type=Path, default=ROOT / ".build/native")
    parser.add_argument("--archive-dir", type=Path, default=ROOT / ".build/sources")
    args = parser.parse_args()
    if sys.platform not in {"darwin", "linux"}:
        parser.error("Native builds currently support macOS and Linux.")
    source = args.source.resolve()
    output = args.output.resolve()
    if not source.exists():
        source.parent.mkdir(parents=True, exist_ok=True)
        run("git", "clone", "--depth", "1", "--branch", "v0.12.0",
            "https://github.com/dzaima/CBQN.git", str(source))
    if git_output(source, "rev-parse", "HEAD") != REVISION:
        parser.error(f"{source} must be the pinned CBQN revision {REVISION}.")
    if git_output(source, "status", "--porcelain", "--untracked-files=no"):
        parser.error("CBQN has tracked modifications; use a clean pinned checkout.")
    run("git", "-C", str(source), "submodule", "update", "--init", "--recursive", "--depth", "1")
    bytecode = source / "build/bytecodeSubmodule"
    if git_output(bytecode, "rev-parse", "HEAD") != BYTECODE_REVISION:
        parser.error("CBQN bytecode does not match the pinned release.")
    make = shutil.which("gmake") or shutil.which("make")
    if make is None:
        parser.error("GNU Make is required.")
    names = subprocess.check_output(
        ["git", "-C", str(source), "ls-files", "--recurse-submodules", "-z"],
    ).decode().split("\0")
    tracked = [name for name in filter(None, names) if (source / name).is_file()]
    library = "libcbqn.dylib" if sys.platform == "darwin" else "libcbqn.so"
    output.mkdir(parents=True, exist_ok=True)
    # Never relink or overwrite an inode that another kernel may have loaded.
    with TemporaryDirectory(prefix="cbqn-build-", dir=source.parent) as directory:
        build = Path(directory)
        for name in tracked:
            destination = build / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / name, destination)
        (build / "build/bytecodeSubmodule").rename(build / "build/bytecodeLocal")
        run(make, "-C", str(build), "shared-o3", "REPLXX=0", "FFI=0", "singeli=0",
            "version=0.12.0", "notui=1")
        if sys.platform == "darwin":
            run("codesign", "--verify", "--strict", str(build / library))
        copy_library(build / library, output / library)
    notices = output / "licenses"
    notices.mkdir(exist_ok=True)
    for name in ("LICENSE-MPL2", "LICENSE-MIT-sort", "LICENSE-Boost"):
        shutil.copy2(source / "licenses" / name, notices / name)
    with urlopen(f"https://raw.githubusercontent.com/mlochbaum/BQN/{BQN_REVISION}/LICENSE",
                 timeout=60) as response:
        (notices / "LICENSE-BQN-ISC").write_bytes(response.read())
    shutil.copy2(ROOT / "THIRD_PARTY_NOTICES", notices / "THIRD_PARTY_NOTICES")
    if source_url := os.environ.get("BQN_KERNEL_SOURCE_URL"):
        with (notices / "THIRD_PARTY_NOTICES").open("a") as notice:
            notice.write(f"\nThis build's corresponding source archive: {source_url}\n")
    provenance = {
        "cbqn": REVISION,
        "bytecode": BYTECODE_REVISION,
        "bqn": BQN_REVISION,
        "options": ["shared-o3", "REPLXX=0", "FFI=0", "singeli=0", "version=0.12.0", "notui=1"],
        "library_sha256": hashlib.sha256((output / library).read_bytes()).hexdigest(),
    }
    (notices / "build.json").write_text(json.dumps(provenance, indent=2) + "\n")
    archives = args.archive_dir.resolve()
    archives.mkdir(parents=True, exist_ok=True)
    archive_path = archives / "cbqn-0.12.0-sources.tar.gz"
    with tarfile.open(archive_path, "w:gz") as archive:
        for name in tracked:
            archive.add(source / name, arcname=f"CBQN/{name}", recursive=False)
        archive.add(notices, arcname="distribution-notices")
    print(f"Native payload: {output}")
    print(f"Matching sources: {archive_path}")
    print(f"Bundle with: BQN_KERNEL_NATIVE_DIR={output} python -m build --wheel")


if __name__ == "__main__":
    main()
