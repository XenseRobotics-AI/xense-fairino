"""Build DXHand offline using the licensed Manus files from TsenseIV2C-main."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "third_party/tsensei_retarget"
LOCAL = ROOT / ".local/dxhand"
MANIFEST = Path(__file__).with_name("manus-runtime.json")


def copy_runtime(source, stage):
    """Verify the staged bytes. Link entries hash the literal link target."""
    entries = json.loads(MANIFEST.read_text())
    for name, entry in entries.items():
        src, dst = source / name, stage / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if "symlink" in entry:
            if not src.is_symlink() or os.readlink(src) != entry["symlink"]:
                raise ValueError(f"Manus symlink mismatch: {src}")
            dst.symlink_to(entry["symlink"])
            digest = hashlib.sha256(os.fsencode(os.readlink(dst))).hexdigest()
        else:
            if src.is_symlink() or not src.is_file():
                raise ValueError(f"Expected a regular Manus SDK file: {src}")
            shutil.copyfile(src, dst)
            with dst.open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
        if digest != entry["sha256"]:
            raise ValueError(f"Manus SHA-256 mismatch: {src}")
    print(f"Verified {len(entries)} Manus SDK files and symlinks from {source}", flush=True)


def setup(upstream):
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Run bash setup.sh dxhand with Python 3.12 installed")
    tmp = LOCAL / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, TMPDIR=str(tmp), PIP_CACHE_DIR=str(LOCAL / "pip-cache"),
               PYTHONDONTWRITEBYTECODE="1", PIP_DISABLE_PIP_VERSION_CHECK="1")

    def run(*args):
        subprocess.run(args, cwd=LOCAL, env=env, check=True)

    python = LOCAL / "env/bin/python"
    with (tmp / "setup.lock").open("a") as lock, tempfile.TemporaryDirectory(dir=tmp) as directory:
        fcntl.flock(lock, fcntl.LOCK_EX)
        work = Path(directory)
        sdk = work / "manussdk"
        copy_runtime(upstream / "vendor/manussdk", sdk)
        run(sys.executable, "-m", "venv", LOCAL / "env")
        run(python, "-m", "pip", "install", "numpy==2.4.4", "scipy==1.17.1",
            "daqp==0.8.7", "PyYAML==6.0.3", "ruckig==0.19.4", "pybind11==2.13.6")

        # A fresh build also replaces any SDK objects from the previous snapshot.
        build = work / "build"
        run("cmake", "-S", ROOT / "tools/dxhand", "-B", build, "-DCMAKE_BUILD_TYPE=Release",
            f"-DPython3_EXECUTABLE={python}", f"-DA32_NATIVE_OUTPUT={work}")
        run("cmake", "--build", build, "--parallel", "2")
        run("ctest", "--test-dir", build, "--output-on-failure")

        # Compile pinned binding sources against the verified headers and libraries.
        # Stage only the runtime layout needed by the extension's relative RPATH.
        bindings = sdk / "bindings/python"
        bindings.mkdir(parents=True)
        for name in ("CMakeLists.txt", "src", "tests"):
            (bindings / name).symlink_to(SOURCE / "vendor/manussdk/bindings/python" / name)
        shutil.copytree(SOURCE / "vendor/manussdk/license", sdk / "license")
        module_dir = sdk / "build/python"
        pybind_dir = subprocess.check_output([python, "-m", "pybind11", "--cmakedir"], text=True).strip()
        run("cmake", "-S", bindings, "-B", module_dir, "-DCMAKE_BUILD_TYPE=Release",
            "-DBUILD_TESTING=ON", f"-Dpybind11_DIR={pybind_dir}", f"-DPython_EXECUTABLE={python}")
        run("cmake", "--build", module_dir, "--parallel", "2")
        run("ctest", "--test-dir", module_dir, "--output-on-failure")
        run(python, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); import manus_glove; "
            "assert hasattr(manus_glove.ManusGlove, 'get_raw_skeleton_snapshot')", module_dir)
        # Publish the loadable extension without the CMake tree or source links.
        extension, = module_dir.glob("manus_glove*.so")
        extension.rename(work / extension.name)
        shutil.rmtree(sdk / "build")
        shutil.rmtree(sdk / "bindings")
        module_dir.mkdir(parents=True)
        (work / extension.name).rename(module_dir / extension.name)
        installed = LOCAL / "vendor/manussdk"
        installed.parent.mkdir(exist_ok=True)
        previous = work / "previous-sdk"
        if installed.exists():
            installed.rename(previous)
        try:
            sdk.rename(installed)
        except BaseException:
            if previous.exists():
                previous.rename(installed)
            raise
        (LOCAL / "lib").mkdir(exist_ok=True)
        (work / "liba32_native.so").replace(LOCAL / "lib/liba32_native.so")
    print("DXHand Python 3.12 / Manus 3.1.1 / A3 SDK 1.1.15 offline setup complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, default=SOURCE,
                        help="optional source of hash-checked Manus SDK files (default: pinned submodule)")
    setup(parser.parse_args().upstream.expanduser().resolve())
