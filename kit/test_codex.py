"""Проверка подключения Codex через команды кита с текущими файлами шаблона."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import kit
else:
    import kit


PROFILES = {"scout", "analyst", "investigator", "implementer", "reviewer",
            "verifier", "doc-auditor"}


class CodexTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        for mock in (patch.object(kit, "resolve", return_value="local-template"),
                     patch.object(kit, "read_at", side_effect=self.read_at)):
            mock.start()
            self.addCleanup(mock.stop)

    @staticmethod
    def read_at(sha, path):
        file = kit.KIT_ROOT / path
        return file.read_text(encoding="utf-8") if file.is_file() else None

    def run_kit(self, command, *args):
        output = io.StringIO()
        with patch.object(sys, "argv", ["kit.py", command, "--project",
                                        str(self.project), *args]):
            with contextlib.redirect_stdout(output):
                kit.main()
        return output.getvalue()

    def snapshot(self):
        return {p.relative_to(self.project): p.read_bytes()
                for p in self.project.rglob("*") if p.is_file()}

    def assert_codex(self):
        agents = self.project / ".codex/agents"
        self.assertEqual({p.stem for p in agents.glob("*.toml")}, PROFILES)
        self.assertTrue((self.project / "AGENTS.md").is_file())
        self.assertEqual(kit.read_stamp(self.project)["codex"], "true")

    def test_default_project(self):
        self.run_kit("init")
        self.assertFalse((self.project / "AGENTS.md").exists())
        self.assertFalse((self.project / ".codex").exists())
        (self.project / "AGENTS.md").write_bytes(b"Project rules\n")
        before = self.snapshot()
        self.run_kit("sync")
        self.run_kit("stamp")
        self.assertEqual(self.snapshot(), before)
        self.assertNotIn("AGENTS.md", self.run_kit("status"))
        self.assertNotIn("codex", kit.read_stamp(self.project))

    def test_init_with_codex(self):
        self.run_kit("init", "--codex")
        self.assert_codex()
        self.assertIn("AGENTS.md", self.run_kit("status"))

    def test_sync_opt_in_and_persistence(self):
        self.run_kit("init")
        before = self.snapshot()
        preview = self.run_kit("sync", "--codex", "--dry-run")
        self.assertIn("AGENTS.md", preview)
        self.assertEqual(self.snapshot(), before)
        self.run_kit("sync", "--codex")
        self.assert_codex()
        (self.project / ".codex/agents/scout.toml").unlink()
        self.run_kit("sync")
        self.run_kit("stamp")
        self.assert_codex()

    def create_conflict(self):
        self.run_kit("init")
        (self.project / "AGENTS.md").write_bytes(b"Project rules\n")
        stamp = kit.read_stamp(self.project)
        output = self.run_kit("sync", "--codex")
        self.assertIn("КОНФЛИКТ", output)
        self.assertIn("--codex", output)
        self.assertEqual(kit.read_stamp(self.project), stamp)
        self.assertEqual((self.project / "AGENTS.md").read_bytes(), b"Project rules\n")

    def test_conflict_accept_project_rules(self):
        self.create_conflict()
        self.run_kit("stamp", "--codex")
        self.assert_codex()
        self.assertEqual((self.project / "AGENTS.md").read_bytes(), b"Project rules\n")

    def test_conflict_take_template(self):
        self.create_conflict()
        self.run_kit("take", "--path", "AGENTS.md", "--codex")
        self.run_kit("stamp", "--codex")
        self.assert_codex()
        self.assertEqual(kit.read_project(self.project, "AGENTS.md"),
                         self.read_at(None, "template/AGENTS.md"))
