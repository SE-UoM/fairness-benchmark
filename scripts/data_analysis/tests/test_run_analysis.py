"""run_analysis.py --tool with several tools: one child process per tool, same options."""

import pytest

import run_analysis


class FakePopen:
    launched = []

    def __init__(self, cmd):
        self.cmd = cmd
        FakePopen.launched.append(cmd)

    def wait(self):
        return 1 if "fair_checker" in self.cmd else 0


def test_all_launches_one_process_per_tool(monkeypatch):
    FakePopen.launched = []
    monkeypatch.setattr(run_analysis.subprocess, "Popen", FakePopen)
    status = run_analysis.main(["--tool", "all", "--run", "r", "--input", "in.csv", "--shard", "3/4",
                                "--limit", "50"])
    assert status == 1  # a failing tool fails the run
    assert [cmd[cmd.index("--tool") + 1] for cmd in FakePopen.launched] == list(run_analysis.TOOLS)
    for cmd in FakePopen.launched:
        opts = cmd[cmd.index("--tool") + 2:]
        assert opts == ["--doi-column", "doi", "--workers", "8", "--batch-size", "100",
                        "--input", "in.csv", "--run", "r", "--limit", "50", "--shard", "3/4"]


def test_several_tools_reject_output():
    with pytest.raises(SystemExit):
        run_analysis.main(["--tool", "fuji", "fair_enough", "--input", "in.csv", "--output", "x.parquet"])
