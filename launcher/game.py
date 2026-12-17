"""Game installation discovery, version metadata and launching."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import vdf
from .constants import STEAM_APPID
from .paths import expand_path, known_steam_roots, open_url, paradox_dir
from .vdf import VDFError


class GameError(RuntimeError):
    pass


class GameLaunchError(GameError):
    pass


@dataclass
class GameInstall:
    path: Path
    settings: dict
    version: str
    raw_version: str
    version_name: str
    version_display: str
    mods_compat: str
    game_data_dir: Path
    exe: Path | None
    platform: str = "steam"
    steam_library: Path | None = None
    buildid: str = ""
    _manifest: dict = field(default_factory=dict, repr=False)
    custom_userdir: bool = False

    # ------------------------------------------------------------------ paths
    @property
    def dlc_dir(self) -> Path:
        return self.path / "dlc"

    @property
    def settings_path(self) -> Path:
        return self.path / "launcher-settings.json"

    @property
    def mod_dir(self) -> Path:
        return self.game_data_dir / "mod"

    @property
    def workshop_dir(self) -> Path | None:
        if not self.steam_library:
            return None
        candidate = self.steam_library / "steamapps" / "workshop" / "content" / str(STEAM_APPID)
        return candidate if candidate.is_dir() else None

    @property
    def save_dir(self) -> Path:
        return self.game_data_dir / "save games"

    def workshop_candidates(self) -> list[Path]:
        """All existing Steam workshop content roots for Stellaris."""
        roots: list[Path] = []
        libraries = steam_libraries()
        if self.steam_library and self.steam_library not in libraries:
            libraries.insert(0, self.steam_library)
        for library in libraries:
            candidate = (
                library / "steamapps" / "workshop" / "content" / str(STEAM_APPID)
            )
            if candidate.is_dir():
                try:
                    key = os.path.normcase(str(candidate.resolve()))
                except OSError:
                    key = os.path.normcase(str(candidate))
                if key not in {os.path.normcase(str(p.resolve())) for p in roots}:
                    roots.append(candidate)
        return roots

    @property
    def display_version(self) -> str:
        name = self.version_name or "Stellaris"
        return f"{name}  v{self.version}" if self.version else name

    @property
    def version_tuple(self) -> tuple[int, ...]:
        return tuple(int(part) for part in re.findall(r"\d+", self.version)[:4])

    def launch_args(self) -> list[str]:
        args = self.settings.get("exeArgs")
        values = list(args) if isinstance(args, list) and all(isinstance(a, str) for a in args) else ["-gdpr-compliant"]
        if self.custom_userdir:
            if any(is_userdir_arg(arg) for arg in values):
                raise GameLaunchError("安装配置已指定 -userdir，请先解决重复目录设置。")
            values.append(self.userdir_arg())
        return values

    def userdir_arg(self) -> str:
        if not self.game_data_dir.is_dir():
            raise GameLaunchError("自定义游戏数据目录不可用，请检查磁盘或重新选择。")
        return "-userdir=" + self.game_data_dir.as_posix()

    def executable(self) -> Path | None:
        if self.exe and self.exe.is_file():
            return self.exe
        for name in ("stellaris.exe", "stellaris", "Stellaris.exe"):
            candidate = self.path / name
            if candidate.is_file():
                return candidate
        return None

    def launch(self, *, use_steam: bool = False, extra: tuple[str, ...] = ()) -> int | None:
        """Start the game. Returns a PID for direct launches, None for Steam."""
        if self.custom_userdir and any(is_userdir_arg(arg) for arg in extra):
            raise GameLaunchError("额外启动参数与游戏数据目录冲突，请移除手动填写的 -userdir。")
        if use_steam or (self.platform in ("steam", "steamdeck") and not self.executable()):
            if self.custom_userdir:
                from urllib.parse import quote
                args = quote('"' + self.userdir_arg() + '"', safe="")
                open_url(f"steam://run/{STEAM_APPID}//{args}/")
            else:
                open_url(f"steam://rungameid/{STEAM_APPID}")
            return None
        exe = self.executable()
        if not exe:
            raise GameLaunchError("未找到 stellaris.exe。请在设置中重新指定游戏目录。")
        command = [str(exe), *self.launch_args(), *extra]
        if sys.platform == "darwin" and self.path.suffix == ".app":
            command = ["open", "-a", str(self.path), "--args", *command[1:]]
        kwargs: dict = {"cwd": str(self.path)}
        if os.name == "nt":
            kwargs["close_fds"] = True
        try:
            process = subprocess.Popen(command, **kwargs)
        except OSError as exc:
            raise GameLaunchError(
                f"启动失败：{exc}\n可尝试在设置中启用“通过 Steam 启动”。"
            ) from exc
        return process.pid

    def fingerprint(self) -> str:
        """Cheap signal used to notice an update or newly installed DLC."""
        try:
            mtime = self.settings_path.stat().st_mtime_ns
        except OSError:
            mtime = 0
        return f"{self.version}|{mtime}"


# ---------------------------------------------------------------- discovery
def is_userdir_arg(value: str) -> bool:
    return value.strip().strip('"').split("=", 1)[0].lower() in ("-userdir", "--userdir")


def _read_manifest(library: Path) -> dict:
    path = library / "steamapps" / f"appmanifest_{STEAM_APPID}.acf"
    if not path.is_file():
        return {}
    try:
        data = vdf.parse_file(path)
    except (OSError, VDFError):
        return {}
    state = data.get("AppState", data)
    return state if isinstance(state, dict) else {}


def steam_libraries() -> list[Path]:
    roots = known_steam_roots()
    libs: list[Path] = []
    seen: set[str] = set()

    def add(path: Path) -> None:
        try:
            if not path.is_dir():
                return
            key = os.path.normcase(str(path.resolve()))
        except OSError:
            return
        if key not in seen:
            seen.add(key)
            libs.append(path)

    for root in roots:
        add(root)
        vdf_path = root / "steamapps" / "libraryfolders.vdf"
        if vdf_path.is_file():
            for lib in vdf.library_paths(vdf_path):
                add(lib)
    return libs


def _candidate_paths(explicit: str = "") -> list[tuple[Path, Path | None, str]]:
    """Return (game_dir, steam_library, platform) candidates."""
    candidates: list[tuple[Path, Path | None, str]] = []
    if explicit:
        candidates.append((Path(explicit).expanduser(), None, "manual"))

    for library in steam_libraries():
        manifest = _read_manifest(library)
        installdir = manifest.get("installdir")
        if isinstance(installdir, str) and installdir:
            candidates.append(
                (library / "steamapps" / "common" / installdir, library, "steam")
            )
        candidates.append((library / "steamapps" / "common" / "Stellaris", library, "steam"))

    home = Path.home()
    if sys.platform == "darwin":
        candidates.extend(
            [
                (home / "Library/Application Support/Steam/steamapps/common/Stellaris", None, "steam"),
                (Path("/Applications/Stellaris.app"), None, "gog"),
            ]
        )
    elif os.name != "nt":
        candidates.extend(
            [
                (home / ".steam/steam/steamapps/common/Stellaris", None, "steam"),
                (home / ".local/share/Steam/steamapps/common/Stellaris", None, "steam"),
                (home / "GOG Games/Stellaris", None, "gog"),
            ]
        )
    else:
        candidates.extend(
            [
                (Path(r"C:\GOG Games\Stellaris"), None, "gog"),
                (Path(r"C:\Program Files (x86)\GOG Galaxy\Games\Stellaris"), None, "gog"),
            ]
        )
    return candidates


def _parse_version(settings: dict) -> tuple[str, str, str, str]:
    raw = str(settings.get("rawVersion", "")).strip()
    display = str(settings.get("version", "")).strip()
    match = re.search(r"(\d+\.\d+(?:\.\d+){0,3})", raw or display)
    version = match.group(1) if match else ""
    name = ""
    if display:
        name = re.split(r"\s+v?\d+\.\d+", display, maxsplit=1)[0].strip()
        if name.endswith("v"):
            name = name[:-1].strip()
    if not name:
        name = "Stellaris"
    return version, raw or (f"v{version}" if version else ""), name, display


def from_dir(path: Path | str, *, steam_library: Path | None = None, platform: str = "steam") -> GameInstall | None:
    root = Path(path).expanduser()
    try:
        root = root.resolve()
    except OSError:
        pass
    settings_path = root / "launcher-settings.json"
    if not settings_path.is_file():
        return None
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8-sig", errors="replace"))
    except (OSError, ValueError):
        return None
    if not isinstance(settings, dict):
        return None
    if str(settings.get("gameId", "")).lower() != "stellaris":
        # Still accept a directory that clearly is Stellaris, but avoid random games.
        if not (root / "dlc").is_dir():
            return None

    version, raw_version, version_name, display = _parse_version(settings)
    data_raw = str(settings.get("gameDataPath", "")).strip()
    data_dir = expand_path(data_raw) if data_raw else paradox_dir()
    if not data_dir.is_absolute():
        data_dir = paradox_dir()

    exe: Path | None = None
    exe_raw = str(settings.get("exePath", "")).strip()
    if exe_raw:
        candidate = Path(exe_raw)
        exe = candidate if candidate.is_absolute() else root / exe_raw.lstrip("./\\")
        if not exe.is_file():
            exe = None
    if exe is None:
        for name in ("stellaris.exe", "stellaris", "Stellaris.exe"):
            candidate = root / name
            if candidate.is_file():
                exe = candidate
                break

    manifest = _read_manifest(steam_library) if steam_library else {}
    buildid = str(manifest.get("buildid", "") or "")
    if not buildid:
        buildid = ""
    return GameInstall(
        path=root,
        settings=settings,
        version=version,
        raw_version=raw_version,
        version_name=version_name,
        version_display=display,
        mods_compat=str(settings.get("modsCompatibilityVersion", "") or ""),
        game_data_dir=data_dir,
        exe=exe,
        platform=platform,
        steam_library=steam_library,
        buildid=buildid,
        _manifest=manifest,
    )


def discover(explicit_path: str = "") -> list[GameInstall]:
    found: list[GameInstall] = []
    seen: set[str] = set()
    for candidate, library, platform in _candidate_paths(explicit_path):
        try:
            if not candidate.is_dir():
                continue
        except OSError:
            continue
        game = from_dir(candidate, steam_library=library, platform=platform)
        if not game:
            continue
        key = os.path.normcase(str(game.path))
        if key in seen:
            continue
        seen.add(key)
        found.append(game)
    if explicit_path and found:
        # Config path wins.
        explicit = os.path.normcase(str(Path(explicit_path).expanduser().resolve()))
        found.sort(key=lambda g: 0 if os.path.normcase(str(g.path)) == explicit else 1)
    return found


def detect(explicit_path: str = "") -> GameInstall | None:
    games = discover(explicit_path)
    return games[0] if games else None


def find_workshop_dirs(libraries: list[Path] | None = None) -> list[Path]:
    dirs: list[Path] = []
    for library in libraries if libraries is not None else steam_libraries():
        path = library / "steamapps" / "workshop" / "content" / str(STEAM_APPID)
        if path.is_dir():
            dirs.append(path)
    return dirs
