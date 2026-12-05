"""Optional native payload; ordinary source builds use an external CBQN library."""

import os
from pathlib import Path
import shutil
import sys

from setuptools import Distribution, setup
from setuptools.command.build_py import build_py
from wheel.bdist_wheel import bdist_wheel


def native_directory():
    configured = os.environ.get("BQN_KERNEL_NATIVE_DIR")
    return Path(configured).resolve() if configured else None


class BuildPy(build_py):
    def run(self):
        if native_directory() is not None:
            self.distribution.metadata.license_expression = "MIT AND MPL-2.0 AND ISC AND BSL-1.0"
        super().run()
        native = native_directory()
        destination = Path(self.build_lib, "bqn_kernel", "_native")
        if destination.exists():
            shutil.rmtree(destination)
        if native is not None:
            library = "libcbqn.dylib" if sys.platform == "darwin" else "libcbqn.so"
            if not (native / library).is_file() or not (native / "licenses").is_dir():
                raise RuntimeError(f"{native} must contain {library} and its licenses directory")
            shutil.copytree(native, destination)


class BdistWheel(bdist_wheel):
    def finalize_options(self):
        super().finalize_options()
        if native_directory() is not None:
            self.root_is_pure = False

    def get_tag(self):
        python, abi, platform = super().get_tag()
        if native_directory() is not None:
            return "py3", "none", platform
        return python, abi, platform


class NativeDistribution(Distribution):
    def has_ext_modules(self):
        return native_directory() is not None


setup(
    distclass=NativeDistribution,
    cmdclass={"build_py": BuildPy, "bdist_wheel": BdistWheel},
)
