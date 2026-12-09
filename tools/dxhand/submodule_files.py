"""Protect local work before checkout and verify Manus LFS payloads after pull."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys


def git(repo, *args):
    return subprocess.check_output(["git", "--no-optional-locks", "-C", repo, *args])


def tree(repo, ref):
    entries = {}
    for entry in git(repo, "ls-tree", "-rz", ref).split(b"\0"):
        if entry:
            info, name = entry.split(b"\t", 1)
            entries[Path(os.fsdecode(name))] = info
    return entries


def sdk_objects(repo, ref):
    rows = git(repo, "lfs", "ls-files", "--long", "--include=vendor/manussdk/**", "--exclude=", ref)
    objects = {}
    for row in rows.splitlines():
        oid, _, name = row.split(b" ", 2)
        objects[Path(os.fsdecode(name))] = oid.decode("ascii")
    return objects


def check_payloads(module, ref, objects, *, allow_pointers):
    for name, oid in objects.items():
        path = module / name
        if path.resolve() != path or not path.is_file():
            raise SystemExit(f"DXHand SDK file missing or replaced: {name}")
        with path.open("rb") as stream:
            if allow_pointers and path.stat().st_size < 1024:
                # A clean pointer is expected after a skipped or interrupted download.
                if stream.read() == git(module, "cat-file", "blob", f"{ref}:{name}"):
                    continue
                stream.seek(0)
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != oid:
            raise SystemExit(f"DXHand SDK file differs from its pinned SHA-256: {name}")


def check_path_conflicts(local_paths, target_files, message):
    target_dirs = {parent for path in target_files for parent in path.parents}
    for path in local_paths:
        if path in target_files or path in target_dirs or any(parent in target_files for parent in path.parents):
            raise SystemExit(f"{message}: {path}")


def preflight(module, source, pin, target_sdk):
    if module.is_symlink() or (module / ".git").is_symlink():
        raise SystemExit(f"Preserve the symbolic link at the DXHand worktree or .git path: {module}")
    if not (module / ".git").exists():
        if module.exists() and (not module.is_dir() or any(module.iterdir())):
            raise SystemExit(f"Preserve or move existing files before initializing {module} (no Git worktree)")
        return
    if Path(os.fsdecode(git(module, "rev-parse", "--show-toplevel")).rstrip("\n")) != module:
        raise SystemExit(f"DXHand path is not the root of its own worktree: {module}")

    head = git(module, "rev-parse", "HEAD").decode().strip()
    old_sdk = target_sdk if head == pin else sdk_objects(module, head)
    protected = target_sdk.keys() | old_sdk.keys()
    if head != pin:
        old, new = tree(module, head), tree(source, pin)
        protected.update(name for name in old.keys() | new.keys() if old.get(name) != new.get(name))
        # Without --exclude-standard Git also lists ignored local files.
        others = git(module, "ls-files", "--others", "-z").split(b"\0")
        untracked = (Path(os.fsdecode(name)) for name in others if name)
        check_path_conflicts(untracked, new, "DXHand checkout would overwrite an untracked or ignored path")

    # Porcelain XY records cover both staged and unstaged edits. Disable the
    # optional index refresh on disk so even a refused operation leaves it intact.
    changes = git(module, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=no")
    edited = (Path(os.fsdecode(record[3:])) for record in changes.split(b"\0") if record)
    check_path_conflicts(edited, protected, "Preserve local changes before DXHand initialization")
    check_payloads(module, head, old_sdk, allow_pointers=True)


if __name__ == "__main__":
    action, module_path, source, pin = sys.argv[1:]
    module = Path(module_path).absolute()
    objects = sdk_objects(source, pin)
    if not objects:
        raise SystemExit("No Manus LFS objects found in the selected DXHand commit")
    if action == "preflight":
        preflight(module, source, pin, objects)
    elif action == "verify":
        check_payloads(module, pin, objects, allow_pointers=False)
    else:
        raise SystemExit(f"Unknown DXHand file check: {action}")
