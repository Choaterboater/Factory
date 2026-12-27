import subprocess
import sys

from ai_history_search_your import cli


def test_help_lists_commands(capsys):
    assert cli.main(["--help"]) == 0
    out = capsys.readouterr().out
    for cmd in ("index", "ask", "timeline", "files"):
        assert cmd in out


def test_module_entry_point_help():
    res = subprocess.run([sys.executable, "-m", "ai_history_search_your", "--help"],
                         capture_output=True, text=True, check=False)
    assert res.returncode == 0
    for cmd in ("index", "ask", "timeline", "files"):
        assert cmd in res.stdout


def test_no_command_is_usage_error(capsys):
    assert cli.main([]) == 2
