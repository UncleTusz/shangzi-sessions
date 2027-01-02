"""Real Windows shortcut tests on a private, disposable desktop directory."""

import os
import runpy
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import desktop_shortcut as shortcut
import setup


@unittest.skipUnless(os.name == "nt", "Windows shortcuts")
class DesktopShortcutTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name) / "会话库 用户"
        self.desktop = Path(temp.name) / "桌面 同步目录"
        self.desktop.mkdir()
        self.link = self.desktop / "会话库.lnk"

    def manage(self, **kwargs):
        return shortcut.manage(self.base, desktop=self.desktop, **kwargs)

    def test_repeat_repair_and_uninstall(self):
        self.assertEqual(Path(self.manage()), self.link)
        launcher = self.base / "DesktopLauncher"
        for file in ("open_sessions.pyw", "sessions.ico"):
            self.assertEqual(
                (launcher / file).read_bytes(), (shortcut.ASSETS / file).read_bytes()
            )
        (launcher / "sessions.ico").write_bytes(b"damaged")
        self.assertEqual(Path(self.manage()), self.link)
        self.assertEqual(
            (launcher / "sessions.ico").read_bytes(),
            (shortcut.ASSETS / "sessions.ico").read_bytes(),
        )
        self.assertEqual(list(self.desktop.iterdir()), [self.link])
        self.manage(remove=True)
        self.assertFalse(self.link.exists())
        self.assertEqual(self.manage(remove=True), "")

    def test_unrelated_shortcut_survives(self):
        # A valid shortcut for another installation must not be overwritten or removed.
        other = self.base.parent / "other"
        shortcut.manage(other, desktop=self.desktop)
        original = self.link.read_bytes()
        alt = self.desktop / "会话库 (Codex).lnk"
        self.assertEqual(Path(self.manage()), alt)
        self.assertEqual(Path(self.manage()), alt)
        self.manage(remove=True)
        self.assertFalse(alt.exists())
        self.assertEqual(self.link.read_bytes(), original)

    def test_repair_does_not_restart_plugin(self):
        app = self.base / "marketplace/plugins/shangzi-sessions/app.py"
        app.parent.mkdir(parents=True)
        app.touch()
        with (
            patch.object(setup, "BASE", self.base),
            patch.object(setup, "dest", self.base / "marketplace"),
            patch.object(setup, "owned", return_value=True),
            patch.object(setup, "installed", return_value=True),
            patch.object(setup, "stop") as stop,
            patch.object(sys, "argv", ["setup.py", "--shortcut-only"]),
        ):
            setup.main(desktop=self.desktop)
            self.assertTrue(self.link.exists())
            stop.assert_not_called()

    def test_launcher_uses_installed_copy(self):
        self.manage()
        plugin = self.base / "marketplace/plugins/shangzi-sessions"
        plugin.mkdir(parents=True)
        (plugin / "app.py").touch()
        launcher = self.base / "DesktopLauncher/open_sessions.pyw"
        with (
            patch.object(sys, "path", sys.path.copy()),
            patch("app.desktop", side_effect=[False, False, True]),
            patch("os.startfile") as start,
            patch("time.sleep"),
            patch("subprocess.run") as invoke,
        ):
            invoke.side_effect = [
                sp.CompletedProcess([], 0, stdout=b"OpenAI.Codex_test!App\r\n"),
                sp.CompletedProcess([], 0),
            ]
            runpy.run_path(str(launcher), run_name="__main__")
            start.assert_called_once_with("shell:AppsFolder\\OpenAI.Codex_test!App")
            self.assertEqual(
                invoke.call_args.args[0][-2:], [str(plugin / "app.py"), "window"]
            )

    @unittest.skipUnless(
        os.getenv("SZ_TEST_INSTALL") == "1",
        "set SZ_TEST_INSTALL=1 for real isolated CLI installs",
    )
    def test_installer_integration(self):
        # Both the Codex home and desktop are scoped to this temporary directory.
        env = dict(
            os.environ,
            LOCALAPPDATA=str(self.base),
            CODEX_HOME=str(self.base / "codex"),
            PYTHONDONTWRITEBYTECODE="1",
        )
        Path(env["CODEX_HOME"]).mkdir(parents=True)

        def invoke(*args):
            code = "import setup,sys; from pathlib import Path; setup.main(desktop=Path(sys.argv.pop(1)))"
            sp.run(
                [
                    sys.executable,
                    "-B",
                    "-X",
                    "utf8",
                    "-c",
                    code,
                    str(self.desktop),
                    *args,
                ],
                env=env,
                cwd=ROOT,
                timeout=90,
                check=True,
            )

        invoke()
        self.assertTrue(self.link.is_file())
        invoke()
        self.assertEqual(list(self.desktop.iterdir()), [self.link])
        self.link.unlink()
        invoke("--shortcut-only")
        self.assertTrue(self.link.is_file())
        invoke("--remove")
        self.assertFalse(self.link.exists())


if __name__ == "__main__":
    unittest.main()
