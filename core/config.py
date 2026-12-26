# config.py

from __future__ import annotations

import configparser
import logging
from pathlib import Path

from core.paths import config_file_path

logger = logging.getLogger(__name__)


class ConfigError(Exception):
    """Wird geworfen, wenn die Konfigurationsdatei nicht gelesen oder geschrieben werden kann."""


class AppConfig:
    SECTION_PATHS = "Paths"
    SECTION_API = "API"
    SECTION_URLS = "URLs"
    SECTION_OPTIONS = "Options"
    SECTION_DOWNLOAD = "Download"
    SECTION_UPLOAD = "Upload"
    SECTION_SPLASH = "Splash"

    # ==============================
    # Default-Werte
    # ==============================
    DEFAULT_ARCHIVE_PATH: Path = Path.home() / "Pictures" / "Instagram"
    DEFAULT_NANOBANANA_KEY: str = ""
    DEFAULT_IMGBB_KEY: str = ""
    DEFAULT_REMOVE_C2PA_DATA: bool = True
    DEFAULT_AUTO_RETRY: bool = False
    DEFAULT_RETRY_DELAY_S: int = 5
    DEFAULT_MAX_RETRIES: int = 3
    # Schriftgröße im Prompt-Feld in pt, klein und ausgefahren; 0 = Standard.
    DEFAULT_PROMPT_FONT_SIZE_PT: int = 0
    DEFAULT_PROMPT_FONT_SIZE_EXPANDED_PT: int = 0
    DEFAULT_DOWNLOAD_ATTEMPTS: int = 3
    DEFAULT_DOWNLOAD_TIMEOUT_S: int = 60
    # Zeitlimit beim Hochladen der Referenzbilder, je Netzwerkschritt
    # (Verbinden, Senden, Antwort abwarten). Bei großen Bildern erhöhen.
    DEFAULT_UPLOAD_TIMEOUT_S: int = 30

    # Wohin die Referenzbilder hochgeladen werden. Umschalten per Rechtsklick
    # auf eine Miniatur; die Wahl wird hier gespeichert.
    UPLOAD_HOST_IMGBB: str = "imgbb"      # braucht imgbb_api_key
    UPLOAD_HOST_IMGDB: str = "imgdb"      # imgdb.io: kein Key, dafür Lebensdauer
    UPLOAD_HOSTS: tuple[str, ...] = (UPLOAD_HOST_IMGBB, UPLOAD_HOST_IMGDB)
    DEFAULT_UPLOAD_HOST: str = UPLOAD_HOST_IMGBB

    # Lebensdauer der Bilder bei imgdb.io in Sekunden. Nur diese Werte erlaubt
    # (laut imgdb.io-Doku; 0 = läuft nie ab). Ein Bild, das abgelaufen ist,
    # kann bei einer späteren Generierung nicht mehr als Referenz dienen.
    IMGDB_TTL_CHOICES_S: tuple[int, ...] = (
        3_600, 7_200, 18_000, 43_200, 86_400, 259_200,
        604_800, 1_209_600, 2_592_000, 7_776_000, 0,
    )
    DEFAULT_IMGDB_TTL_S: int = 3_600       # 1 h

    # Text im Splash (ℹ-Knopf). Leere Schriftart = Standardschrift des Systems.
    # Farben als "#rrggbb" oder Qt-Farbname ("white", "black" ...).
    DEFAULT_SPLASH_FONT_FAMILY: str = "Aptos"  # AptoSans-Regular.ttf im SplashScreenPython-Projekt
    DEFAULT_SPLASH_FONT_SIZE_PT: int = 18
    DEFAULT_SPLASH_TEXT_COLOR: str = "#000000"
    DEFAULT_SPLASH_OUTLINE_COLOR: str = "#ffffff"

    # Dummy-Defaults für URLs. Beim ersten Start werden diese in die config.ini
    # geschrieben und sollen vom Nutzer manuell angepasst werden.
    DEFAULT_GENERATE_URL: str = "https://api.kie.ai/api/v1/jobs/createTask"
    DEFAULT_STATUS_URL:   str = "https://api.kie.ai/api/v1/jobs/recordInfo"
    DEFAULT_CREDITS_URL:  str = "https://api.kie.ai/api/v1/chat/credit"
    DEFAULT_CALLBACK_URL: str = "https://example.com/callback"
    # Hierhin laden die Referenzbild-Miniaturen ihre Bilder hoch.
    DEFAULT_IMGBB_UPLOAD_URL: str = "https://api.imgbb.com/1/upload"
    DEFAULT_IMGDB_UPLOAD_URL: str = "https://imgdb.io/api/v1/upload"

    def __init__(self, config_path: Path | None = None) -> None:
        """Lädt die config.ini; ohne config_path die des Programms (siehe paths.py)."""
        self.config = configparser.ConfigParser()
        self.config_path = config_path or config_file_path()

        # Felder mit Defaults vorbelegen
        self.archive_path: Path = self.DEFAULT_ARCHIVE_PATH
        self.nanobanana_api_key: str = self.DEFAULT_NANOBANANA_KEY
        self.imgbb_api_key: str = self.DEFAULT_IMGBB_KEY

        self.generate_url: str = self.DEFAULT_GENERATE_URL
        self.status_url:   str = self.DEFAULT_STATUS_URL
        self.credits_url:  str = self.DEFAULT_CREDITS_URL
        self.callback_url: str = self.DEFAULT_CALLBACK_URL
        self.imgbb_upload_url: str = self.DEFAULT_IMGBB_UPLOAD_URL
        self.imgdb_upload_url: str = self.DEFAULT_IMGDB_UPLOAD_URL

        self.remove_c2pa_data: bool = self.DEFAULT_REMOVE_C2PA_DATA
        self.auto_retry: bool = self.DEFAULT_AUTO_RETRY
        self.retry_delay_s: int = self.DEFAULT_RETRY_DELAY_S
        self.max_retries: int = self.DEFAULT_MAX_RETRIES
        self.prompt_font_size_pt: int = self.DEFAULT_PROMPT_FONT_SIZE_PT
        self.prompt_font_size_expanded_pt: int = self.DEFAULT_PROMPT_FONT_SIZE_EXPANDED_PT

        self.download_attempts: int = self.DEFAULT_DOWNLOAD_ATTEMPTS
        self.download_timeout_s: int = self.DEFAULT_DOWNLOAD_TIMEOUT_S

        self.upload_timeout_s: int = self.DEFAULT_UPLOAD_TIMEOUT_S
        self.upload_host: str = self.DEFAULT_UPLOAD_HOST
        self.imgdb_ttl_s: int = self.DEFAULT_IMGDB_TTL_S

        self.splash_font_family: str = self.DEFAULT_SPLASH_FONT_FAMILY
        self.splash_font_size_pt: int = self.DEFAULT_SPLASH_FONT_SIZE_PT
        self.splash_text_color: str = self.DEFAULT_SPLASH_TEXT_COLOR
        self.splash_outline_color: str = self.DEFAULT_SPLASH_OUTLINE_COLOR

        self._load_or_create()

    # ==============================
    # Öffentliche API
    # ==============================

    def save(self) -> None:
        """Schreibt die aktuelle Konfiguration in die .ini-Datei.

        Raises:
            ConfigError: Wenn die Datei nicht geschrieben werden kann.
        """
        # Veraltete [Prompt]-Sektion aus früheren Versionen entfernen
        if self.config.has_section("Prompt"):
            self.config.remove_section("Prompt")

        for section, entries in self._sections().items():
            self.config[section] = entries

        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                self.config.write(f)
            logger.debug("Config gespeichert: %s", self.config_path)
        except OSError as exc:
            raise ConfigError(
                f"Konfiguration konnte nicht gespeichert werden: {self.config_path}"
            ) from exc

    def _sections(self) -> dict[str, dict[str, str]]:
        """Alle Einträge der config.ini mit ihren aktuellen Werten, je Abschnitt.

        Die einzige Liste der Einträge: save() schreibt genau diese, und beim
        Laden wird ergänzt, was davon in der Datei fehlt.
        """
        return {
            self.SECTION_PATHS: {
                "archive_path": str(self.archive_path),
            },
            self.SECTION_API: {
                # Hinweis: Keys werden im Klartext gespeichert.
                # Für produktive Umgebungen keyring oder eine verschlüsselte Lösung verwenden.
                "nanobanana_api_key": self.nanobanana_api_key,
                "imgbb_api_key":      self.imgbb_api_key,
            },
            self.SECTION_URLS: {
                "generate_url":     self.generate_url,
                "status_url":       self.status_url,
                "credits_url":      self.credits_url,
                "callback_url":     self.callback_url,
                "imgbb_upload_url": self.imgbb_upload_url,
                "imgdb_upload_url": self.imgdb_upload_url,
            },
            self.SECTION_OPTIONS: {
                "remove_c2pa_data": str(self.remove_c2pa_data),
                "auto_retry":       str(self.auto_retry),
                "retry_delay_s":    str(self.retry_delay_s),
                "max_retries":      str(self.max_retries),
                "prompt_font_size_pt":          str(self.prompt_font_size_pt),
                "prompt_font_size_expanded_pt": str(self.prompt_font_size_expanded_pt),
            },
            self.SECTION_DOWNLOAD: {
                "download_attempts":  str(self.download_attempts),
                "download_timeout_s": str(self.download_timeout_s),
            },
            self.SECTION_UPLOAD: {
                "upload_timeout_s": str(self.upload_timeout_s),
                "upload_host":      self.upload_host,
                "imgdb_ttl_s":      str(self.imgdb_ttl_s),
            },
            self.SECTION_SPLASH: {
                "font_family":   self.splash_font_family,
                "font_size_pt":  str(self.splash_font_size_pt),
                "text_color":    self.splash_text_color,
                "outline_color": self.splash_outline_color,
            },
        }

    def __repr__(self) -> str:
        return (
            f"AppConfig("
            f"config_path={self.config_path!r}, "
            f"archive_path={self.archive_path!r}, "
            f"generate_url={self.generate_url!r})"
        )

    # ==============================
    # Interne Hilfsmethoden
    # ==============================

    def _load_or_create(self) -> None:
        """Lädt eine vorhandene Config oder legt eine neue mit Defaults an."""
        if not self.config_path.exists():
            logger.info("Keine Config gefunden – neue Datei wird angelegt: %s", self.config_path)
            self.save()
            return

        try:
            self.config.read(self.config_path, encoding="utf-8")
        except configparser.Error as exc:
            logger.warning(
                "Config konnte nicht gelesen werden, Defaults werden verwendet: %s", exc
            )
            return

        self._parse_paths()
        self._parse_api()
        self._parse_urls()
        self._parse_options()
        self._parse_download()
        self._parse_upload()
        self._parse_splash()

        # Fehlende Einträge (z.B. Config aus älterer Version oder von Hand
        # gelöscht) mit den Defaults in die Datei schreiben, damit sie dort
        # anpassbar sind. Was in der Datei steht, bleibt unverändert.
        missing = [
            f"[{section}] {key}"
            for section, entries in self._sections().items()
            for key in entries
            if not self.config.has_option(section, key)
        ]
        if missing:
            logger.info("Einträge fehlen in der Config – Defaults werden eingetragen: %s",
                        ", ".join(missing))
            try:
                self.save()
            except ConfigError as exc:
                logger.warning("%s", exc)

    def _parse_paths(self) -> None:
        raw_path = self.config.get(
            self.SECTION_PATHS, "archive_path", fallback=str(self.DEFAULT_ARCHIVE_PATH)
        )
        candidate = Path(raw_path)
        if candidate.exists() and not candidate.is_dir():
            logger.warning(
                "archive_path '%s' ist kein Verzeichnis – Default wird verwendet.", candidate
            )
            self.archive_path = self.DEFAULT_ARCHIVE_PATH
        else:
            self.archive_path = candidate

    def _parse_api(self) -> None:
        self.nanobanana_api_key = self.config.get(
            self.SECTION_API, "nanobanana_api_key", fallback=self.DEFAULT_NANOBANANA_KEY
        )
        self.imgbb_api_key = self.config.get(
            self.SECTION_API, "imgbb_api_key", fallback=self.DEFAULT_IMGBB_KEY
        )

    def _parse_urls(self) -> None:
        self.generate_url = self.config.get(
            self.SECTION_URLS, "generate_url", fallback=self.DEFAULT_GENERATE_URL
        )
        self.status_url = self.config.get(
            self.SECTION_URLS, "status_url", fallback=self.DEFAULT_STATUS_URL
        )
        self.credits_url = self.config.get(
            self.SECTION_URLS, "credits_url", fallback=self.DEFAULT_CREDITS_URL
        )
        self.callback_url = self.config.get(
            self.SECTION_URLS, "callback_url", fallback=self.DEFAULT_CALLBACK_URL
        )
        # Leer gelassen wäre kein Upload möglich — dann die ImgBB-Adresse.
        self.imgbb_upload_url = self.config.get(
            self.SECTION_URLS, "imgbb_upload_url", fallback=self.DEFAULT_IMGBB_UPLOAD_URL
        ).strip() or self.DEFAULT_IMGBB_UPLOAD_URL
        self.imgdb_upload_url = self.config.get(
            self.SECTION_URLS, "imgdb_upload_url", fallback=self.DEFAULT_IMGDB_UPLOAD_URL
        ).strip() or self.DEFAULT_IMGDB_UPLOAD_URL

    def _parse_options(self) -> None:
        self.remove_c2pa_data = self._get_bool(
            self.SECTION_OPTIONS, "remove_c2pa_data", self.DEFAULT_REMOVE_C2PA_DATA
        )
        self.auto_retry = self._get_bool(
            self.SECTION_OPTIONS, "auto_retry", self.DEFAULT_AUTO_RETRY
        )
        self.retry_delay_s = self._get_positive_int(
            self.SECTION_OPTIONS, "retry_delay_s", self.DEFAULT_RETRY_DELAY_S
        )
        # Wie oft Autoretry nach einem Fehler höchstens neu startet.
        self.max_retries = self._get_positive_int(
            self.SECTION_OPTIONS, "max_retries", self.DEFAULT_MAX_RETRIES
        )
        # Alt/Strg + Mausrad im Prompt-Feld ändert diese Werte; 0 = Standard.
        self.prompt_font_size_pt = self._get_int(
            self.SECTION_OPTIONS, "prompt_font_size_pt", self.DEFAULT_PROMPT_FONT_SIZE_PT, 0
        )
        self.prompt_font_size_expanded_pt = self._get_int(
            self.SECTION_OPTIONS, "prompt_font_size_expanded_pt",
            self.DEFAULT_PROMPT_FONT_SIZE_EXPANDED_PT, 0
        )

    def _parse_download(self) -> None:
        self.download_attempts = self._get_positive_int(
            self.SECTION_DOWNLOAD, "download_attempts", self.DEFAULT_DOWNLOAD_ATTEMPTS
        )
        self.download_timeout_s = self._get_positive_int(
            self.SECTION_DOWNLOAD, "download_timeout_s", self.DEFAULT_DOWNLOAD_TIMEOUT_S
        )

    def _parse_upload(self) -> None:
        self.upload_timeout_s = self._get_positive_int(
            self.SECTION_UPLOAD, "upload_timeout_s", self.DEFAULT_UPLOAD_TIMEOUT_S
        )

        host = self.config.get(
            self.SECTION_UPLOAD, "upload_host", fallback=self.DEFAULT_UPLOAD_HOST
        ).strip().lower()
        if host not in self.UPLOAD_HOSTS:
            logger.warning(
                "upload_host '%s' ist ungültig (erlaubt: %s) – Default %s wird verwendet.",
                host, ", ".join(self.UPLOAD_HOSTS), self.DEFAULT_UPLOAD_HOST,
            )
            host = self.DEFAULT_UPLOAD_HOST
        self.upload_host = host

        try:
            ttl_s = self.config.getint(
                self.SECTION_UPLOAD, "imgdb_ttl_s", fallback=self.DEFAULT_IMGDB_TTL_S
            )
        except ValueError:
            ttl_s = -1
        if ttl_s not in self.IMGDB_TTL_CHOICES_S:
            logger.warning(
                "imgdb_ttl_s '%s' ist ungültig (erlaubt: %s) – Default %d wird verwendet.",
                self.config.get(self.SECTION_UPLOAD, "imgdb_ttl_s", fallback=""),
                ", ".join(str(value) for value in self.IMGDB_TTL_CHOICES_S),
                self.DEFAULT_IMGDB_TTL_S,
            )
            ttl_s = self.DEFAULT_IMGDB_TTL_S
        self.imgdb_ttl_s = ttl_s

    def _parse_splash(self) -> None:
        self.splash_font_family = self.config.get(
            self.SECTION_SPLASH, "font_family", fallback=self.DEFAULT_SPLASH_FONT_FAMILY
        ).strip()
        self.splash_font_size_pt = self._get_positive_int(
            self.SECTION_SPLASH, "font_size_pt", self.DEFAULT_SPLASH_FONT_SIZE_PT
        )
        # Ob die Farben gültig sind, prüft erst die GUI (ui/splash.py) — dafür braucht es Qt.
        self.splash_text_color = self.config.get(
            self.SECTION_SPLASH, "text_color", fallback=self.DEFAULT_SPLASH_TEXT_COLOR
        ).strip()
        self.splash_outline_color = self.config.get(
            self.SECTION_SPLASH, "outline_color", fallback=self.DEFAULT_SPLASH_OUTLINE_COLOR
        ).strip()

    def _get_bool(self, section: str, key: str, default: bool) -> bool:
        """Liest einen Ja/Nein-Wert; bei ungültigem Wert wird der Default verwendet."""
        try:
            return self.config.getboolean(section, key, fallback=default)
        except ValueError:
            logger.warning(
                "%s '%s' ist ungültig – Default %s wird verwendet.",
                key, self.config.get(section, key, fallback=""), default,
            )
            return default

    def _get_positive_int(self, section: str, key: str, default: int) -> int:
        """Liest eine Ganzzahl >= 1; bei ungültigem Wert wird der Default verwendet."""
        return self._get_int(section, key, default, 1)

    def _get_int(self, section: str, key: str, default: int, minimum: int) -> int:
        """Liest eine Ganzzahl >= minimum; bei ungültigem Wert wird der Default verwendet."""
        try:
            value = self.config.getint(section, key, fallback=default)
        except ValueError:
            value = minimum - 1
        if value < minimum:
            logger.warning(
                "%s '%s' ist ungültig – Default %d wird verwendet.",
                key, self.config.get(section, key, fallback=""), default,
            )
            return default
        return value
