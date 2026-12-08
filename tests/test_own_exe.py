"""CleanView's own name in Task Manager (the tester, 2026-11-03: it showed as "Python").
launcher.pyw makes CleanView.exe, a copy of pythonw.exe with CleanView's description and
icon, and only uses it once a test run worked."""
import ctypes
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401  (must come first)

import cleanview as engine

ROOT = Path(__file__).resolve().parent.parent


def load_launcher():
    path = ROOT / "launcher.pyw"
    loader = importlib.machinery.SourceFileLoader("cv_launcher_test", str(path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


def description(path):
    v = ctypes.windll.version
    n = v.GetFileVersionInfoSizeW(str(path), None)
    buf = ctypes.create_string_buffer(n)
    v.GetFileVersionInfoW(str(path), 0, n, buf)
    p, size = ctypes.c_wchar_p(), ctypes.c_uint()
    v.VerQueryValueW(buf, r"\StringFileInfo\040904B0\FileDescription", ctypes.byref(p),
                     ctypes.byref(size))
    return p.value


def icon_count(path):
    return ctypes.windll.shell32.ExtractIconExW(str(path), -1, None, None, 0)


@unittest.skipUnless(os.name == "nt" and sys.prefix != sys.base_prefix
                     and (Path(sys.prefix) / "pyvenv.cfg").exists(),
                     "needs Windows and the app's venv")
class OwnExe(unittest.TestCase):
    def setUp(self):
        self.lm = load_launcher()
        self.tmp = Path(tempfile.mkdtemp(prefix="cv-own-exe-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        venv = self.tmp / "venv"
        venv.mkdir()
        shutil.copy2(Path(sys.prefix) / "pyvenv.cfg", venv / "pyvenv.cfg")
        self.folder = venv / "CleanView"

    def make(self):
        return self.lm.make_own_exe(self.folder, sys.base_prefix, ROOT / "cleanview.ico")

    def test_named_cleanview_with_its_icon(self):
        exe = self.make()
        self.assertEqual(exe, self.folder / "CleanView.exe")
        for e in (exe, self.folder / "CleanView-work.exe"):
            self.assertEqual(description(e), "CleanView Save")      # (1.18.157; the file stays)
            self.assertEqual(icon_count(e), 1)

    def test_made_once(self):
        exe = self.make()
        when = exe.stat().st_mtime_ns
        self.assertEqual(self.make(), exe)
        self.assertEqual(exe.stat().st_mtime_ns, when)

    def test_a_failed_try_isnt_used_or_tried_again(self):
        with mock.patch.object(self.lm, "_rename_exe", side_effect=OSError("no")):
            self.assertIsNone(self.make())
        self.assertIn("no", (self.folder / "failed.txt").read_text(encoding="utf8"))
        with mock.patch.object(self.lm, "_rename_exe") as again:
            self.assertIsNone(self.make())
            again.assert_not_called()

    def test_not_while_smart_app_control_is_on(self):
        with mock.patch.object(self.lm, "_smart_app_control_off", return_value=False), \
                mock.patch.object(self.lm, "make_own_exe") as make, \
                mock.patch.object(self.lm.sys, "executable", r"C:\venv\Scripts\pythonw.exe"):
            self.assertFalse(self.lm.as_own_exe())
            make.assert_not_called()

    def test_not_while_another_antivirus_is_in_charge(self):
        # the owner, 2026-12-08: AVG held CleanView.exe in its sandbox to check it
        for name in ("start_app", "as_own_exe"):
            with mock.patch.object(self.lm, "_smart_app_control_off", return_value=True), \
                    mock.patch.dict(os.environ, {"CLEANVIEW_ANTIVIRUS": "AVG Antivirus"}), \
                    mock.patch.object(self.lm, "make_own_exe") as make, \
                    mock.patch("subprocess.Popen") as popen, \
                    mock.patch.object(self.lm.sys, "executable", r"C:\venv\Scripts\pythonw.exe"):
                getattr(self.lm, name)()
                make.assert_not_called()
                if name == "start_app":
                    self.assertEqual(popen.call_args[0][0][0], r"C:\venv\Scripts\pythonw.exe")

    def test_which_antivirus_counts(self):
        import subprocess
        import types
        tmp = Path(tempfile.mkdtemp(prefix="cv-av-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        cache = tmp / "antivirus.txt"
        for out, want in (("defender=no\nAVG Antivirus\n", ["AVG Antivirus"]),
                          ("defender=yes\nMcAfee\n", []),       # an old trial, Defender on
                          ("defender=no\n", []), ("", []), ("oops", [])):
            cache.unlink(missing_ok=True)
            with mock.patch.dict(os.environ), \
                    mock.patch.object(subprocess, "run",
                                      return_value=types.SimpleNamespace(stdout=out)):
                os.environ.pop("CLEANVIEW_ANTIVIRUS", None)
                self.assertEqual(self.lm.other_antivirus(cache), want, out)
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("not again")), \
                mock.patch.dict(os.environ):
            os.environ.pop("CLEANVIEW_ANTIVIRUS", None)
            cache.write_text("checked\nNorton\n", encoding="utf8")
            self.assertEqual(self.lm.other_antivirus(cache), ["Norton"])   # kept 2 days

    def test_already_cleanview_exe(self):
        with mock.patch.object(self.lm.sys, "executable", str(self.folder / "CleanView.exe")), \
                mock.patch.object(self.lm, "make_own_exe") as make:
            self.assertFalse(self.lm.as_own_exe())
            make.assert_not_called()


@unittest.skipUnless(os.name == "nt", "Windows only")
class WorkExe(unittest.TestCase):
    def test_picture_scan_runs_as_cleanview_work(self):
        tmp = Path(tempfile.mkdtemp(prefix="cv-work-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "CleanView-work.exe").write_bytes(b"")
        with mock.patch.object(engine.sys, "executable", str(tmp / "CleanView.exe")):
            self.assertEqual(engine._venv_python(), str(tmp / "CleanView-work.exe"))


if __name__ == "__main__":
    unittest.main()
