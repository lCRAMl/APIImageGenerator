# APIImageGenerator

Windows-Desktopprogramm (PyQt6), das über eine kie.ai-kompatible API Bilder
erzeugt. Prompt und Referenzbilder (per ImgBB oder imgdb.io hochgeladen) gehen an
das gewählte Modell; das Ergebnis wird im gewählten Archivordner gespeichert,
auf Wunsch ohne C2PA-Metadaten.

Für Referenzbilder gibt es so viele Plätze, wie das gewählte Modell annimmt (1
bis 16). Sechs sind auf einmal zu sehen; bei mehr lässt sich die Leiste scrollen:
eine Miniatur anklicken und ziehen, Mausrad, oder ein Klick auf das Dreieck, das
am Rand unter der Maus erscheint (zwei Miniaturen je Klick).

Ein Klick auf eine Leiste mit Pfeil im Prompt-Feld vergrößert es über das ganze
Fenster; ein zweiter Klick oder Esc macht es wieder klein, der Text bleibt. Alt
oder Strg + Mausrad ändert die Schriftgröße, für klein und groß getrennt; Strg+0
stellt den Standard wieder her. Vergrößert öffnet Strg+F eine Suche (Enter weiter,
Umschalt+Enter zurück); Esc schließt dann erst die Suche, danach das Feld.

## Projektstruktur

```
APIImageGenerator.py     Einstiegspunkt: Konfiguration laden, Qt starten, Fenster zeigen
AUTOBUILD.py             Baut die EXE mit PyInstaller (schreibt build_version.py)

core/                    Programmlogik, ohne GUI
  config.py              config.ini lesen/schreiben (AppConfig)
  paths.py               Pfade zu config.ini und Ressourcen (Quellcode vs. EXE)
  build_info.py          Name, Version, Commit (aus build_version.py)
  models_registry.py     Unterstützte Modelle und ihre Parameter
  kie_api.py             API-Client und Auswertung der API-Antworten
  generation.py          Ein Durchlauf: Task anlegen, warten, herunterladen, speichern
  c2pa_cleaner.py        C2PA-Metadaten erkennen und entfernen

ui/                      Qt-Oberfläche
  main_window.ui         Aufbau des Hauptfensters (Qt Designer)
  ui.py                  Hauptfenster (MainWindow): lädt main_window.ui, Abläufe, Farbschema
  controls.py            Bedienelemente aus qt-controls-pyrs, für dieses Programm eingestellt
                         (auch die Bildvorschau ImagePreview mit Warte-Animation)
  splash.py              Splash hinter dem ℹ-Knopf (Paket qt_splash)
  workers.py             Hintergrund-Threads für Generierung und Guthaben

assets/                  Icon, Stern-Symbol
docs/                    API-Referenz der Modelle (kie.ai)
tests/                   pytest-Tests
```

`core/` importiert nichts aus `ui/` und kein Qt. Neue Logik gehört dorthin und
lässt sich ohne Fenster testen.

## Einrichten

```
git clone https://github.com/lCRAMl/APIImageGenerator.git
cd APIImageGenerator
pip install -r requirements-dev.txt
```

Die eigenen Pakete liegen als eigene Projekte neben diesem und werden für die
Entwicklung editierbar installiert (Änderungen wirken sofort):

```
pip install -e ..\QtControlsPyRS                  # qt_controls_pyrs: Bedienelemente
pip install -e ..\SplashScreenPython              # qt_splash: Splash-Screen
pip install -e ..\SplashScreenStudio --no-deps    # nur für AUTOBUILD: Splash-Text ins Video rechnen
```

Das Splash-Video `assets\splashvid\splash_AlysonHannigan.webp` und das
Splash-Projekt daneben (`splash_AlysonHannigan.splash.json`) liegen im
Programm, sind aber zu groß für git: In einem frischen Checkout dorthin
kopieren. Welches Video, steht in `ui/splash.py`.

Das Projekt beschreibt die Fläche im Video (das Schild des Pokals) und wie der
Text darauf aussieht (Schrift, Gravur, Licht). Hergestellt und bearbeitet wird
es mit [SplashScreenStudio](https://github.com/lCRAMl/SplashScreenStudio):

```
splash-studio assets\splashvid\splash_AlysonHannigan.webp
```

Beim Start aus dem Quellcode zeichnet der Splash den Text zur Laufzeit; er
folgt der Fläche. In der EXE ist er beim Build ins Video gerechnet (siehe Build).

## Konfiguration (`config.ini`)

Beim Start aus dem Quellcode liegt sie im Projektordner, bei der EXE neben der
EXE. So läuft die EXE in jedem Ordner, in den man sie kopiert. `AUTOBUILD.py`
kopiert beim Bauen die `config.ini` aus dem Projektordner nach `output/` und
ersetzt die dort vorhandene. Fehlt sie, legt das Programm beim ersten Start
eine mit Standardwerten an. Sie enthält die API-Keys im Klartext und ist
deshalb nicht im Repository.

| Abschnitt    | Schlüssel                                              | Bedeutung                                            |
|--------------|--------------------------------------------------------|------------------------------------------------------|
| `[Paths]`    | `archive_path`                                         | Archivordner; seine Unterordner stehen zur Auswahl   |
| `[API]`      | `nanobanana_api_key`, `imgbb_api_key`                  | Keys für kie.ai und ImgBB                            |
| `[URLs]`     | `generate_url`, `status_url`, `credits_url`, `callback_url` | Endpunkte der API                               |
|              | `imgbb_upload_url`, `imgdb_upload_url`                 | Upload-Adressen für die Referenzbilder (ImgBB, imgdb.io) |
| `[Options]`  | `remove_c2pa_data`, `auto_retry`, `retry_delay_s`, `max_retries` | Schalter und Autoretry                     |
|              | `prompt_font_size_pt`, `prompt_font_size_expanded_pt`  | Schriftgröße im Prompt-Feld, klein und vergrößert (6 bis 48, 0 = Standard) |
| `[Download]` | `download_attempts`, `download_timeout_s`              | Versuche und Zeitlimit je Download                   |
| `[Upload]`   | `upload_timeout_s`                                     | Zeitlimit je Netzwerkschritt beim Hochladen der Referenzbilder (Standard 30 s) |
|              | `upload_host`                                          | `imgbb` oder `imgdb`; umschaltbar per Rechtsklick auf eine Miniatur |
|              | `imgdb_ttl_s`                                          | Lebensdauer der Bilder bei imgdb.io in Sekunden (Standard 3600 = 1 h) |
| `[Splash]`   | `font_family`, `font_size_pt`, `text_color`, `outline_color` | Schrift im Splash; leere Schriftart = Systemschrift, Farben als `#rrggbb` |

Die Bilder landen in `<archive_path>/<gewählter Ordner>/ai/` als
`JJJJ-MM-TT_hh-mm-ss.<endung>`, daneben der Prompt als `.txt`.

Erlaubte Werte für `imgdb_ttl_s` (laut imgdb.io): 3600 (1 h), 7200 (2 h),
18000 (5 h), 43200 (12 h), 86400 (24 h), 259200 (72 h), 604800 (7 Tage),
1209600 (14 Tage), 2592000 (30 Tage), 7776000 (90 Tage), 0 (läuft nie ab).
Ein anderer Wert wird durch 3600 ersetzt. Eine Miniatur behält ihre URL und
nutzt sie bei jeder weiteren Generierung erneut — ist das Bild bei imgdb.io
abgelaufen, per Rechtsklick „Dieses Bild neu hochladen“ oder „Alle Bilder neu
hochladen“.

Der Rechtsklick auf eine Miniatur bietet außerdem „Hochladen zu ▸“ (nur dieses
Mal zu einem anderen Hoster), „Hoster ▸“ (gilt für alle Miniaturen und wird als
`upload_host` gespeichert) und „URL kopieren“. Das Menü kommt aus
qt-controls-pyrs; ImgBB ist darin gesperrt, solange `imgbb_api_key` fehlt.

## Starten

```
python APIImageGenerator.py
```

## Fenster im Qt Designer bearbeiten

Layout, Größen, Schriften und feste Texte des Hauptfensters stehen in
`ui/main_window.ui`. `MainWindow` lädt die Datei bei jedem Start mit `loadUi`;
eine Änderung im Designer gilt also beim nächsten Start, ohne Umwandlungsschritt.

```
...\site-packages\PySide6\designer.exe ui\main_window.ui
```

Der Designer aus PySide6 bearbeitet die Datei; geladen wird sie von PyQt6.

- Die eigenen Widgets (`GenerateAiButton`, `Dropdown`, `FolderDropdown`,
  `OptionCheckBox`, `ImagePreview`) sind im Designer *promoted widgets* aus
  `ui.controls`. Er zeigt sie als ihre Qt-Grundform (QPushButton, QComboBox …);
  wie sie wirklich aussehen, sieht man erst im laufenden Programm.
  `ImagePreview` ist als schlichtes QWidget eingetragen: Text, Bild und
  Warte-Symbol setzt `ui.py`.
- Im Code entstehen weiterhin: das schwebende Prompt-Feld (über `prompt_slot`),
  die Statuszeile (über `status_slot`) und die Referenzkarten (in der
  leeren Reihe `thumb_row`), weil sie Angaben brauchen, die der Designer nicht
  kennt. Ebenso alles, was aus `config.ini` kommt (Haken, Autoretry-Text).
- Die Ränder 16 links/rechts von `param_row` und `thumb_row` entsprechen
  `GenerateAiButton.ROOM`.
- **objectNames nicht umbenennen**, ohne die Liste oben in `MainWindow`
  anzupassen; `tests/test_ui.py` meldet fehlende oder falsch typisierte
  Widgets.

## Tests

```
python -m pytest
```

Die GUI-Tests laufen ohne sichtbares Fenster (Qt-Plattform `offscreen`).

## Build

```
python AUTOBUILD.py
```

Erzeugt `output/APIImageGenerator_<git-version>.exe`, kopiert die `config.ini`
aus dem Projektordner daneben und legt eine Startmenü-Verknüpfung an. Die
Version kommt aus `git describe --tags`. Das Splash-Video kommt mit dem
Ordner `assets` in die EXE.

**Splash-Text im Video:** Vor PyInstaller rechnet `AUTOBUILD.py` den Text des
Splash (Name, Version, Build-Zeit, Commit, genau wie ihn die EXE zeigt) mit
dem Splash-Projekt auf das Schild im Video (SplashScreenStudio, ca. 15–20 s)
und packt das Ergebnis als Overlay neben das Video in die EXE. Das Video
selbst bleibt unverändert.

Geht das nicht (Projekt fehlt, keine Text-/Look-Einstellungen darin, Text
passt nicht, SplashScreenStudio nicht installiert), **bricht der Build ab**,
bevor etwas geschrieben wird. Ausprobieren ohne Build: im Splash Studio,
Tab „Splash“, „Testlauf wie AUTOBUILD“ (F6). Bewusst ohne gerechneten Text
bauen:

```
python AUTOBUILD.py --allow-no-overlay
```

Dann zeichnet der Splash in der EXE den Text zur Laufzeit, wie beim Start aus
dem Quellcode.

## Ein neues Modell hinzufügen

Einen `ModelSpec`-Eintrag in `core/models_registry.py` ergänzen. Der
Parameter-Bereich im Fenster baut sich daraus von selbst auf; die Feldnamen
stehen in der API-Referenz unter `docs/`.
