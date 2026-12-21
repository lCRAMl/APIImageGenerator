import sys

from core import paths


def test_source_run_uses_config_in_project_folder(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert paths.config_file_path() == paths.PROJECT_DIR / "config.ini"


def test_exe_uses_config_next_to_itself(monkeypatch, tmp_path):
    exe = tmp_path / "irgendwo" / "APIImageGenerator_v3.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert paths.config_file_path() == exe.parent / "config.ini"
