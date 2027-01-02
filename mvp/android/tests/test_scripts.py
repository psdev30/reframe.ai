"""Tests for the shell scripts. Everything that could touch a device or the network is a stub."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ANDROID = Path(__file__).resolve().parent.parent

ADB = """#!/usr/bin/env bash
echo "$*" >> "$ADB_LOG"
[[ "$1" == -e ]] && shift
case "$*" in
    "shell getprop sys.boot_completed") echo 1 ;;
    "emu avd name") printf '%s\\r\\nOK\\r\\n' "$RUNNING_AVD" ;;
    "uninstall com.reframe.app") touch "$ADB_LOG.uninstalled" ;;
    install*)
        if [[ -n "$INSTALL_ERROR" && ! -e "$ADB_LOG.uninstalled" ]]; then
            echo "adb: failed to install: Failure [$INSTALL_ERROR]" >&2
            exit 1
        fi ;;
esac
"""
WRONG_KEY = "INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match"


class ScriptTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.home = self.root / "home"
        self.sdk = self.root / "sdk"
        self.android = self.root / "checkout/mvp/android"
        self.home.mkdir()
        self.android.mkdir(parents=True)

    def stub(self, path, text="#!/usr/bin/env bash\n"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)

    def run_script(self, name, *args, **env):
        shutil.copy(ANDROID / name, self.android / name)
        return subprocess.run(
            ["bash", str(self.android / name), *args],
            env={"HOME": str(self.home), "ANDROID_HOME": str(self.sdk),
                 "PATH": f"{self.root}/bin:{os.environ['PATH']}", **env},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30)


class RunEmulatorTest(ScriptTest):
    def setUp(self):
        super().setUp()
        self.log = self.root / "adb.log"
        self.stub(self.sdk / "platform-tools/adb", ADB)
        self.stub(self.root / "bin/adb", ADB)
        self.stub(self.android / "build.sh")
        self.stub(self.android.parent / "server/app.py", "import sys; print('server started', *sys.argv[1:])\n")
        self.stub(self.android.parent / "server/check_packages.sh")
        shutil.copy(ANDROID.parent / "server/mode.sh", self.android.parent / "server/mode.sh")
        self.stub(self.root / "bin/curl")  # So that a server on this computer cannot change the result.

    def run_emulator(self, *args, error="", running="reframe_ig_test", **env):
        return self.run_script("run_emulator.sh", *args, ADB_LOG=str(self.log),
                               INSTALL_ERROR=error, RUNNING_AVD=running, **env)

    def adb_calls(self):
        return self.log.read_text() if self.log.exists() else ""

    def test_updates_in_place_when_the_key_matches(self):
        result = self.run_emulator()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("server started", result.stdout)
        self.assertNotIn("uninstall", self.adb_calls())

    def test_the_options_pick_the_mode(self):
        keys = {"EXA_API_KEY": "e", "OPENROUTER_API_KEY": "o", "GEMINI_API_KEY": "g"}
        for options, started in (([], "mock --sample-everyone"), (["--sample"], "mock --sample-everyone"),
                                 (["--sandbox"], "sandbox"), (["--live", "reframe_ig_test"], "live")):
            with self.subTest(options=options):
                self.assertIn(f"server started --mode {started}\n", self.run_emulator(*options, **keys).stdout)

    def test_a_wrong_option_or_a_live_server_stops_before_touching_the_emulator(self):
        self.stub(self.root / "bin/curl", """#!/usr/bin/env bash\necho '{"ok": true, "mode": "live"}'\n""")
        for options in (["--sandbx"], ["--live", "--sandbox"], ["--sandbox"], []):
            result = self.run_emulator(*options)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(self.adb_calls(), "")

    def test_missing_python_packages_stop_before_touching_the_emulator(self):
        shutil.copy(ANDROID.parent / "server/check_packages.sh", self.android.parent / "server/check_packages.sh")
        self.stub(self.root / "bin/python3", "#!/usr/bin/env bash\nexit 1\n")
        result = self.run_emulator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pip install -r", result.stdout)
        self.assertEqual(self.adb_calls(), "")

    def test_another_key_stops_without_uninstalling(self):
        result = self.run_emulator(error=WRONG_KEY)
        self.assertNotIn("uninstall", self.adb_calls())
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("server started", result.stdout)
        for text in ("different key", ".reframe-debug.keystore", "--delete-app"):
            self.assertIn(text, result.stdout)

    def test_flag_replaces_an_app_with_another_key(self):
        for args in (["--delete-app"], ["--delete-app", "other"],
                     ["other", "--delete-app"]):
            with self.subTest(args=args):
                for leftover in self.root.glob("adb.log*"):
                    leftover.unlink()
                running = "other" if "other" in args else "reframe_ig_test"
                result = self.run_emulator(*args, error=WRONG_KEY, running=running)
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn("uninstall com.reframe.app", self.adb_calls())
                self.assertIn("server started", result.stdout)

    def test_flag_keeps_the_app_when_the_key_matches(self):
        result = self.run_emulator("--delete-app")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("uninstall", self.adb_calls())

    def test_flag_does_not_touch_an_emulator_that_was_not_named(self):
        for running in ("reframe_ig_test", ""):
            with self.subTest(running=running):
                result = self.run_emulator("--delete-app", "scratch", error=WRONG_KEY, running=running)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("uninstall", self.adb_calls())
                self.assertIn("scratch", result.stdout)

    def test_other_install_errors_never_uninstall(self):
        result = self.run_emulator("--delete-app", error="INSTALL_FAILED_INSUFFICIENT_STORAGE")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("INSUFFICIENT_STORAGE", result.stdout)
        self.assertNotIn("uninstall", self.adb_calls())

    def test_unknown_options_stop_before_anything_runs(self):
        for args in (["--delete"], ["one", "two"]):
            with self.subTest(args=args):
                result = self.run_emulator(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Usage", result.stdout)
                self.assertEqual(self.adb_calls(), "")


class SigningKeyTest(ScriptTest):
    def setUp(self):
        super().setUp()
        tools = self.sdk / "build-tools/35.0.0"
        for tool in ("aapt2", "d8", "zipalign"):
            self.stub(tools / tool)
        self.stub(tools / "apksigner", '#!/usr/bin/env bash\n[[ "$1" != sign ]] || cat "$3" > "$SIGNED_WITH"\n')
        self.stub(self.sdk / "platforms/android-35/android.jar", "")
        for tool in ("zip", "du"):
            self.stub(self.root / "bin" / tool)
        self.stub(self.root / "bin/javac",
                  '#!/usr/bin/env bash\nwhile [[ "$1" != -d ]]; do shift; done\ntouch "$2/A.class"\n')
        self.stub(self.root / "bin/keytool",
                  '#!/usr/bin/env bash\nwhile [[ "$1" != -keystore ]]; do shift; done\necho new > "$2"\n')
        self.stub(self.android / "src/A.java", "")
        (self.android / "build").mkdir()
        self.own = self.android / "build/debug.keystore"
        self.shared = self.home / ".reframe-debug.keystore"
        self.signed_with = self.root / "signed_with"

    def key_used(self):
        result = self.run_script("build.sh", SIGNED_WITH=str(self.signed_with))
        self.assertEqual(result.returncode, 0, result.stdout)
        return self.signed_with.read_text().strip()

    def test_without_a_shared_key_the_checkouts_own_key_still_signs(self):
        self.own.write_text("original")
        self.assertEqual(self.key_used(), "original")
        self.assertFalse(self.shared.exists())

    def test_first_build_makes_a_key(self):
        self.assertEqual(self.key_used(), "new")
        self.assertEqual(self.own.read_text().strip(), "new")

    def test_shared_key_wins_and_the_checkouts_own_key_is_kept(self):
        self.shared.write_text("shared")
        self.own.write_text("own")
        self.assertEqual(self.key_used(), "shared")
        self.assertEqual(self.own.read_text(), "own")

    def test_stand_in_reels_app_uses_the_same_key_choice(self):
        self.stub(self.android / "test_reels/src/A.java", "")
        self.own.write_text("own")
        for key in ("own", "shared"):
            if key == "shared":
                self.shared.write_text("shared")
            result = self.run_script("test_reels/build.sh", SIGNED_WITH=str(self.signed_with))
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(self.signed_with.read_text(), key)


if __name__ == "__main__":
    unittest.main()
