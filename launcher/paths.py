"""Platform-aware paths and small filesystem helpers."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path

from .constants import APP_VERSION

APP_DIR_NAME = "StellarisLauncher"


def default_home() -> Path:
    """Stable location for the small startup pointer."""
    override = os.environ.get("STELLARIS_LAUNCHER_HOME")
    if override:
        path = Path(override).expanduser()
    elif os.name == "nt":
        base = os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")
        path = Path(base) / APP_DIR_NAME
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")
        path = Path(base) / "stellaris-launcher"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        # Locked-down Windows accounts and some sandboxes deny APPDATA.  Keep
        # the launcher usable rather than crashing before the first window.
        path = Path(tempfile.gettempdir()) / APP_DIR_NAME
        path.mkdir(parents=True, exist_ok=True)
    return path.resolve()


_session_home: Path | None = None


def start_storage() -> Path:
    global _session_home
    from .storage import activate

    _session_home = activate(default_home())
    return _session_home


def app_home() -> Path:
    from .storage import current

    return _session_home or current(default_home())


def cache_dir() -> Path:
    path = app_home() / "cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_path(*parts: str) -> Path:
    """Locate a bundled resource in source runs and in a PyInstaller bundle."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        root = Path(base)
    else:
        root = Path(__file__).resolve().parent.parent
    return root.joinpath(*parts)


def logs_dir() -> Path:
    from .storage import layout
    path = layout(default_home(), home=app_home()).logs
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    from .storage import layout
    return layout(default_home(), home=app_home()).config / "config.json"


def state_path() -> Path:
    return app_home() / "state.json"


def documents_dir() -> Path:
    """Best-effort known Documents folder (handles OneDrive redirection)."""
    if os.name == "nt":
        try:
            import ctypes

            buf = ctypes.create_unicode_buffer(1024)
            # CSIDL_PERSONAL = 5
            result = ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)
            if result == 0 and buf.value:
                path = Path(buf.value)
                if path.is_dir():
                    return path
        except Exception:
            pass
    path = Path.home() / "Documents"
    if path.is_dir():
        return path
    return Path.home()


def paradox_dir() -> Path:
    return documents_dir() / "Paradox Interactive" / "Stellaris"


def expand_path(value: str, *, game_data_dir: Path | None = None) -> Path:
    """Expand environment variables, %USER_DOCUMENTS% and ~ in a path."""
    if not value:
        return Path()
    text = value.strip().strip('"')
    text = text.replace("%USER_DOCUMENTS%", str(documents_dir()))
    text = text.replace("%DOCUMENTS%", str(documents_dir()))
    text = os.path.expandvars(text)
    if text.startswith("~"):
        text = os.path.expanduser(text)
    path = Path(text)
    if not path.is_absolute() and game_data_dir is not None:
        path = game_data_dir / path
    return path


def known_steam_roots() -> list[Path]:
    """Return plausible Steam installation roots for the current platform."""
    roots: list[Path] = []
    env_root = os.environ.get("STEAM_PATH")
    if env_root:
        roots.append(Path(env_root))

    if os.name == "nt":
        try:
            import winreg

            for key_name, value_name in (
                (r"Software\Valve\Steam", "SteamPath"),
                (r"Software\WOW6432Node\Valve\Steam", "InstallPath"),
            ):
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
                        roots.append(Path(winreg.QueryValueEx(key, value_name)[0]))
                except OSError:
                    pass
            try:
                with winreg.OpenKey(
                    winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"
                ) as key:
                    roots.append(Path(winreg.QueryValueEx(key, "InstallPath")[0]))
            except OSError:
                pass
        except Exception:
            pass

        program_files = [
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            os.environ.get("ProgramFiles", r"C:\Program Files"),
        ]
        for base in program_files:
            roots.append(Path(base) / "Steam")

        # Common secondary-library roots across drives.  Only probe drives
        # that currently exist so disconnected drives do not stall startup.
        for letter in "CDEFGHIJ":
            drive = Path(f"{letter}:/")
            try:
                if not drive.exists():
                    continue
            except OSError:
                continue
            for name in ("Steam", "steam", "SteamLibrary", "steamlibrary", "Games/Steam"):
                roots.append(drive / name)
    elif sys.platform == "darwin":
        roots.extend(
            [
                Path.home() / "Library" / "Application Support" / "Steam",
                Path("/Applications/Steam.app/Contents/MacOS"),
            ]
        )
    else:
        roots.extend(
            [
                Path.home() / ".steam" / "steam",
                Path.home() / ".local" / "share" / "Steam",
                Path.home() / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
                Path.home() / "snap" / "steam" / "common" / ".local" / "share" / "Steam",
            ]
        )

    unique: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        try:
            if not root.is_dir():
                continue
            key = os.path.normcase(os.path.abspath(root))
        except OSError:
            continue
        if key not in seen:
            seen.add(key)
            unique.append(root)
    return unique


def open_path(path: Path | str) -> None:
    """Open a file/folder in the system file manager."""
    target = str(path)
    if not Path(target).exists():
        raise FileNotFoundError(target)
    if os.name == "nt":
        os.startfile(target)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])


def open_url(url: str) -> None:
    if not url:
        return
    if url.startswith("steam://"):
        if os.name == "nt":
            os.startfile(url)  # type: ignore[attr-defined]
        else:
            webbrowser.open(url)
        return
    webbrowser.open(url)


def human_bytes(size: int | float) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def is_within(path: Path, parent: Path) -> bool:
    """Case-aware containment check that resolves symlinks best-effort."""
    try:
        p = Path(os.path.abspath(path))
        root = Path(os.path.abspath(parent))
        return os.path.commonpath([str(p), str(root)]) == str(root)
    except (ValueError, OSError):
        return False


def safe_filename(name: str, *, fallback: str = "mod", max_length: int = 64) -> str:
    invalid = '<>:"/\\|?*\x00-\x1f'
    cleaned = "".join("_" if ch in invalid else ch for ch in name).strip(" .")
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        cleaned = fallback
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" .")
    reserved = {
        "CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
    if cleaned.upper() in reserved:
        cleaned = "_" + cleaned
    return cleaned


def app_version() -> str:
    return APP_VERSION
