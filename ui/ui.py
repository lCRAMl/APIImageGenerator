# ui.py
#
# Das Hauptfenster: Einstellungen und Prompt links, Bildvorschau rechts.
# Die eigentliche Arbeit (API, Download, C2PA) steckt in core/; das Fenster
# sammelt die Eingaben, startet den GenerationWorker und zeigt das Ergebnis.

import os
import subprocess
import winreg
from typing import Any

# Direkt aus load_ui: PyQt6.uic reicht loadUi nur intern weiter, was
# Pylance als "nicht exportiert" anmahnt.
from PyQt6.uic.load_ui import loadUi
from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtGui import QAction, QColor, QIcon, QPalette, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMenu, QSpinBox, QStyleFactory, QWidget,
)
from qt_controls_pyrs import (
    ImgBBClient, ImgDBClient, ReferenceStrip, StatusBar, UploadHosts, flash_taskbar,
)
from qt_splash import SplashConfig

from core.build_info import BuildInfo
from core.config import AppConfig, ConfigError
from core.kie_api import KieAPI
from core.models_registry import MODELS, ParamSpec, get_model_by_display_name
from core.paths import resource_path
from ui.controls import (
    Dropdown, FolderDropdown, GenerateAiButton, ImagePreview, OptionCheckBox,
    ParamDropdown, PromptBox, ReferenceCard,
)
from ui.splash import build_splash_config, show_splash
from ui.workers import CreditsWorker, GenerationWorker

# Aufbau des Fensters, bearbeitbar mit dem Qt Designer.
# Die Ränder links/rechts von param_row und thumb_row (16) entsprechen
# GenerateAiButton.ROOM: dem Rand, den Knöpfe, Auswahlfelder und das
# Prompt-Feld selbst für ihren Schein freihalten. So ragt links wie rechts
# nichts über den Generate-Knopf hinaus.
MAIN_WINDOW_UI = "ui/main_window.ui"

# Beschriftung des Generate-Knopfes während eines Durchgangs: erst Cancel;
# nach einem Klick darauf wird nur noch der laufende Auftrag abgewartet.
CANCEL_TEXT = "⊗ Cancel"
FINISHING_TEXT = "Finishing …"

# So lange nach der letzten Änderung der Schriftgröße wird sie gespeichert.
SAVE_DELAY_MS = 500

# Deckkraft des Rahmens um den Parameter-Bereich, 0 bis 255. Die
# Auswahlfelder stehen bei 0.5, also 128 — der Rahmen hier ist blasser.
PARAM_FRAME_ALPHA = 77

# Referenzbild-Miniaturen: so viele Plätze sind höchstens auf einmal zu sehen ...
REFERENCE_SLOTS = 6
# ... und so viele gibt es insgesamt: die größte Höchstzahl aller Modelle.
# Die Leiste zeigt davon so viele, wie das gewählte Modell annimmt
# (ReferenceStrip in qt_controls_pyrs).
MAX_REFERENCE_IMAGES = max(spec.max_images for spec in MODELS)


# ==========================
# Farbschema
# ==========================

def apply_windows_theme(app: QApplication) -> None:
    """Übernimmt den dunklen Modus von Windows, falls er eingeschaltet ist."""
    if not is_windows_dark_mode():
        return
    app.setStyle(QStyleFactory.create("Fusion"))
    apply_dark_palette(app)


def is_windows_dark_mode() -> bool:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return value == 0
    except OSError:
        return False


def apply_dark_palette(app: QApplication) -> None:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window,          QColor(30, 30, 30))
    palette.setColor(QPalette.ColorRole.WindowText,      Qt.GlobalColor.white)
    palette.setColor(QPalette.ColorRole.Base,            QColor(25, 25, 25))
    palette.setColor(QPalette.ColorRole.AlternateBase,   QColor(35, 35, 35))
    palette.setColor(QPalette.ColorRole.ToolTipBase,     Qt.GlobalColor.white)
    palette.setColor(QPalette.ColorRole.ToolTipText,     Qt.GlobalColor.white)
    palette.setColor(QPalette.ColorRole.Text,            Qt.GlobalColor.white)
    palette.setColor(QPalette.ColorRole.Button,          QColor(45, 45, 45))
    palette.setColor(QPalette.ColorRole.ButtonText,      Qt.GlobalColor.white)
    palette.setColor(QPalette.ColorRole.Highlight,       QColor(90, 140, 255))
    palette.setColor(QPalette.ColorRole.HighlightedText, Qt.GlobalColor.black)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button,     QColor(35, 35, 35))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(120, 120, 120))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text,       QColor(120, 120, 120))
    app.setPalette(palette)


# ==========================
# Hauptfenster
# ==========================

class MainWindow(QWidget):
    # Widgets und Layouts aus main_window.ui. loadUi() legt sie unter ihrem
    # objectName an; die Liste hier zeigt, was der Code von der .ui erwartet
    # (und gibt dem Editor die Typen). Wer im Designer einen objectName
    # ändert, muss ihn auch hier ändern — tests/test_ui.py prüft das.
    prompt_slot: QWidget             # Platzhalter, darüber schwebt self.prompt
    folder_row: QHBoxLayout
    folder_dropdown: FolderDropdown
    info_btn: GenerateAiButton
    model_dropdown: Dropdown
    param_frame: QFrame
    param_layout: QFormLayout        # Zeilen baut _on_model_changed()
    thumb_row: QHBoxLayout           # leer; die Referenzkarten kommen im Code dazu
    remove_c2pa_checkbox: OptionCheckBox
    auto_retry_checkbox: OptionCheckBox
    generate_btn: GenerateAiButton
    image_preview: ImagePreview
    status_slot: QWidget             # Platzhalter, darüber schwebt self.status
    credits_label: QLabel

    def __init__(self, config: AppConfig, build_info: BuildInfo) -> None:
        super().__init__()

        self.config = config
        self.archive_dir = config.archive_path
        self.build_info = build_info

        self.api = KieAPI(
            api_key=config.nanobanana_api_key or "",
            generate_url=config.generate_url,
            status_url=config.status_url,
            credits_url=config.credits_url,
        )
        self.imgbb_api_key = config.imgbb_api_key or ""
        self.callback_url  = config.callback_url
        self.last_image_path: str | None = None

        # Widgets des Parameter-Bereichs (Parametername -> Widget)
        self.param_widgets: dict[str, QWidget] = {}

        # Hintergrund-Threads; None, solange noch keiner gestartet wurde
        self.worker: GenerationWorker | None = None
        self.credits_worker: CreditsWorker | None = None

        # =====================================================
        # OBERFLÄCHE AUS DER .ui-DATEI
        # =====================================================
        # Layout, Größen, Schriften und feste Texte stehen in main_window.ui
        # (bearbeitbar mit dem Qt Designer). loadUi legt jedes Widget und
        # Layout unter seinem objectName an: self.generate_btn, self.thumb_row …
        loadUi(str(resource_path(MAIN_WINDOW_UI)), self)

        # Was nicht in der .ui stehen kann: Werte aus Konfiguration und Build,
        # Widgets mit eigenen Konstruktor-Argumenten, Signale.
        self.setWindowTitle(build_info.window_title)
        self.setWindowIcon(QIcon(str(resource_path("assets/gemini_icon.ico"))))

        # ---------- Prompt ----------
        # In der .ui steht nur der Platzhalter prompt_slot; das Feld selbst
        # schwebt darüber (wie die Statuszeile). Nur so kann es sich über das
        # Fenster ausfahren, ohne etwas zu verschieben.
        self.prompt = PromptBox(self.prompt_slot, self)
        self.prompt.setPlaceholderText("Prompt eingeben ...")
        # Ausgefahren deckt das Feld das ganze Fenster zu; Escape fährt es ein.
        self.prompt.set_expand_over(self)
        self.prompt.expanded_changed.connect(self._on_prompt_expanded)
        # Schriftgröße: Alt oder Strg + Mausrad, gemerkt in der config.ini.
        # Gespeichert wird erst, wenn das Mausrad kurz stillsteht.
        self.prompt.set_font_size(config.prompt_font_size_pt, expanded=False)
        self.prompt.set_font_size(config.prompt_font_size_expanded_pt, expanded=True)
        self.prompt.font_size_changed.connect(self._on_prompt_font_size_changed)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_DELAY_MS)
        self._save_timer.timeout.connect(self._save_config)

        # ---------- Ordnerauswahl + Info-Knopf ----------
        self.info_btn.setBusyText("ℹ")
        self.info_btn.clicked.connect(self._show_splash)

        # ---------- Modellauswahl ----------
        for spec in MODELS:
            self.model_dropdown.addItem(spec.display_name)
        self.model_dropdown.currentTextChanged.connect(self._on_model_changed)

        # ---------- Dynamischer Parameter-Bereich ----------
        # Rahmen nach Stylesheet, in der Textfarbe des Farbschemas: oben offen
        # (border-top: none), damit der Bereich unter dem Modellfeld beginnt,
        # und blasser als die Rahmen der Auswahlfelder. Der Selektor mit #
        # trifft nur diesen Rahmen, nicht die Felder darin.
        ink = self.palette().color(QPalette.ColorRole.ButtonText)
        self.param_frame.setStyleSheet(
            f"#param_frame {{ border: 1px solid "
            f"rgba({ink.red()}, {ink.green()}, {ink.blue()}, {PARAM_FRAME_ALPHA}); "
            f"border-top: none; }}"
        )
        # Die Zeilen von param_layout baut _on_model_changed() je Modell auf.

        # ---------- Referenzbilder ----------
        # Die Karten brauchen Index und Hoster, deshalb entstehen sie hier. Sie
        # liegen in einer scrollbaren Leiste in der leeren Reihe thumb_row: zu
        # sehen sind REFERENCE_SLOTS, die erste bündig mit dem linken, die
        # sechste mit dem rechten Rand des Generate-Knopfes. Nimmt das Modell
        # mehr Bilder an, lässt sich die Leiste weiterscrollen.
        self.reference_strip = ReferenceStrip(visible_count=REFERENCE_SLOTS)
        self.thumb_row.addWidget(self.reference_strip)
        self.reference_cards: list[ReferenceCard] = []
        # Bild-URL je Miniatur; None, solange dort kein Bild hochgeladen ist
        self.reference_urls: list[str | None] = [None] * MAX_REFERENCE_IMAGES

        # Wohin hochgeladen wird (ImgBB oder imgdb.io), steht in der config.ini.
        # Alle Miniaturen teilen sich diese eine Auswahl: der Rechtsklick auf
        # eine beliebige stellt alle um. Das Menü kommt aus qt_controls_pyrs
        # (neu hochladen, Hoster wählen, URL kopieren).
        self.upload_hosts = self._make_upload_hosts()
        self.upload_hosts.active_changed.connect(self._on_upload_host_changed)

        for index in range(MAX_REFERENCE_IMAGES):
            # Der Dateidialog geht beim ersten Mal im Archivordner auf, danach
            # im Ordner des zuletzt gewählten Bildes (_on_reference_selected).
            card = ReferenceCard(
                index, start_dir=str(self.archive_dir), upload_hosts=self.upload_hosts
            )
            card.cleared.connect(self._on_reference_cleared)
            card.image_selected.connect(self._on_reference_selected)
            card.uploaded.connect(self._on_reference_uploaded)
            card.upload_failed.connect(self._on_reference_upload_failed)
            self.reference_cards.append(card)
            self.reference_strip.add_thumb(card)

        # ---------- Schalter ----------
        self.remove_c2pa_checkbox.setChecked(config.remove_c2pa_data)
        self.remove_c2pa_checkbox.toggled.connect(self._on_remove_c2pa_toggled)
        # In Klammern steht, wie oft höchstens wiederholt wird (max_retries).
        self.auto_retry_checkbox.setText(f"Autoretry ({config.max_retries})")
        self.auto_retry_checkbox.setChecked(config.auto_retry)
        self.auto_retry_checkbox.setToolTip(
            f"Wiederholt die Generierung nach einem Fehler bis zu {config.max_retries}-mal "
            "(max_retries in der config.ini). ⊗ Cancel beendet die Wiederholungen nur "
            "für den laufenden Durchgang, der Haken bleibt."
        )
        self.auto_retry_checkbox.toggled.connect(self._on_auto_retry_toggled)

        # ---------- Generate-Knopf ----------
        self.generate_btn.setBusyText(CANCEL_TEXT)

        # ---------- Bildvorschau ----------
        # Ein Klick öffnet das zuletzt erzeugte Bild im Standardprogramm, ein
        # Rechtsklick zeigt ein Menü (Bild im Explorer anzeigen).
        # Während der Generierung pulsieren darüber die Gemini-Sterne.
        self.image_preview.setText("🗋")
        self.image_preview.setBusyIcon(QPixmap(str(resource_path("assets/gemini_symbol.png"))))
        self.image_preview.clicked.connect(self._on_image_clicked)
        self.image_preview.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.image_preview.customContextMenuRequested.connect(self._on_image_context_menu)

        # ---------- Statuszeile ----------
        # Statusanzeige schwebt über dem Platzhalter status_slot und klappt bei
        # langen Meldungen nach oben auf, statt das Fenster zu vergrößern.
        self.status = StatusBar(self.status_slot, self)
        self.status.setText("Idle")

        # =====================================================
        # ZUSTAND EINES DURCHGANGS
        # =====================================================
        self.generate_btn.clicked.connect(self._on_generate_clicked)

        # 1 = erster Versuch, 2 = erste Wiederholung, ...
        self._generation_attempt = 1
        # Läuft ein Durchgang (auch in der Wartezeit vor einer Wiederholung)?
        # Und wurde für ihn Cancel gedrückt?
        self._running = False
        self._cancelled = False
        # Wartezeit zwischen zwei automatischen Versuchen
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._run_generation)

        # Parameter-Bereich für das vorausgewählte Modell aufbauen
        self._on_model_changed(self.model_dropdown.currentText())

        self.load_archive_folders()
        QTimer.singleShot(300, self.refresh_credits_async)

    # ------------------------------------------------------------------
    # Dynamischer Parameter-Bereich
    # ------------------------------------------------------------------

    def _clear_param_layout(self) -> None:
        while self.param_layout.rowCount() > 0:
            self.param_layout.removeRow(0)
        self.param_widgets.clear()

    def _on_model_changed(self, display_name: str) -> None:
        """Baut den Parameter-Bereich für das ausgewählte Modell neu auf."""
        spec = get_model_by_display_name(display_name)
        if not spec:
            return

        self._clear_param_layout()

        for param in spec.params:
            widget = self._build_param_widget(param)
            self.param_widgets[param.name] = widget
            # Kästchen bringen ihre Beschriftung selbst mit, rechts daneben.
            label = "" if isinstance(widget, QCheckBox) else param.label
            self.param_layout.addRow(label, widget)

        # So viele Plätze, wie das Modell Bilder annimmt. Leere dahinter
        # blendet die Leiste aus, belegte sperrt sie (ihre Bilder bleiben).
        self.reference_strip.set_available(spec.max_images)

    @staticmethod
    def _build_param_widget(param: ParamSpec) -> QWidget:
        """Erzeugt für einen ParamSpec das passende Eingabefeld."""
        if param.kind == "enum":
            dropdown = ParamDropdown()
            for option in param.options:
                dropdown.addItem(str(option))
            if param.default is not None:
                index = dropdown.findText(str(param.default))
                if index >= 0:
                    dropdown.setCurrentIndex(index)
            return dropdown

        if param.kind == "bool":
            # Die Beschriftung steht rechts neben dem Kästchen, wie bei C2PA
            # und Autoretry — die Spalte links bleibt für diese Zeile leer.
            checkbox = OptionCheckBox(param.label)
            checkbox.setChecked(bool(param.default))
            return checkbox

        if param.kind == "int":
            spinbox = QSpinBox()
            spinbox.setRange(int(param.min_value), int(param.max_value))
            spinbox.setSingleStep(int(param.step) if param.step else 1)
            if param.default is not None:
                spinbox.setValue(int(param.default))
            return spinbox

        if param.kind == "float":
            spinbox = QDoubleSpinBox()
            spinbox.setRange(float(param.min_value), float(param.max_value))
            step = float(param.step) if param.step else 0.1
            spinbox.setSingleStep(step)
            spinbox.setDecimals(_decimals_for_step(step))
            if param.default is not None:
                spinbox.setValue(float(param.default))
            return spinbox

        # Alles andere: einfaches Textfeld (z.B. negative_prompt)
        line_edit = QLineEdit()
        if param.default is not None:
            line_edit.setText(str(param.default))
        return line_edit

    def _read_param_values(self) -> dict[str, Any]:
        """Liest die aktuellen Werte aller Felder im Parameter-Bereich."""
        values: dict[str, Any] = {}
        spec = get_model_by_display_name(self.model_dropdown.currentText())
        if not spec:
            return values

        for param in spec.params:
            widget = self.param_widgets.get(param.name)
            if widget is None:
                continue
            if isinstance(widget, QComboBox):
                values[param.name] = widget.currentText()
            elif isinstance(widget, QCheckBox):
                values[param.name] = widget.isChecked()
            elif isinstance(widget, QSpinBox):
                values[param.name] = int(widget.value())
            elif isinstance(widget, QDoubleSpinBox):
                values[param.name] = round(float(widget.value()), 4)
            elif isinstance(widget, QLineEdit):
                text = widget.text().strip()
                if text:
                    values[param.name] = text
        return values

    # ------------------------------------------------------------------
    # Splash
    # ------------------------------------------------------------------

    def _show_splash(self) -> None:
        try:
            splash_config = build_splash_config(self.config)
        except ValueError as exc:
            self.status.setText(f"[Splash] in config.ini ungültig ({exc}) – Standardwerte werden verwendet.")
            splash_config = SplashConfig()
        show_splash(self, splash_config, self.build_info)

    # ------------------------------------------------------------------
    # Ordnerauswahl
    # ------------------------------------------------------------------

    def load_archive_folders(self) -> None:
        """Füllt die Ordnerauswahl mit den Unterordnern des Archivordners."""
        self.folder_dropdown.clear()

        if not self.archive_dir.is_dir():
            self._disable_folder_selection(
                "⚠ Archivordner nicht gefunden",
                f"Archivordner nicht gefunden: {self.archive_dir} -> Bitte in config.ini anpassen!",
            )
            return

        try:
            folders = [entry for entry in self.archive_dir.iterdir() if entry.is_dir()]
        except OSError as exc:
            self._disable_folder_selection(
                "⚠ Archivordner nicht lesbar",
                f"Archivordner nicht lesbar: {self.archive_dir} ({exc})",
            )
            return

        if not folders:
            self._disable_folder_selection(
                "⚠ Keine Ordner vorhanden",
                f"Keine Unterordner in: {self.archive_dir} -> Bitte mindestens einen Ordner anlegen!",
            )
            return

        self.folder_dropdown.setEnabled(True)
        self.folder_dropdown.setPlaceholderText("WÄHLE EINEN ORDNER")
        for folder in folders:
            self.folder_dropdown.addItem(folder.name)
        # Noch nichts gewählt: der Platzhalter steht in der Leiste.
        self.folder_dropdown.setCurrentIndex(-1)

    def _disable_folder_selection(self, dropdown_text: str, status_text: str) -> None:
        """Ohne Zielordner ist keine Generierung möglich."""
        self.folder_dropdown.addItem(dropdown_text)
        self.folder_dropdown.setEnabled(False)
        self.generate_btn.setEnabled(False)
        self.status.setText(status_text)

    def blink_folder_dropdown(self) -> None:
        """Zeigt, dass der Ordner fehlt: Meldung unten, der Rahmen blinkt rot.

        Ist das Prompt-Feld ausgefahren, deckt es die Ordnerauswahl zu. Dann
        fährt es erst ein; geblinkt wird, sobald die Auswahl zu sehen ist.
        """
        self.status.setText("Bitte zuerst einen Ordner wählen.")
        # Ein Stylesheet wirkt auf das selbstgezeichnete Feld nicht — dafür
        # lässt es seinen Rahmen selbst rot blinken.
        if not self.prompt.is_expanded():
            self.folder_dropdown.flash()
            return
        self.prompt.collapse()
        QTimer.singleShot(self.prompt.GROW_MS, self.folder_dropdown.flash)

    # ------------------------------------------------------------------
    # Generierung
    #
    # Ein Durchgang besteht aus einem Versuch und — mit Autoretry — bis zu
    # max_retries Wiederholungen. Solange er läuft, ist der Generate-Knopf
    # der Cancel-Knopf.
    # ------------------------------------------------------------------

    def _on_generate_clicked(self) -> None:
        """Derselbe Knopf startet und bricht ab — je nachdem, ob etwas läuft."""
        if self._running:
            self.cancel_generation()
        else:
            self.start_generation()

    def start_generation(self) -> None:
        """Startet einen neuen Durchgang: einen Versuch und, falls nötig, Wiederholungen."""
        self._retry_timer.stop()
        self._generation_attempt = 1
        self._cancelled = False
        self._run_generation()

    def cancel_generation(self) -> None:
        """Cancel: für diesen Durchgang keine Wiederholung mehr.

        Der laufende Auftrag wird nicht abgebrochen — er läuft bei der API
        ohnehin weiter. Es wird gewartet, bis er ein Bild oder einen Fehler
        liefert; danach ist Schluss. Das Autoretry-Kästchen bleibt, wie es ist.
        """
        if self._retry_timer.isActive():
            # Zwischen zwei Versuchen läuft kein Auftrag — also sofort Schluss.
            self._abort_generation("Wiederholung abgebrochen.")
            return
        self._cancelled = True
        self.generate_btn.setEnabled(False)
        self.generate_btn.setBusyText(FINISHING_TEXT)
        self.status.setText(
            "Abgebrochen – keine Wiederholung mehr, warte noch auf das Ergebnis "
            "des laufenden Auftrags ..."
        )

    def _run_generation(self) -> None:
        """Führt einen einzelnen Generierungsversuch aus."""
        self._set_generate_btn_loading()

        if not self.api.api_key:
            self._abort_generation("API-Key nicht gesetzt!")
            return
        # Nur ImgBB braucht einen Key; imgdb.io lädt ohne.
        if self.config.upload_host == AppConfig.UPLOAD_HOST_IMGBB and not self.imgbb_api_key:
            self._abort_generation("IMGBB API-Key nicht gesetzt!")
            return

        if not self.folder_dropdown.isEnabled() or self.folder_dropdown.currentIndex() < 0:
            self.blink_folder_dropdown()
            self._abort_generation()
            return
        target_folder = self.archive_dir / self.folder_dropdown.currentText() / "ai"

        spec = get_model_by_display_name(self.model_dropdown.currentText())
        if not spec:
            self._abort_generation("Unbekanntes Modell ausgewählt")
            return

        # Der vorige Worker hat sein Ergebnis schon gemeldet, kann aber noch
        # im Beenden sein. Ein QThread darf nicht gelöscht werden, solange er
        # läuft — also kurz warten, bevor er ersetzt wird.
        if self.worker is not None:
            self.worker.wait()

        self.worker = GenerationWorker(
            api                = self.api,
            model_spec         = spec,
            prompt             = self.prompt.toPlainText(),
            reference_urls     = list(self.reference_urls),
            param_values       = self._read_param_values(),
            callback_url       = self.callback_url,
            target_folder      = target_folder,
            remove_c2pa        = self.remove_c2pa_checkbox.isChecked(),
            download_attempts  = self.config.download_attempts,
            download_timeout_s = self.config.download_timeout_s,
        )
        self.worker.status.connect(self._on_worker_status)
        self.worker.succeeded.connect(self._on_generation_succeeded)
        self.worker.failed.connect(self._on_generation_failed)

        self.image_preview.start_busy()
        self.worker.start()

    def _on_worker_status(self, text: str) -> None:
        if self._generation_attempt > 1:
            text = f"[Wiederholung {self._generation_attempt - 1}/{self.config.max_retries}] {text}"
        if self._cancelled:
            text = f"[Abgebrochen, letzter Auftrag] {text}"
        self.status.setText(text)

    def _on_generation_succeeded(self, image_path: str) -> None:
        self.image_preview.stop_busy()
        self._reset_generate_btn()
        flash_taskbar(int(self.winId()))
        self.last_image_path = image_path

        # Die Vorschau passt das Bild selbst in ihren Rahmen ein.
        self.image_preview.setPixmap(QPixmap(image_path))
        self.status.setText("Fertig")
        self.refresh_credits_async()

    def _on_generation_failed(self, message: str) -> None:
        """Wiederholt die Generierung — höchstens max_retries-mal, nach Cancel nicht mehr."""
        max_retries = self.config.max_retries
        retries_done = self._generation_attempt - 1
        retry = (
            self.auto_retry_checkbox.isChecked()
            and not self._cancelled
            and retries_done < max_retries
        )
        if retry:
            delay_s = max(1, self.config.retry_delay_s)
            self._generation_attempt += 1
            self.status.setText(
                f"Fehler: {message} – Wiederholung {retries_done + 1}/{max_retries} "
                f"in {delay_s} s ..."
            )
            self._retry_timer.start(delay_s * 1000)
            return

        if self._cancelled:
            text = f"Fehler: {message} (abgebrochen, keine Wiederholung)"
        elif self.auto_retry_checkbox.isChecked():
            text = f"Fehler nach {max_retries} Wiederholungen: {message}"
        else:
            text = f"Fehler: {message}"
        self._abort_generation(text)
        flash_taskbar(int(self.winId()))

    def _abort_generation(self, message: str = "") -> None:
        """Beendet den Durchgang inkl. einer wartenden Wiederholung."""
        self._retry_timer.stop()
        self.image_preview.stop_busy()
        self._reset_generate_btn()
        if message:
            self.status.setText(message)

    def _set_generate_btn_loading(self) -> None:
        # Der Knopf bleibt klickbar — solange der Durchgang läuft, ist er Cancel.
        self._running = True
        self.generate_btn.setEnabled(True)
        self.generate_btn.start_busy(CANCEL_TEXT)

    def _reset_generate_btn(self) -> None:
        self._running = False
        self._cancelled = False
        self.generate_btn.stop_busy()
        self.generate_btn.setEnabled(True)

    # ------------------------------------------------------------------
    # Schalter (werden sofort in der config.ini gespeichert)
    # ------------------------------------------------------------------

    def _on_remove_c2pa_toggled(self, checked: bool) -> None:
        self.config.remove_c2pa_data = checked
        self._save_config()

    def _on_auto_retry_toggled(self, checked: bool) -> None:
        # Läuft gerade eine Wartezeit, wird die Wiederholung sofort abgebrochen.
        if not checked and self._retry_timer.isActive():
            self._abort_generation("Automatische Wiederholung gestoppt.")
            flash_taskbar(int(self.winId()))

        self.config.auto_retry = checked
        self._save_config()

    def _on_prompt_font_size_changed(self, expanded: bool, size: int) -> None:
        if expanded:
            self.config.prompt_font_size_expanded_pt = size
        else:
            self.config.prompt_font_size_pt = size
        self._save_timer.start()

    def _on_prompt_expanded(self, expanded: bool) -> None:
        """Blendet die Statuszeile aus, solange das Prompt-Feld das Fenster zudeckt.

        Sie holt sich bei jeder Meldung nach vorne und läge sonst mitten im Feld.
        Die letzte Meldung steht nach dem Einfahren wieder da.
        """
        if expanded:
            self.status.hide()
            return
        QTimer.singleShot(self.prompt.GROW_MS, self._show_status_again)

    def _show_status_again(self) -> None:
        if not self.prompt.is_expanded():       # inzwischen wieder ausgefahren?
            self.status.show()

    def _save_config(self) -> None:
        try:
            self.config.save()
        except ConfigError as exc:
            self.status.setText(f"Einstellung konnte nicht gespeichert werden: {exc}")

    # ------------------------------------------------------------------
    # Referenzbilder
    # ------------------------------------------------------------------

    def _on_reference_cleared(self, index: int) -> None:
        self.reference_urls[index] = None

    def _on_reference_selected(self, index: int, path: str) -> None:
        """Alle Miniaturen öffnen den Dialog künftig im Ordner dieses Bildes.

        Gilt nur bis zum Beenden; nach dem nächsten Start beginnt der Dialog
        wieder im Archivordner aus der config.ini.
        """
        folder = os.path.dirname(path)
        for card in self.reference_cards:
            card.setStartDir(folder)

    def _on_reference_uploaded(self, index: int, url: str) -> None:
        self.reference_urls[index] = url

    def _on_reference_upload_failed(self, index: int, error: str) -> None:
        # error ist mehrzeilig: erste Zeile die Ursache, darunter Datei, Ziel,
        # Zeitlimit, Dauer und technische Ausnahme. Die Statuszeile klappt
        # dafür auf; ein Klick darauf öffnet sie erneut.
        self.status.setText(f"Upload Referenzbild {index + 1} fehlgeschlagen: {error}")

    # ------------------------------------------------------------------
    # Hoster für die Referenzbilder (Rechtsklick auf eine Miniatur)
    # ------------------------------------------------------------------

    def _make_upload_hosts(self) -> UploadHosts:
        """Die Hoster aus der config.ini; aktiv ist der dort gewählte.

        Die Kennungen der Clients ("imgbb", "imgdb") sind dieselben wie die
        Werte von upload_host in der config.ini.
        """
        imgbb = ImgBBClient(
            self.imgbb_api_key,
            timeout=self.config.upload_timeout_s,
            upload_endpoint=self.config.imgbb_upload_url,
        )
        imgdb = ImgDBClient(
            ttl_s=self.config.imgdb_ttl_s,
            timeout=self.config.upload_timeout_s,
            upload_endpoint=self.config.imgdb_upload_url,
        )
        # Im Menü steht die Lebensdauer gleich dabei.
        lifetime = ImgDBClient.TTL_CHOICES[self.config.imgdb_ttl_s]
        imgdb.HOST_NAME = f"imgdb.io (Lebensdauer {lifetime})"
        return UploadHosts([imgbb, imgdb], active=self.config.upload_host, parent=self)

    def _on_upload_host_changed(self, host: str) -> None:
        """Per Rechtsklick gewählt: in der config.ini merken und melden."""
        self.config.upload_host = host
        self._save_config()
        name = self.upload_hosts.client(host).HOST_NAME
        self.status.setText(
            f"Referenzbilder werden ab jetzt zu {name} hochgeladen. "
            "Schon hochgeladene Bilder bleiben, wo sie sind."
        )

    # ------------------------------------------------------------------
    # Credits
    # ------------------------------------------------------------------

    def refresh_credits_async(self) -> None:
        if self.credits_worker is not None and self.credits_worker.isRunning():
            return
        self.credits_label.setText("💰 ...")
        self.credits_worker = CreditsWorker(self.api)
        self.credits_worker.result.connect(self._on_credits_received)
        self.credits_worker.start()

    def _on_credits_received(self, balance: float) -> None:
        self.credits_label.setText("💰 ?" if balance < 0 else f"💰 {int(balance)}")

    # ------------------------------------------------------------------
    # Sonstiges
    # ------------------------------------------------------------------

    def _last_image_exists(self) -> bool:
        """Gibt es ein zuletzt erzeugtes Bild, und liegt es noch auf der Platte?"""
        return bool(self.last_image_path) and os.path.exists(self.last_image_path)

    def _on_image_clicked(self) -> None:
        """Öffnet das zuletzt erzeugte Bild im Standardprogramm von Windows."""
        if not self._last_image_exists():
            return
        try:
            os.startfile(self.last_image_path)
        except OSError as exc:
            self.status.setText(f"Bild konnte nicht geöffnet werden: {exc}")

    def _build_image_menu(self) -> tuple[QMenu, QAction]:
        """Das Rechtsklick-Menü der Bildvorschau.

        Ohne Bild (noch keins erzeugt oder inzwischen gelöscht) ist der
        Eintrag ausgegraut.
        """
        menu = QMenu(self)
        show_in_explorer_action = menu.addAction("Bild im Explorer anzeigen")
        show_in_explorer_action.setEnabled(self._last_image_exists())
        return menu, show_in_explorer_action

    def _on_image_context_menu(self, position: QPoint) -> None:
        menu, show_in_explorer_action = self._build_image_menu()
        chosen = menu.exec(self.image_preview.mapToGlobal(position))
        if chosen is show_in_explorer_action:
            self._show_last_image_in_explorer()

    def _show_last_image_in_explorer(self) -> None:
        """Öffnet ein neues Explorer-Fenster im Ordner des Bildes, das Bild markiert."""
        if not self._last_image_exists():
            return
        try:
            show_in_explorer(self.last_image_path)
        except OSError as exc:
            self.status.setText(f"Explorer konnte nicht geöffnet werden: {exc}")

    def closeEvent(self, event) -> None:
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_config()
        super().closeEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # resizeEvent kommt schon während __init__, bevor die schwebenden
        # Widgets existieren.
        if hasattr(self, "prompt"):
            self.prompt.sync_geometry()
        if hasattr(self, "status"):
            self.status.sync_geometry()


def _decimals_for_step(step: float) -> int:
    """Nachkommastellen eines Zahlenfelds, passend zur Schrittweite."""
    if step >= 1:
        return 0
    if step >= 0.1:
        return 1
    if step >= 0.01:
        return 2
    return 3


def explorer_select_command(path: str) -> str:
    """Befehlszeile, die den Explorer im Ordner der Datei öffnet und sie markiert.

    explorer.exe erwartet "/select," und den Pfad direkt dahinter, den Pfad in
    Anführungszeichen (Ordnernamen mit Leerzeichen) und mit Backslashes.
    """
    return f'explorer /select,"{os.path.normpath(path)}"'


def show_in_explorer(path: str) -> None:
    """Öffnet ein neues Explorer-Fenster mit der Datei markiert.

    Als fertige Befehlszeile übergeben, nicht als Liste: Python würde sonst
    "/select,Pfad" als Ganzes in Anführungszeichen setzen, und der Explorer
    erkennt den Pfad dann nicht. explorer.exe meldet auch bei Erfolg den
    Rückgabewert 1 — deshalb wird nicht darauf gewartet.

    Raises:
        OSError: wenn explorer.exe nicht gestartet werden kann.
    """
    subprocess.Popen(explorer_select_command(path))
