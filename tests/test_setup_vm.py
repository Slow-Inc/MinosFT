"""train/setup_vm.sh runs on a rented machine only; what can be checked here is its text and its syntax (#110)."""
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "train" / "setup_vm.sh"


def test_the_folder_of_the_set_is_a_variable_and_its_files_are_checked_before_the_weights_are_fetched():
    text = SCRIPT.read_text(encoding="utf-8")
    assert '"v4/*"' not in text, "the folder of the set is fixed to v4"
    fetch_set, check, fetch_model = text.index('allow_patterns=f"{sub}/*"'), text.index('("train.jsonl", "val.jsonl")'), text.index('snapshot_download("$MODEL")')
    assert fetch_set < check < fetch_model


def test_the_script_is_valid_bash():
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("no bash on this machine")
    assert subprocess.run([bash, "-n", SCRIPT.as_posix()], capture_output=True, text=True).returncode == 0
