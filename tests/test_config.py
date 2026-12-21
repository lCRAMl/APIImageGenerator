from pathlib import Path

from core.config import AppConfig


def test_missing_file_is_created_with_defaults(tmp_path):
    path = tmp_path / "config.ini"
    config = AppConfig(path)
    assert path.exists()
    assert config.max_retries == AppConfig.DEFAULT_MAX_RETRIES
    assert config.remove_c2pa_data is True


def test_values_are_read(tmp_path):
    path = tmp_path / "config.ini"
    path.write_text(
        "[Paths]\narchive_path = C:\\Archiv\n"
        "[API]\nnanobanana_api_key = abc\nimgbb_api_key = def\n"
        "[Options]\nremove_c2pa_data = False\nauto_retry = True\nretry_delay_s = 7\nmax_retries = 4\n"
        "[Download]\ndownload_attempts = 2\ndownload_timeout_s = 30\n",
        encoding="utf-8",
    )
    config = AppConfig(path)
    assert config.archive_path == Path("C:\\Archiv")
    assert config.nanobanana_api_key == "abc"
    assert config.remove_c2pa_data is False
    assert config.auto_retry is True
    assert (config.retry_delay_s, config.max_retries) == (7, 4)
    assert (config.download_attempts, config.download_timeout_s) == (2, 30)


def test_invalid_values_fall_back_to_defaults(tmp_path):
    path = tmp_path / "config.ini"
    path.write_text(
        "[Options]\nremove_c2pa_data = vielleicht\nauto_retry = ja-nein\n"
        "retry_delay_s = 0\nmax_retries = drei\n",
        encoding="utf-8",
    )
    config = AppConfig(path)
    assert config.remove_c2pa_data == AppConfig.DEFAULT_REMOVE_C2PA_DATA
    assert config.auto_retry == AppConfig.DEFAULT_AUTO_RETRY
    assert config.retry_delay_s == AppConfig.DEFAULT_RETRY_DELAY_S
    assert config.max_retries == AppConfig.DEFAULT_MAX_RETRIES


def test_missing_entries_are_added_to_file(tmp_path):
    path = tmp_path / "config.ini"
    path.write_text("[API]\nnanobanana_api_key = abc\n", encoding="utf-8")
    AppConfig(path)
    text = path.read_text(encoding="utf-8")
    assert "max_retries" in text
    assert "nanobanana_api_key = abc" in text


def test_save_round_trip(tmp_path):
    path = tmp_path / "config.ini"
    config = AppConfig(path)
    config.auto_retry = True
    config.save()
    assert AppConfig(path).auto_retry is True


def test_splash_settings(tmp_path):
    path = tmp_path / "config.ini"
    path.write_text(
        "[Splash]\nfont_family = Segoe UI\nfont_size_pt = 14\ntext_color = #ff0000\noutline_color = black\n",
        encoding="utf-8",
    )
    config = AppConfig(path)
    assert config.splash_font_family == "Segoe UI"
    assert config.splash_font_size_pt == 14
    assert (config.splash_text_color, config.splash_outline_color) == ("#ff0000", "black")


def test_splash_defaults_are_written(tmp_path):
    path = tmp_path / "config.ini"
    AppConfig(path)
    text = path.read_text(encoding="utf-8")
    assert "[Splash]" in text
    assert f"font_size_pt = {AppConfig.DEFAULT_SPLASH_FONT_SIZE_PT}" in text
    assert f"font_family = {AppConfig.DEFAULT_SPLASH_FONT_FAMILY}" in text


def test_upload_settings(tmp_path):
    path = tmp_path / "config.ini"
    path.write_text(
        "[URLs]\nimgbb_upload_url = https://example.org/upload\n[Upload]\nupload_timeout_s = 120\n",
        encoding="utf-8",
    )
    config = AppConfig(path)
    assert config.imgbb_upload_url == "https://example.org/upload"
    assert config.upload_timeout_s == 120


def test_upload_defaults_are_written_and_empty_url_falls_back(tmp_path):
    path = tmp_path / "config.ini"
    path.write_text("[URLs]\nimgbb_upload_url =\n", encoding="utf-8")
    config = AppConfig(path)
    assert config.imgbb_upload_url == "https://api.imgbb.com/1/upload"
    assert config.upload_timeout_s == 30
    text = path.read_text(encoding="utf-8")
    assert "[Upload]" in text and "upload_timeout_s = 30" in text


def test_every_missing_entry_is_added_and_existing_values_stay(tmp_path):
    """Nicht nur einzelne Optionen: jeder Eintrag, den save() kennt, wird ergänzt."""
    path = tmp_path / "config.ini"
    path.write_text(
        "[API]\nnanobanana_api_key = abc\n"
        "[URLs]\ngenerate_url = https://example.org/create\n"      # callback_url usw. fehlen
        "[Upload]\nupload_timeout_s = 90\n",
        encoding="utf-8",
    )
    config = AppConfig(path)

    import configparser
    written = configparser.ConfigParser()
    written.read(path, encoding="utf-8")
    for section, entries in config._sections().items():
        for key in entries:
            assert written.has_option(section, key), f"[{section}] {key} fehlt"
    assert written.get("URLs", "callback_url") == AppConfig.DEFAULT_CALLBACK_URL
    assert written.get("URLs", "generate_url") == "https://example.org/create"
    assert written.get("API", "nanobanana_api_key") == "abc"
    assert written.get("Upload", "upload_timeout_s") == "90"


def test_complete_file_is_not_rewritten(tmp_path):
    path = tmp_path / "config.ini"
    AppConfig(path)                                  # legt die vollständige Datei an
    before = path.read_bytes()
    stamp = path.stat().st_mtime_ns
    AppConfig(path)
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == stamp


def test_upload_host_and_imgdb_lifetime(tmp_path):
    path = tmp_path / "config.ini"
    path.write_text("[Upload]\nupload_host = IMGDB\nimgdb_ttl_s = 604800\n", encoding="utf-8")
    config = AppConfig(path)
    assert config.upload_host == "imgdb"
    assert config.imgdb_ttl_s == 604_800
    assert config.imgdb_upload_url == "https://imgdb.io/api/v1/upload"


def test_invalid_upload_host_and_lifetime_fall_back(tmp_path):
    path = tmp_path / "config.ini"
    path.write_text("[Upload]\nupload_host = dropbox\nimgdb_ttl_s = 60\n", encoding="utf-8")
    config = AppConfig(path)
    assert config.upload_host == "imgbb"
    assert config.imgdb_ttl_s == 3_600


def test_imgdb_lifetimes_match_the_library():
    """Die erlaubten Werte stehen in config.py und in qt_controls_pyrs — sie müssen gleich sein."""
    from qt_controls_pyrs import ImgDBClient

    assert set(AppConfig.IMGDB_TTL_CHOICES_S) == set(ImgDBClient.TTL_CHOICES)
