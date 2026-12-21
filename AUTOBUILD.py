# AUTOBUILD.py
#
# Baut die EXE mit PyInstaller: schreibt build_version.py (Version aus git),
# bündelt Assets und die C2PA-DLL, kopiert die config.ini aus dem
# Projektordner neben die EXE und legt eine Startmenü-Verknüpfung an.
# Aufruf: python AUTOBUILD.py

import subprocess
import tempfile
from datetime import datetime
import os
import shutil
import time
from pathlib import Path

from core.build_info import APP_NAME
from core.paths import CONFIG_FILE_NAME
from ui.splash import BUNDLED_VIDEO_DIR, SPLASH_TRACKING_NAME, SPLASH_VIDEO_DIR, SPLASH_VIDEO_NAME

# =========================
# CONFIG
# =========================

ICON_PATH = "assets/gemini_icon.ico"

ASSET_PATHS = {
    "assets": "assets",
    # Aufbau des Hauptfensters; ui/ui.py lädt sie zur Laufzeit mit loadUi
    "ui/main_window.ui": "ui",
}

# Splash-Video mit Tracking-Datei aus dem SplashScreenPython-Projekt
SPLASH_FILES = [
    SPLASH_VIDEO_DIR / SPLASH_VIDEO_NAME,
    SPLASH_VIDEO_DIR / SPLASH_TRACKING_NAME,
]

# qt_controls_pyrs lädt diese Module erst beim ersten Zugriff (über importlib,
# siehe _LAZY in dessen __init__.py). PyInstaller sieht solche Importe nicht;
# ohne diese Angabe fehlt z.B. ReferenceThumb in der EXE, und sie bricht
# beim Start ab. tests/test_autobuild.py prüft, dass die Liste vollständig ist.
HIDDEN_IMPORTS = [
    "qt_controls_pyrs.imgbb",
    "qt_controls_pyrs.imgdb",
    "qt_controls_pyrs.referencethumb",
]

VERSION_FILE = "build_version.py"

OUTPUT_DIR = "output"
BUILD_DIR = "pyinstaller_build"


# =========================
# VERSION HELPERS
# =========================

def get_git_version():
    try:
        return subprocess.check_output(
            ["git", "describe", "--tags", "--long"]
        ).decode().strip()
    except Exception:
        return "0.0.0-0-unknown"

def get_git_commit():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"]
        ).decode().strip()
    except Exception:
        return "unknown"

def get_git_commit_url():
    try:
        # voller Commit-Hash
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"]
        ).decode().strip()

        # remote URL (origin)
        remote = subprocess.check_output(
            ["git", "config", "--get", "remote.origin.url"]
        ).decode().strip()

        # SSH-Adresse in HTTPS umwandeln, ".git" am Ende entfernen
        if remote.startswith("git@github.com:"):
            remote = remote.replace("git@github.com:", "https://github.com/", 1)
        remote = remote.removesuffix(".git")

        return f"{remote}/commit/{commit}"

    except Exception:
        return "unknown-commit-url"

def get_build_time():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# =========================
# WRITE VERSION FILE
# =========================

def write_version_file(version, build_time, commit, commit_url):
    content = f'''# AUTO GENERATED FILE
APP_NAME = "{APP_NAME}"
VERSION = "{version}"
BUILD_TIME = "{build_time}"
COMMIT = "{commit}"
COMMIT_URL = "{commit_url}"
BUILD_INFO = "{APP_NAME} \\n{version} \\n{build_time}"
'''

    with open(VERSION_FILE, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"✅ Version file written: {VERSION_FILE}")


# =========================
# CLEAN OUTPUT
# =========================

def clean():
    if os.path.exists(BUILD_DIR):
        shutil.rmtree(BUILD_DIR, ignore_errors=True)

    # remove leftover spec files
    for file in os.listdir("."):
        if file.endswith(".spec"):
            os.remove(file)
            print(f"🧹 removed {file}")

def get_start_menu_programs_dir():
    """Liefert den "Start Menu\\Programs"-Ordner des aktuellen Benutzers
    (das ist der Ordner, aus dem Windows u.a. die An-die-Taskleiste-anheften-
    und Startmenü-Kacheln speist).

    Nutzt SHGetFolderPathW mit CSIDL_PROGRAMS - diese API wird von Windows
    seit Windows 2000 bis einschließlich Windows 11 aus Kompatibilitäts-
    gründen unterstützt und liefert den Pfad auch bei umgeleiteten Profilen
    (z.B. Firmen-Domänen) korrekt.
    """
    CSIDL_PROGRAMS = 0x0002
    SHGFP_TYPE_CURRENT = 0

    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        result = ctypes.windll.shell32.SHGetFolderPathW(
            0, CSIDL_PROGRAMS, 0, SHGFP_TYPE_CURRENT, buf
        )
        if result == 0 and buf.value:
            return buf.value
    except Exception:
        pass

    # Fallback: Pfad ueber die APPDATA-Umgebungsvariable dynamisch ermitteln
    appdata = os.environ.get("APPDATA") or os.path.join(
        "C:\\Users", os.environ.get("USERNAME", ""), "AppData", "Roaming"
    )
    return os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs")


PIN_OK = "📌 Kachel vorhanden - sie startet jetzt den neuen Bau"
PIN_HINT = ('📌 Noch keine Kachel. Einmal anheften: Start > Alle Apps > {name} > Rechtsklick > '
            '"An Start anheften". Alte Kacheln mit Versionsnummer im Namen loesen.')


def start_tile_present(shortcut) -> bool:
    """Steht im Startmenue eine Kachel fuer diese Verknuepfung? Gelesen mit Export-StartLayout."""
    with tempfile.TemporaryDirectory() as tmp:
        layout = os.path.join(tmp, "layout.xml")
        subprocess.run(["powershell", "-NoProfile", "-Command", f"Export-StartLayout -Path '{layout}'"],
                       capture_output=True, timeout=60)
        if not os.path.exists(layout):
            return False
        with open(layout, encoding="utf-8", errors="ignore") as fh:
            text = fh.read().lower()
    return "\\" + os.path.basename(str(shortcut)).lower() in text


def check_start_tile(shortcut) -> None:
    """Meldet, ob die Kachel steht. Anheften kann das Skript sie nicht: Windows 10 laesst
    "An Start anheften" nur den Explorer ausfuehren, jedes andere Programm bekommt
    "Zugriff verweigert". Weil der Name der Verknuepfung keine Version traegt, folgt eine
    einmal angeheftete Kachel jedem weiteren Bau und startet immer die neueste Fassung.
    """
    name = os.path.splitext(os.path.basename(str(shortcut)))[0]
    if start_tile_present(shortcut):
        print(PIN_OK)
    else:
        print(PIN_HINT.format(name=name))


def create_shortcut(app_name, target_exe, working_dir):
    try:
        import pythoncom
        from win32com.shell import shell

        pythoncom.CoInitialize()  # 🔥 CRITICAL FIX

        target_exe = os.path.realpath(os.path.abspath(target_exe))

        if not os.path.exists(target_exe):
            raise FileNotFoundError(target_exe)

        shortcut_dir = get_start_menu_programs_dir()
        os.makedirs(shortcut_dir, exist_ok=True)
        shortcut_path = os.path.realpath(os.path.join(shortcut_dir, f"{app_name}.lnk"))

        shell_link = pythoncom.CoCreateInstance(
            shell.CLSID_ShellLink,
            None,
            pythoncom.CLSCTX_INPROC_SERVER,
            shell.IID_IShellLinkW
        )

        for _ in range(50):
            if os.path.exists(target_exe) and os.path.getsize(target_exe) > 0:
                break
            time.sleep(0.1)
        else:
            raise FileNotFoundError("EXE not ready yet: " + target_exe)

        shell_link.SetPath(target_exe)
        shell_link.SetWorkingDirectory(os.path.abspath(working_dir))
        shell_link.SetDescription(app_name)

        persist_file = shell_link.QueryInterface(pythoncom.IID_IPersistFile)
        persist_file.Save(shortcut_path, 0)

        print(f"🔗 Startmenue-Verknuepfung zeigt auf den neuen Bau: {shortcut_path}")
        check_start_tile(shortcut_path)

    except Exception as e:
        print(f"⚠ Shortcut creation failed: {e}")


# =========================
# PYINSTALLER BUILD
# =========================

def get_c2pa_dll_path():
    """Findet die c2pa_c.dll im installierten c2pa-Package.

    Das c2pa-Package laedt diese DLL zur Laufzeit dynamisch per ctypes,
    weshalb PyInstaller sie bei der statischen Analyse nicht automatisch
    erkennt und mitbuendelt.
    """
    try:
        import c2pa
    except ImportError:
        return None

    dll_path = Path(c2pa.__file__).parent / "libs" / "c2pa_c.dll"
    return dll_path if dll_path.exists() else None


def build_pyinstaller(exe_name):

    cmd = [
        "pyinstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",

        # output control
        f"--name={exe_name}",
        f"--distpath={OUTPUT_DIR}",
        f"--workpath={BUILD_DIR}",

        "--clean",

        f"--icon={ICON_PATH}",
    ]

    # =========================
    # ADD DATA FIXED MAPPING
    # =========================
    for source, target in ASSET_PATHS.items():
        if os.path.exists(source):
            cmd.append(f"--add-data={source}{os.pathsep}{target}")

    for splash_file in SPLASH_FILES:
        if splash_file.exists():
            cmd.append(f"--add-data={splash_file}{os.pathsep}{BUNDLED_VIDEO_DIR}")
        else:
            print(f"⚠ Splash-Datei fehlt, Build ohne sie: {splash_file}")

    # =========================
    # ADD C2PA DLL (dynamisch per ctypes geladen, von PyInstaller nicht
    # automatisch erkannt)
    # =========================
    c2pa_dll = get_c2pa_dll_path()
    if c2pa_dll:
        cmd.append(f"--add-binary={c2pa_dll}{os.pathsep}c2pa/libs")
    else:
        print("⚠ c2pa_c.dll nicht gefunden - Build wird ohne C2PA-Unterstuetzung erstellt")

    # =========================
    # NACHGELADENE MODULE (von PyInstaller nicht erkannt)
    # =========================
    for module in HIDDEN_IMPORTS:
        cmd.append(f"--hidden-import={module}")

    cmd.append("APIImageGenerator.py")

    print("\n🚀 Running build:\n")
    print(" ".join(cmd))
    print("\n")

    subprocess.run(cmd, check=True)


# =========================
# CONFIG.INI NEBEN DIE EXE
# =========================

def copy_config(output_dir):
    """Kopiert die config.ini aus dem Projektordner in den Ausgabeordner.

    Die EXE liest die config.ini neben sich (core/paths.py). Eine dort schon
    vorhandene wird überschrieben: maßgeblich ist die im Projektordner.
    Fehlt sie, legt die EXE beim ersten Start eine mit Standardwerten an.
    """
    source = Path(CONFIG_FILE_NAME)
    target = Path(output_dir) / CONFIG_FILE_NAME

    if not source.exists():
        print(f"⚠ {source.resolve()} fehlt - die EXE legt beim ersten Start eine neue an.")
        return

    replaced = target.exists()
    shutil.copy2(source, target)
    if replaced:
        print(f"📄 {CONFIG_FILE_NAME} nach {target.resolve()} kopiert (vorhandene ersetzt)")
    else:
        print(f"📄 {CONFIG_FILE_NAME} nach {target.resolve()} kopiert")


# =========================
# MAIN
# =========================

def main():
    # Alle Pfade oben, git und PyInstaller arbeiten relativ zum Projektordner. Der Bau darf
    # deshalb nicht davon abhaengen, aus welchem Ordner er gestartet wird.
    os.chdir(Path(__file__).resolve().parent)
    print("🔧 Build started...")

    version = get_git_version()
    build_time = get_build_time()
    commit = get_git_commit()
    commit_url = get_git_commit_url()

    print(f"📦 Git Version: {version}")
    print(f"⏱ Build Time: {build_time}")
    print(f"🔗 Commit: {commit}")
    print(f"🌐 Commit URL: {commit_url}")

    write_version_file(version, build_time, commit, commit_url)

    safe_app = APP_NAME.replace(" ", "")
    safe_version = version.replace("+", "_").replace(" ", "_")
    exe_name = f"{safe_app}_{safe_version}"

    build_pyinstaller(exe_name)
    copy_config(OUTPUT_DIR)

    exe_file = f"{exe_name}.exe"
    exe_path = os.path.abspath(os.path.join(OUTPUT_DIR, exe_file))

    create_shortcut(safe_app, exe_path, OUTPUT_DIR)
    clean()

    print("\n✅ DONE")


if __name__ == "__main__":
    main()
