import logging
import runpy
import sys
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import pytest

RUNNER = Path(__file__).resolve().parents[1] / "run_pipeline.py"
OK = CompletedProcess([], 0)


@pytest.mark.parametrize("failure, code", [
    (CompletedProcess([], 2), 2),
    (OSError("Cannot start process"), 1),
])
def test_pipeline_stops_at_clean(failure, code, caplog, monkeypatch):
    monkeypatch.chdir(RUNNER.parent)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    with patch("db.get_pg_connection"), patch("subprocess.run", side_effect=[OK, failure]) as run:
        with pytest.raises(SystemExit) as error:
            runpy.run_path(str(RUNNER), run_name="__main__")
    assert error.value.code == code
    assert run.call_count == 2
    assert "src/clean.py" in caplog.text


def test_pipeline_finishes_in_order(caplog, capsys, monkeypatch):
    monkeypatch.chdir(RUNNER.parent)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    caplog.set_level(logging.INFO)
    with patch("db.get_pg_connection"), patch("subprocess.run", return_value=OK) as run:
        runpy.run_path(str(RUNNER), run_name="__main__")
    steps = [call.args[0][1] for call in run.call_args_list]
    assert steps == ["src/ingest.py", "src/clean.py", "src/model.py", "src/evaluate.py"]
    assert "Completed src/evaluate.py in" in caplog.text
    assert "Finished" in capsys.readouterr().out
