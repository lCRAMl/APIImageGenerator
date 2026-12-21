import AUTOBUILD


def test_copy_config_puts_project_config_next_to_exe(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)                      # AUTOBUILD arbeitet im Projektordner
    (tmp_path / "config.ini").write_text("[API]\nimgbb_api_key = neu\n", encoding="utf-8")
    output = tmp_path / "output"
    output.mkdir()
    (output / "config.ini").write_text("[API]\nimgbb_api_key = alt\n", encoding="utf-8")

    AUTOBUILD.copy_config(output)

    assert (output / "config.ini").read_text(encoding="utf-8") == "[API]\nimgbb_api_key = neu\n"


def test_copy_config_without_project_config_does_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    output = tmp_path / "output"
    output.mkdir()

    AUTOBUILD.copy_config(output)

    assert not (output / "config.ini").exists()
    assert "fehlt" in capsys.readouterr().out


def test_every_lazily_loaded_library_module_is_bundled():
    """qt_controls_pyrs lädt manche Module erst bei Bedarf; die muss PyInstaller ausdrücklich kennen."""
    import qt_controls_pyrs

    lazy_modules = {f"qt_controls_pyrs.{module}" for module in qt_controls_pyrs._LAZY.values()}
    assert lazy_modules <= set(AUTOBUILD.HIDDEN_IMPORTS), (
        f"In AUTOBUILD.HIDDEN_IMPORTS fehlen: {sorted(lazy_modules - set(AUTOBUILD.HIDDEN_IMPORTS))}"
    )
