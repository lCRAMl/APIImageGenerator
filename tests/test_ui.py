import pytest
from PyQt6.QtWidgets import QCheckBox
from qt_controls_pyrs import ImgBBClient, ImgDBClient

from core.build_info import BuildInfo
from core.config import AppConfig
from core.models_registry import MODELS
from ui.ui import MainWindow

BUILD_INFO = BuildInfo("Test", "v0", "", "", "")


@pytest.fixture
def config(tmp_path):
    archive = tmp_path / "archiv"
    (archive / "Beta").mkdir(parents=True)
    (archive / "Alpha").mkdir()
    path = tmp_path / "config.ini"
    path.write_text(
        f"[Paths]\narchive_path = {archive}\n"
        "[API]\nnanobanana_api_key = key\nimgbb_api_key = key\n"
        # Unerreichbare Adresse: die Credits-Abfrage scheitert sofort, ohne Netz.
        "[URLs]\ncredits_url = http://127.0.0.1:9/credit\n",
        encoding="utf-8",
    )
    return AppConfig(path)


@pytest.fixture
def window(qtbot, config):
    main_window = MainWindow(config, BUILD_INFO)
    qtbot.addWidget(main_window)
    yield main_window
    if main_window.credits_worker is not None:
        main_window.credits_worker.wait()


def test_folders_are_listed_without_preselection(window):
    names = [window.folder_dropdown.itemText(i) for i in range(window.folder_dropdown.count())]
    assert sorted(names) == ["Alpha", "Beta"]
    assert window.folder_dropdown.currentIndex() == -1
    assert window.generate_btn.isEnabled()


def test_missing_archive_disables_generation(qtbot, tmp_path):
    path = tmp_path / "config.ini"
    path.write_text(f"[Paths]\narchive_path = {tmp_path / 'gibt-es-nicht'}\n", encoding="utf-8")
    main_window = MainWindow(AppConfig(path), BUILD_INFO)
    qtbot.addWidget(main_window)
    assert not main_window.folder_dropdown.isEnabled()
    assert not main_window.generate_btn.isEnabled()


@pytest.mark.parametrize("spec", MODELS, ids=[spec.display_name for spec in MODELS])
def test_param_values_match_model_spec(window, spec):
    window.model_dropdown.setCurrentText(spec.display_name)
    values = window._read_param_values()

    for param in spec.params:
        if param.kind == "string" and not param.default:
            continue  # leere Textfelder werden nicht mitgeschickt
        assert param.name in values
        if param.default is not None:
            expected = str(param.default) if param.kind == "enum" else param.default
            assert values[param.name] == expected

    # Nur so viele Miniaturen wie das Modell Referenzbilder annimmt
    enabled = [card.isEnabled() for card in window.reference_cards]
    assert enabled == [index < spec.max_images for index in range(len(enabled))]


def test_bool_params_carry_their_own_label(window):
    window.model_dropdown.setCurrentText("Wan 2.7 - Image")
    checkbox = window.param_widgets["thinking_mode"]
    assert isinstance(checkbox, QCheckBox)
    checkbox.setChecked(True)
    assert window._read_param_values()["thinking_mode"] is True


def test_generate_without_folder_does_not_start_worker(window):
    window.start_generation()
    assert window.worker is None
    assert not window._running
    assert window.status.text() == "Bitte zuerst einen Ordner wählen."


def test_toggling_c2pa_is_saved(window, config):
    window.remove_c2pa_checkbox.setChecked(False)
    assert AppConfig(config.config_path).remove_c2pa_data is False


def test_image_preview_shows_placeholder_and_has_busy_icon(window):
    assert window.image_preview.text() == "🗋"
    assert not window.image_preview._busy_icon.isNull(), "assets/gemini_symbol.png nicht geladen"


def test_aborting_a_run_stops_the_busy_animation(window):
    window.image_preview.start_busy()
    window._abort_generation("weg")
    assert not window.image_preview.is_busy()


def test_main_window_ui_provides_every_declared_widget(window):
    """Jeder objectName, den MainWindow erwartet, kommt aus main_window.ui — mit passender Klasse."""
    for name, expected_type in MainWindow.__annotations__.items():
        widget = getattr(window, name, None)
        assert widget is not None, f"{name} fehlt in ui/main_window.ui"
        assert isinstance(widget, expected_type), f"{name} ist {type(widget).__name__}"


def test_ui_margins_match_generate_button_room(window):
    """Die Ränder 16 in der .ui stehen für GenerateAiButton.ROOM."""
    from ui.controls import GenerateAiButton

    for layout in (window.param_row, window.thumb_row):
        margins = layout.contentsMargins()
        assert margins.left() == margins.right() == GenerateAiButton.ROOM


def test_prompt_and_preview_frames_share_top_line(window):
    """Die Rahmen von Prompt-Feld und Bildvorschau liegen oben auf einer Höhe."""
    from PyQt6.QtCore import QPoint

    window.resize(1600, 900)
    window.show()
    window.prompt.sync_geometry()
    prompt_frame_top = window.prompt.geometry().top() + window.prompt.ROOM_Y
    preview = window.image_preview
    preview_frame_top = preview.mapTo(window, QPoint(0, 0)).y() + preview.ROOM_Y
    assert prompt_frame_top == preview_frame_top


def test_reference_cards_get_upload_settings_from_config(qtbot, tmp_path):
    path = tmp_path / "config.ini"
    path.write_text(
        f"[Paths]\narchive_path = {tmp_path}\n"
        "[URLs]\nimgbb_upload_url = https://example.org/upload\ncredits_url = http://127.0.0.1:9/credit\n"
        "[Upload]\nupload_timeout_s = 120\n",
        encoding="utf-8",
    )
    main_window = MainWindow(AppConfig(path), BUILD_INFO)
    qtbot.addWidget(main_window)
    for card in main_window.reference_cards:
        client = card.upload_client()               # ohne upload_host: ImgBB
        assert isinstance(client, ImgBBClient)
        assert client.upload_endpoint == "https://example.org/upload"
        assert client.timeout == 120


def test_upload_error_is_shown_in_full(window):
    error = "Upload-Timeout: der Server hat nicht innerhalb von 30 s geantwortet.\nDatei: a.png (2.0 MB)"
    window._on_reference_upload_failed(2, error)
    assert window.status.text() == f"Upload Referenzbild 3 fehlgeschlagen: {error}"


def test_file_dialog_starts_in_archive_then_in_last_used_folder(window, monkeypatch, tmp_path):
    """Erstes Öffnen im Archivordner, danach — für alle Miniaturen — im Ordner des letzten Bildes."""
    from PyQt6.QtWidgets import QFileDialog

    from ui.controls import ReferenceCard

    # Kein echter Upload zu ImgBB im Test
    monkeypatch.setattr(ReferenceCard, "_start_upload", lambda self, path: None)

    other_folder = tmp_path / "anderswo"
    other_folder.mkdir()
    picture = other_folder / "bild.png"
    picture.write_bytes(b"")

    start_dirs = []
    answers = [str(picture), ""]        # 1. Dialog: Bild gewählt, 2. Dialog: abgebrochen

    def fake_dialog(parent, title, start_dir, filter_text):
        start_dirs.append(start_dir)
        return answers.pop(0), ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", fake_dialog)

    window.reference_cards[0].load_image_dialog()
    window.reference_cards[3].load_image_dialog()

    assert start_dirs == [str(window.archive_dir), str(other_folder)]
    # Abbrechen ändert nichts; alle sechs Miniaturen teilen sich den Ordner.
    assert {card.start_dir() for card in window.reference_cards} == {str(other_folder)}


# ----------------------------------------------------------------------
# Rechtsklick auf die Bildvorschau: "Bild im Explorer anzeigen"
# ----------------------------------------------------------------------

def test_explorer_command_quotes_path_with_spaces():
    from ui.ui import explorer_select_command

    command = explorer_select_command("Z:/Instagram/Ava Addams/ai/2026-12-07_10-00-00.png")
    assert command == r'explorer /select,"Z:\Instagram\Ava Addams\ai\2026-12-07_10-00-00.png"'


def test_image_menu_is_disabled_without_image(window, tmp_path):
    menu, action = window._build_image_menu()
    assert action.text() == "Bild im Explorer anzeigen"
    assert not action.isEnabled()

    window.last_image_path = str(tmp_path / "geloescht.png")   # Datei gibt es nicht (mehr)
    menu, action = window._build_image_menu()
    assert not action.isEnabled()


def test_image_menu_opens_explorer_with_image_selected(window, monkeypatch, tmp_path):
    import ui.ui

    picture = tmp_path / "mit Leerzeichen" / "bild.png"
    picture.parent.mkdir()
    picture.write_bytes(b"")
    window.last_image_path = str(picture)

    menu, action = window._build_image_menu()
    assert action.isEnabled()

    started = []
    monkeypatch.setattr(ui.ui.subprocess, "Popen", lambda command: started.append(command))
    window._show_last_image_in_explorer()
    assert started == [f'explorer /select,"{picture}"']


def test_explorer_failure_is_reported(window, monkeypatch, tmp_path):
    import ui.ui

    picture = tmp_path / "bild.png"
    picture.write_bytes(b"")
    window.last_image_path = str(picture)

    def fail(command):
        raise OSError("explorer.exe fehlt")

    monkeypatch.setattr(ui.ui.subprocess, "Popen", fail)
    window._show_last_image_in_explorer()
    assert window.status.text() == "Explorer konnte nicht geöffnet werden: explorer.exe fehlt"


def test_right_click_shows_menu_and_opens_explorer(window, qtbot, monkeypatch, tmp_path):
    """Rechtsklick -> Menü an der Mausposition -> Auswahl -> Explorer; das Bild öffnet sich nicht."""
    import ui.ui
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QContextMenuEvent
    from PyQt6.QtWidgets import QApplication, QMenu

    picture = tmp_path / "bild.png"
    picture.write_bytes(b"")
    window.last_image_path = str(picture)

    shown_at = []

    def choose_first_entry(menu, position):
        # Statt auf einen Klick zu warten (exec blockiert), den Eintrag wählen.
        shown_at.append(position)
        return menu.actions()[0]

    monkeypatch.setattr(QMenu, "exec", choose_first_entry)
    started = []
    monkeypatch.setattr(ui.ui.subprocess, "Popen", lambda command: started.append(command))

    preview = window.image_preview
    with qtbot.assertNotEmitted(preview.clicked):
        event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(40, 50))
        QApplication.sendEvent(preview, event)

    assert shown_at == [preview.mapToGlobal(QPoint(40, 50))]
    assert started == [f'explorer /select,"{picture}"']


# ----------------------------------------------------------------------
# Hoster der Referenzbilder: ImgBB oder imgdb.io (Rechtsklick auf eine Miniatur)
# ----------------------------------------------------------------------

def make_window_with(qtbot, tmp_path, upload_section: str, imgbb_key: str = "key") -> MainWindow:
    path = tmp_path / "config.ini"
    path.write_text(
        f"[Paths]\narchive_path = {tmp_path}\n"
        f"[API]\nnanobanana_api_key = key\nimgbb_api_key = {imgbb_key}\n"
        "[URLs]\ncredits_url = http://127.0.0.1:9/credit\n"
        f"[Upload]\n{upload_section}",
        encoding="utf-8",
    )
    main_window = MainWindow(AppConfig(path), BUILD_INFO)
    qtbot.addWidget(main_window)
    return main_window


def test_imgdb_from_config_gives_all_cards_an_imgdb_client(qtbot, tmp_path):
    main_window = make_window_with(qtbot, tmp_path, "upload_host = imgdb\nimgdb_ttl_s = 86400\n")
    clients = {id(card.upload_client()) for card in main_window.reference_cards}
    assert len(clients) == 1                                    # alle teilen sich einen
    client = main_window.reference_cards[0].upload_client()
    assert isinstance(client, ImgDBClient)
    assert client.ttl_s == 86_400
    assert client.upload_endpoint == "https://imgdb.io/api/v1/upload"


def menu_entries(menu) -> dict:
    """Text -> QAction des Rechtsklickmenüs, Untermenüs als "Titel/Eintrag"."""
    entries = {}
    for action in menu.actions():
        if action.menu() is not None:
            for sub in action.menu().actions():
                entries[f"{action.menu().title()}/{sub.text()}"] = sub
        elif not action.isSeparator():
            entries[action.text()] = action
    return entries


def test_all_cards_share_one_host_selection_with_the_config_ids(window):
    hosts = window.upload_hosts
    assert all(card.upload_hosts() is hosts for card in window.reference_cards)
    # Die Kennungen der Clients sind die Werte von upload_host in der config.ini.
    assert hosts.ids() == list(AppConfig.UPLOAD_HOSTS)


def test_cards_use_the_menu_of_the_library(window):
    """Kein eigenes Menü mehr: die Karte zeigt das aus qt_controls_pyrs."""
    from PyQt6.QtCore import Qt

    for card in window.reference_cards:
        assert card.contextMenuPolicy() == Qt.ContextMenuPolicy.DefaultContextMenu
    entries = menu_entries(window.reference_cards[0].context_menu())
    for text in ("Dieses Bild neu hochladen", "Alle Bilder neu hochladen", "URL kopieren"):
        assert text in entries
    assert entries["Hoster: ImgBB/ImgBB"].isChecked()
    assert not entries["Hoster: ImgBB/imgdb.io (Lebensdauer 1 h)"].isChecked()
    assert "Dieses Bild hochladen zu/imgdb.io (Lebensdauer 1 h)" in entries


def test_imgbb_without_key_is_locked_in_the_menu(qtbot, tmp_path):
    main_window = make_window_with(qtbot, tmp_path, "upload_host = imgdb\n", imgbb_key="")
    entries = menu_entries(main_window.reference_cards[0].context_menu())
    assert not entries["Hoster: imgdb.io (Lebensdauer 1 h)/ImgBB (kein API-Key)"].isEnabled()


def test_right_click_on_any_card_switches_all_cards_and_saves(window, config, monkeypatch):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QContextMenuEvent
    from PyQt6.QtWidgets import QApplication, QMenu

    # Eine schon hochgeladene Referenz behält ihre URL.
    window.reference_cards[1].upload_url = "https://i.ibb.co/alt.png"

    def choose_imgdb(menu, position):
        # Statt auf einen Klick zu warten (exec blockiert), den imgdb-Eintrag wählen.
        menu_entries(menu)["Hoster: ImgBB/imgdb.io (Lebensdauer 1 h)"].trigger()

    monkeypatch.setattr(QMenu, "exec", choose_imgdb)
    card = window.reference_cards[4]
    QApplication.sendEvent(card, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(10, 10)))

    assert all(isinstance(c.upload_client(), ImgDBClient) for c in window.reference_cards)
    assert AppConfig(config.config_path).upload_host == "imgdb"
    assert window.status.text().startswith("Referenzbilder werden ab jetzt zu imgdb.io (Lebensdauer 1 h)")
    assert window.reference_cards[1].upload_url == "https://i.ibb.co/alt.png"


def test_generation_needs_imgbb_key_only_for_imgbb(qtbot, tmp_path):
    imgdb_window = make_window_with(qtbot, tmp_path, "upload_host = imgdb\n", imgbb_key="")
    imgdb_window.start_generation()
    # Ohne Ordner bricht sie trotzdem ab — aber nicht wegen des fehlenden ImgBB-Keys.
    assert imgdb_window.status.text() == "Bitte zuerst einen Ordner wählen."

    other = tmp_path / "zweites"
    other.mkdir()
    imgbb_window = make_window_with(qtbot, other, "upload_host = imgbb\n", imgbb_key="")
    imgbb_window.start_generation()
    assert imgbb_window.status.text() == "IMGBB API-Key nicht gesetzt!"


# ----------------------------------------------------------------------
# Leiste der Referenzbilder: höchstens 6 sichtbar, so viele Plätze wie das Modell annimmt
# ----------------------------------------------------------------------

def test_reference_strip_shows_six_and_holds_the_largest_model_limit(window):
    from ui.ui import MAX_REFERENCE_IMAGES, REFERENCE_SLOTS

    assert REFERENCE_SLOTS == 6
    assert MAX_REFERENCE_IMAGES == max(spec.max_images for spec in MODELS)
    assert len(window.reference_cards) == MAX_REFERENCE_IMAGES
    assert len(window.reference_urls) == MAX_REFERENCE_IMAGES
    assert window.reference_strip.visible_count() == 6


def test_reference_strip_has_exactly_the_slots_of_the_model(window):
    for spec in MODELS:
        window.model_dropdown.setCurrentText(spec.display_name)
        assert window.reference_strip.shown_count() == spec.max_images, spec.display_name
        assert (window.reference_strip.max_offset() > 0) == (spec.max_images > 6)


def test_filled_slots_beyond_the_limit_stay_visible_but_locked(window, tmp_path, monkeypatch):
    from PyQt6.QtGui import QColor, QImage

    from ui.controls import ReferenceCard

    monkeypatch.setattr(ReferenceCard, "_start_upload", lambda self, path, client=None: False)
    picture = tmp_path / "ref.png"
    image = QImage(40, 30, QImage.Format.Format_RGB32)
    image.fill(QColor("#3366cc"))
    image.save(str(picture))

    window.model_dropdown.setCurrentText("Seedream 5.5 - Image to Image")     # 10 Referenzbilder
    window.reference_cards[8].set_image(str(picture))
    window.model_dropdown.setCurrentText("Qwen3 - Image to Image")            # 3 Referenzbilder
    shown = [i for i, card in enumerate(window.reference_cards) if not card.isHidden()]
    assert shown == [0, 1, 2, 8]
    assert not window.reference_cards[8].isEnabled()


# ----------------------------------------------------------------------
# Prompt-Feld: über das ganze Fenster, Schriftgröße in der config.ini
# ----------------------------------------------------------------------

def test_expanded_prompt_covers_the_window_and_hides_the_status(qtbot, window):
    window.show()
    qtbot.waitExposed(window)
    window.prompt.expand()
    qtbot.waitUntil(lambda: window.prompt.geometry() == window.rect(), timeout=2000)
    window.status.setText("Meldung im Hintergrund")
    assert not window.status.isVisible()

    window.prompt.collapse()
    qtbot.waitUntil(window.status.isVisible, timeout=2000)
    assert window.status.text() == "Meldung im Hintergrund"


def test_prompt_font_sizes_are_saved_and_restored(qtbot, window, config):
    window.prompt.font_size_changed.emit(False, 11)
    window.prompt.font_size_changed.emit(True, 20)
    window.close()                      # speichert sofort, ohne die Wartezeit
    saved = AppConfig(config.config_path)
    assert (saved.prompt_font_size_pt, saved.prompt_font_size_expanded_pt) == (11, 20)

    again = MainWindow(saved, BUILD_INFO)
    qtbot.addWidget(again)
    assert again.prompt.font_size(expanded=False) == 11
    assert again.prompt.font_size(expanded=True) == 20
    again.credits_worker and again.credits_worker.wait()
