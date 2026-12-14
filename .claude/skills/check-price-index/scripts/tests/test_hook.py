"""The pin-write hook in .claude/settings.json: it asks before any command that writes the pins, and it fails closed,
asking whenever it cannot read the command (jq missing, unreadable input)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.schema import SKILL_DIR

SETTINGS = SKILL_DIR.parents[1] / "settings.json"
SHELLS = [s for s in ("/bin/sh", "/bin/bash", "/bin/zsh") if Path(s).exists()]
HAS_JQ = shutil.which("jq") is not None


def hook_command():
    entries = json.loads(SETTINGS.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    return next(h["command"] for e in entries if e["matcher"] == "Bash" for h in e["hooks"])


def run_hook(stdin, shell="/bin/sh", path=None):
    """(exit code, the decision JSON or None) for one hook call."""
    env = dict(os.environ, PATH=path) if path is not None else None
    out = subprocess.run([shell, "-c", hook_command()], input=stdin, capture_output=True, text=True, env=env, timeout=10)
    return out.returncode, (json.loads(out.stdout) if out.stdout.strip() else None)


def tool_call(command):
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


def decision(result):
    return result[1]["hookSpecificOutput"]["permissionDecision"] if result[1] else None


class PinHook(unittest.TestCase):
    @unittest.skipUnless(HAS_JQ, "jq is not installed")
    def test_asks_before_a_pin_write(self):
        for shell in SHELLS:
            for cmd in ("python3 scripts/pipeline/weekly_run.py --run x --confirmed",
                        "python3 scripts/pipeline/weekly_capture.py write-pins runs/x"):
                result = run_hook(tool_call(cmd), shell)
                self.assertEqual(result[0], 0)
                self.assertEqual(decision(result), "ask", (shell, cmd))
                self.assertIn("This writes the pins", result[1]["hookSpecificOutput"]["permissionDecisionReason"])

    @unittest.skipUnless(HAS_JQ, "jq is not installed")
    def test_stays_quiet_on_other_commands(self):
        for shell in SHELLS:
            self.assertEqual(run_hook(tool_call("python3 scripts/pipeline/daily_run.py"), shell), (0, None))
            self.assertEqual(run_hook(tool_call("python3 scripts/pipeline/weekly_run.py --run x"), shell), (0, None))

    def test_asks_when_jq_is_missing(self):
        with tempfile.TemporaryDirectory() as bin_dir:            # a PATH with grep and nothing else
            grep = shutil.which("grep", path="/usr/bin:/bin")
            os.symlink(grep, Path(bin_dir) / "grep")
            for shell in SHELLS:
                for cmd in ("ls", "python3 scripts/pipeline/weekly_capture.py write-pins runs/x"):
                    result = run_hook(tool_call(cmd), shell, path=bin_dir)
                    self.assertEqual(decision(result), "ask", (shell, cmd))
                    self.assertIn("jq is missing", result[1]["hookSpecificOutput"]["permissionDecisionReason"])

    @unittest.skipUnless(HAS_JQ, "jq is not installed")
    def test_asks_when_the_command_cannot_be_read(self):
        for stdin in ("not json", "", json.dumps({"tool_name": "Bash", "tool_input": {}}),
                      json.dumps({"tool_name": "Bash", "tool_input": {"command": ""}})):
            self.assertEqual(decision(run_hook(stdin)), "ask", stdin)


if __name__ == "__main__":
    unittest.main()
