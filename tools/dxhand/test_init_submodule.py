"""Exercise the local Git/LFS initialization entry point using disposable repositories."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


MODULE = Path("third_party/tsensei_retarget")
LIB = Path("vendor/manussdk/lib.so")
PAYLOAD = b"test SDK payload\n"
TOOLS = Path(__file__).resolve().parent


class InitSubmoduleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "source"
        self.kit = Path(tmp.name) / "kit"
        self.child = self.kit / MODULE
        for repo in (self.source, self.kit):
            repo.mkdir()
            self.git(repo, "init", "-q")
            self.git(repo, "config", "user.name", "File preservation test")
            self.git(repo, "config", "user.email", "test@localhost")
        self.git(self.source, "lfs", "install", "--local", "--skip-repo")
        (self.source / ".gitattributes").write_text("*.so filter=lfs diff=lfs merge=lfs -text\n")
        (self.source / LIB).parent.mkdir(parents=True)
        (self.source / LIB).write_bytes(PAYLOAD)
        self.git(self.source, "add", ".")
        self.git(self.source, "commit", "-qm", "Old pin")
        self.old = self.git(self.source, "rev-parse", "HEAD")
        (self.source / "new.py").write_bytes(b"upstream\n")
        (self.source / "incoming").mkdir()
        (self.source / "incoming/file").write_text("new child")
        self.git(self.source, "add", "new.py", "incoming/file")
        self.git(self.source, "commit", "-qm", "New pin")
        self.pin = self.git(self.source, "rev-parse", "HEAD")
        tools = self.kit / "tools/dxhand"
        tools.mkdir(parents=True)
        for name in ("init_submodule.sh", "submodule_files.py"):
            shutil.copyfile(TOOLS / name, tools / name)
        self.git(self.kit, "config", "-f", ".gitmodules", f"submodule.{MODULE}.path", str(MODULE))
        self.git(self.kit, "update-index", "--add", "--cacheinfo", f"160000,{self.pin},{MODULE}")
        self.git(self.kit, "add", ".gitmodules", "tools")
        self.git(self.kit, "commit", "-qm", "Pin DXHand")

    @staticmethod
    def git(repo, *args):
        return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()

    def initialize(self, *, error=None, source=None, **env):
        result = subprocess.run(["bash", "tools/dxhand/init_submodule.sh", source or self.source],
                                cwd=self.kit, env={**os.environ, **env, "GIT_ALLOW_PROTOCOL": "file"},
                                capture_output=True, text=True)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_nonempty_deinit_preserves_draft(self):
        self.initialize()
        self.git(self.kit, "submodule", "deinit", "--", str(MODULE))
        draft = self.child / "new.py"
        draft.write_bytes(b"post-deinit draft")
        self.initialize(error="no Git worktree")
        self.assertEqual(draft.read_bytes(), b"post-deinit draft")

    def test_ignored_target_conflict_and_unrelated_cache(self):
        self.initialize()
        self.git(self.child, "checkout", "-q", "--detach", self.old)
        exclude = Path(self.git(self.child, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
        with exclude.open("a") as stream:
            stream.write("\n/new.py\n/cache\n")
        draft = self.child / "new.py"
        draft.write_bytes(b"ignored draft")
        cache = self.child / "cache"
        cache.write_bytes(b"unrelated")
        self.initialize(error="would overwrite")
        self.assertEqual(self.git(self.child, "rev-parse", "HEAD"), self.old)
        self.assertEqual(draft.read_bytes(), b"ignored draft")
        draft.rename(self.source.parent / "saved-draft")
        self.initialize()
        self.assertEqual(cache.read_bytes(), b"unrelated")

    def test_staged_file_and_directory_conflicts_before_source_switch(self):
        self.initialize()
        self.git(self.child, "checkout", "-q", "--detach", self.old)
        other_source = self.source.parent / "alternate.git"
        self.git(self.kit, "clone", "-q", "--bare", str(self.source), str(other_source))
        exclude = Path(self.git(self.child, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
        with exclude.open("a") as stream:
            stream.write("\n*.log\n")
        (self.child / "new.py").mkdir()

        def state(repo):
            index = Path(self.git(repo, "rev-parse", "--path-format=absolute", "--git-path", "index"))
            key = f"submodule.{MODULE}.url" if repo == self.kit else "remote.origin.url"
            return self.git(repo, "rev-parse", "HEAD"), index.read_bytes(), self.git(repo, "config", key)

        for name in ("new.py/note.txt", "new.py/note.log", "incoming"):
            draft = self.child / name
            draft.write_bytes(b"local draft")
            flags = ["-f"] if draft.suffix == ".log" else []
            self.git(self.child, "add", *flags, "--", name)
            parent, child = state(self.kit), state(self.child)
            self.initialize(error=name, source=other_source)
            self.assertEqual(state(self.kit), parent)
            self.assertEqual(state(self.child), child)
            self.assertEqual(draft.read_bytes(), b"local draft")
            self.git(self.child, "restore", "--staged", "--", name)
            draft.unlink()

    def test_local_sdk_deletion_or_edit_preserves_index_and_worktree(self):
        self.initialize()
        lib = self.child / LIB
        index = Path(self.git(self.child, "rev-parse", "--path-format=absolute", "--git-path", "index"))
        original = index.read_bytes()
        lib.unlink()
        self.initialize(error="Preserve local changes")
        self.assertFalse(lib.exists())
        self.assertEqual(index.read_bytes(), original)
        lib.write_bytes(b"modified SDK")
        self.initialize(error="Preserve local changes")
        self.assertEqual(lib.read_bytes(), b"modified SDK")
        self.assertEqual(index.read_bytes(), original)

    def test_filter_cannot_hide_a_pointer_on_install_or_retry(self):
        for _ in range(2):
            self.initialize(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="lfs.fetchexclude",
                            GIT_CONFIG_VALUE_0="vendor/manussdk/**")
            payload = (self.child / LIB).read_bytes()
            pointer = self.git(self.child, "show", f"{self.pin}:{LIB}")
            self.assertIn(f"oid sha256:{hashlib.sha256(payload).hexdigest()}", pointer)
            self.assertEqual(payload, PAYLOAD)
