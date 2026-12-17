"""MOD discovery, installation, enabling, deletion and version compatibility."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .game import GameInstall
from .paths import human_bytes, is_within, safe_filename
from .profile import LoadProfile, ProfileError

MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_FILES = 8000
IGNORED_NAMES = {".git", ".github", "__pycache__", ".idea", ".vscode", ".ds_store"}


class ModError(RuntimeError):
    pass


@dataclass
class Mod:
    name: str
    dir_name: str
    path: Path | None
    descriptor_path: Path | None
    mod_rel: str
    source: str
    enabled: bool
    remote_id: str = ""
    version: str = ""
    supported_version: str = ""
    tags: list[str] = field(default_factory=list)
    author: str = ""
    description: str = ""
    picture: Path | None = None
    deletable: bool = False
    broken: bool = False
    reason: str = ""
    managed: bool = False
    install_url: str = ""
    translated_name: str = ""
    translated_description: str = ""
    translation_lang: str = ""

    def localized_name(self, target: str = "") -> str:
        if self.translated_name and (not target or self.translation_lang == target):
            return self.translated_name
        return self.name

    def localized_description(self, target: str = "") -> str:
        if self.translated_description and (not target or self.translation_lang == target):
            return self.translated_description
        return self.description

    def has_translation(self, target: str = "") -> bool:
        return bool(
            (self.translated_name or self.translated_description)
            and (not target or self.translation_lang == target)
        )

    @property
    def source_label(self) -> str:
        return {
            "workshop": "创意工坊",
            "local": "本地",
            "github": "GitHub",
            "unregistered": "未注册",
        }.get(self.source, self.source)

    @property
    def status(self) -> tuple[str, str]:
        if self.broken:
            return "损坏", "error"
        if not self.enabled:
            return "已停用", "muted"
        if self.supported_version:
            return "已启用", "green"
        return "已启用", "green"


def _parse_descriptor(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return values
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if value.startswith('"'):
            end = value.find('"', 1)
            value = value[1:end] if end > 0 else value[1:]
        else:
            value = value.split("#", 1)[0].strip()
        if key and key not in values:
            values[key] = value
    return values


def _descriptor_tags(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    match = re.search(r"tags\s*=\s*\{([^}]*)\}", text)
    if not match:
        return []
    return [tag.strip().strip('"') for tag in re.split(r"[\s,]+", match.group(1)) if tag.strip()]


def _compat_parts(value: str) -> list[str]:
    text = (value or "").strip().lstrip("vV")
    text = text.split("(")[0].strip()
    return [part for part in re.split(r"[.\s]+", text) if part]


def version_status(supported: str, game: GameInstall) -> tuple[str, str]:
    """Return (label, tone) for a descriptor's supported_version."""
    if not supported:
        return "未标注版本", "muted"
    game_parts = _compat_parts(game.mods_compat or game.version)
    mod_parts = _compat_parts(supported)
    if not game_parts or not mod_parts:
        return supported, "muted"
    compared = 0
    for game_part, mod_part in zip(game_parts, mod_parts):
        if mod_part in ("*", "x", "X"):
            break
        if not mod_part.isdigit() or not game_part.isdigit():
            break
        compared += 1
        if int(mod_part) != int(game_part):
            return f"不兼容 {supported}", "red"
    if compared == 0:
        return supported, "muted"
    # A version like "4.6" matches 4.6.x; "4.7" does not.
    if len(mod_parts) <= len(game_parts) or all(
        p in ("*", "x", "X") for p in mod_parts[compared:]
    ):
        return f"兼容 {supported}", "green"
    if all(p in ("*", "x", "X") for p in mod_parts[compared:]):
        return f"兼容 {supported}", "green"
    return f"需确认 {supported}", "gold"


def _read_marker(folder: Path) -> dict:
    path = folder / ".launcher.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_marker(folder: Path, data: dict) -> None:
    try:
        (folder / ".launcher.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError:
        pass


def _safe_rel(path: Path, game: GameInstall) -> str:
    try:
        return path.relative_to(game.game_data_dir).as_posix()
    except ValueError:
        return path.as_posix()


def _wrapper_for(mod_dir: Path, stem: str) -> Path:
    return mod_dir / f"{safe_filename(stem, fallback='mod')}.mod"


def _write_wrapper(
    target: Path,
    *,
    name: str,
    path_value: str,
    supported_version: str = "",
    version: str = "",
    remote_id: str = "",
) -> None:
    lines = [
        f'name="{name}"',
        f'path="{path_value}"',
    ]
    if supported_version:
        lines.append(f'supported_version="{supported_version}"')
    if version:
        lines.append(f'version="{version}"')
    if remote_id:
        lines.append(f'remote_file_id="{remote_id}"')
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _link_workshop(game: GameInstall, workshop_folder: Path, remote_id: str) -> Path:
    """Make the workshop folder visible to the game as ``mod/ugc_<id>``."""
    assert game.game_data_dir
    mod_dir = game.mod_dir
    mod_dir.mkdir(parents=True, exist_ok=True)
    link = mod_dir / f"ugc_{safe_filename(remote_id, fallback='workshop')}"
    if link.exists() and link.resolve() == workshop_folder.resolve():
        return link
    if link.exists() or link.is_symlink():
        # A provider (Steam/Paradox) already materialised it; leave it alone.
        if link.is_dir() and any(link.iterdir()):
            return link
        try:
            link.unlink()
        except OSError:
            return link
    try:
        link.symlink_to(workshop_folder, target_is_directory=True)
        return link
    except OSError:
        pass
    if os.name == "nt":
        try:
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link), str(workshop_folder)],
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result.returncode == 0:
                return link
        except (OSError, subprocess.SubprocessError):
            pass
    return workshop_folder


def _make_mod_from_descriptor(
    game: GameInstall,
    profile: LoadProfile,
    descriptor: Path,
    *,
    source_hint: str = "",
    workshop_folder: Path | None = None,
) -> Mod | None:
    values = _parse_descriptor(descriptor)
    remote_id = str(values.get("remote_file_id", "")).strip()
    name = str(values.get("name", "")).strip() or descriptor.stem
    supported = str(values.get("supported_version", "")).strip()
    version = str(values.get("version", "")).strip()
    tags = _descriptor_tags(descriptor)
    author = str(values.get("author", "")).strip()
    description = str(values.get("description", "")).strip()

    raw_path = str(values.get("path", "")).strip()
    target: Path | None = None
    if raw_path:
        target = game.game_data_dir / raw_path.replace("\\", "/")
        try:
            target = target.resolve()
        except OSError:
            pass
    elif workshop_folder:
        target = workshop_folder
    elif remote_id:
        target = _find_workshop_folder(game, remote_id)

    source = source_hint or ("workshop" if remote_id else "local")
    broken = False
    reason = ""
    if target is None or not target.is_dir():
        broken = True
        reason = "找不到 MOD 内容目录"
    elif not is_within(target, game.game_data_dir) and source not in ("workshop",):
        broken = True
        reason = "MOD 目录位于游戏数据目录之外"

    mod_rel = _safe_rel(descriptor, game)
    is_profile_entry = (
        is_within(descriptor, game.mod_dir) and descriptor.parent == game.mod_dir
    )
    if not is_profile_entry:
        # Descriptors inside the workshop folder or a local mod sub-folder are
        # not load-order entries; use/generate the canonical wrapper under
        # Documents/mod instead.
        if remote_id:
            mod_rel = f"mod/ugc_{safe_filename(remote_id, fallback='workshop')}.mod"
        else:
            mod_rel = f"mod/{safe_filename(name, fallback='mod')}.mod"

    enabled = profile.is_mod_enabled(mod_rel)
    managed = bool(_read_marker(target).get("managed")) if target and target.is_dir() else False
    if target and target.is_dir():
        marker = _read_marker(target)
        source = str(marker.get("source") or source)
        if marker.get("managed"):
            managed = True

    return Mod(
        name=name,
        dir_name=(target.name if target else descriptor.parent.name),
        path=target,
        descriptor_path=descriptor if is_profile_entry else None,
        mod_rel=mod_rel,
        source=source,
        enabled=enabled,
        remote_id=remote_id,
        version=version,
        supported_version=supported,
        tags=tags,
        author=author,
        description=description,
        picture=(
            (target / str(values.get("picture"))).resolve()
            if target and values.get("picture")
            else (target / "thumbnail.png" if target and (target / "thumbnail.png").is_file() else None)
        ),
        deletable=bool(target and target.is_dir() and source in ("local", "github", "unregistered")),
        broken=broken,
        reason=reason,
        managed=managed,
        install_url=str(_read_marker(target).get("url", "")) if target else "",
    )


def _find_workshop_folder(game: GameInstall, remote_id: str) -> Path | None:
    for folder in game.workshop_candidates():
        candidate = folder / str(remote_id)
        if candidate.is_dir():
            return candidate
    return None


def scan_mods(game: GameInstall, profile: LoadProfile) -> list[Mod]:
    """Discover registered, workshop and unregistered MODs."""
    mod_dir = game.mod_dir
    try:
        mod_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        # Read-only profiles (or sandboxed screenshots) should still list
        # workshop content instead of failing the whole page.
        pass
    found: list[Mod] = []
    seen_paths: set[str] = set()
    seen_rel: set[str] = set()

    def add(mod: Mod | None) -> None:
        if not mod:
            return
        key = str(mod.path.resolve()).casefold() if mod.path else mod.mod_rel.casefold()
        if key in seen_paths or mod.mod_rel.casefold() in seen_rel:
            return
        seen_paths.add(key)
        seen_rel.add(mod.mod_rel.casefold())
        found.append(mod)

    # 1. Descriptors registered directly in Documents/mod.
    descriptors = sorted(mod_dir.glob("*.mod"))
    for descriptor in descriptors:
        values = _parse_descriptor(descriptor)
        remote_id = str(values.get("remote_file_id", "")).strip()
        workshop_folder = _find_workshop_folder(game, remote_id) if remote_id else None
        add(
            _make_mod_from_descriptor(
                game,
                profile,
                descriptor,
                source_hint="workshop" if remote_id else "",
                workshop_folder=workshop_folder,
            )
        )

    # 2. Workshop content not registered yet (e.g. subscribed outside the launcher).
    for workshop_root in game.workshop_candidates():
        try:
            children = sorted(workshop_root.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for child in children:
            if not child.is_dir() or not child.name.isdigit():
                continue
            if str(child.resolve()).casefold() in seen_paths:
                continue
            inner = child / "descriptor.mod"
            if inner.is_file():
                mod = _make_mod_from_descriptor(
                    game,
                    profile,
                    inner,
                    source_hint="workshop",
                    workshop_folder=child,
                )
            else:
                mod_rel = f"mod/ugc_{child.name}.mod"
                mod = Mod(
                    name=child.name,
                    dir_name=child.name,
                    path=child,
                    descriptor_path=None,
                    mod_rel=mod_rel,
                    source="workshop",
                    enabled=profile.is_mod_enabled(mod_rel),
                    remote_id=child.name,
                    deletable=False,
                    install_url=f"https://steamcommunity.com/sharedfiles/filedetails/?id={child.name}",
                )
            if mod:
                # Workshop scans must never claim a descriptor in the workshop
                # folder as the profile entry.
                mod.descriptor_path = mod_dir / f"ugc_{child.name}.mod"
                mod.mod_rel = f"mod/ugc_{child.name}.mod"
                mod.enabled = profile.is_mod_enabled(mod.mod_rel)
                add(mod)

    # 3. Local folders with descriptor.mod that are not registered at top level.
    try:
        entries = sorted(mod_dir.iterdir(), key=lambda p: p.name.casefold())
    except OSError:
        entries = []
    for folder in entries:
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        if str(folder.resolve()).casefold() in seen_paths:
            continue
        inner = folder / "descriptor.mod"
        if not inner.is_file():
            continue
        mod = _make_mod_from_descriptor(game, profile, inner, source_hint="unregistered")
        if mod:
            mod.mod_rel = f"mod/{safe_filename(folder.name, fallback='mod')}.mod"
            mod.enabled = profile.is_mod_enabled(mod.mod_rel)
            mod.deletable = True
            add(mod)

    found.sort(key=lambda m: (not m.enabled, m.name.casefold()))
    return found


def ensure_enable_ready(mod: Mod, game: GameInstall) -> str:
    """Make sure a descriptor the game can load exists; return profile-relative path."""
    mod_dir = game.mod_dir
    mod_dir.mkdir(parents=True, exist_ok=True)
    if mod.source == "workshop" and mod.remote_id and mod.path:
        link = _link_workshop(game, mod.path, mod.remote_id)
        wrapper = mod_dir / f"ugc_{safe_filename(mod.remote_id, fallback='workshop')}.mod"
        values = _parse_descriptor(mod.path / "descriptor.mod") if (mod.path / "descriptor.mod").is_file() else {}
        _write_wrapper(
            wrapper,
            name=mod.name,
            path_value=f"mod/{link.name}",
            supported_version=mod.supported_version or str(values.get("supported_version", "")),
            version=mod.version or str(values.get("version", "")),
            remote_id=mod.remote_id,
        )
        mod.descriptor_path = wrapper
        mod.mod_rel = f"mod/{wrapper.name}"
        return mod.mod_rel
    if (
        mod.descriptor_path
        and mod.descriptor_path.parent == mod_dir
        and is_within(mod.descriptor_path, mod_dir)
        and mod.descriptor_path.is_file()
    ):
        return _safe_rel(mod.descriptor_path, game)
    if mod.path and mod.path.is_dir():
        wrapper = _wrapper_for(mod_dir, mod.dir_name or mod.name)
        _write_wrapper(
            wrapper,
            name=mod.name,
            path_value=f"mod/{mod.path.name}",
            supported_version=mod.supported_version,
            version=mod.version,
        )
        mod.descriptor_path = wrapper
        mod.mod_rel = f"mod/{wrapper.name}"
        return mod.mod_rel
    raise ModError("无法为该 MOD 创建加载描述文件。")


def needs_review(mod: Mod, game: GameInstall | None) -> bool:
    return mod.broken or bool(game and version_status(mod.supported_version, game)[1] == "red")


def update_mods(mods: list[Mod], enabled: bool, game: GameInstall,
                profile: LoadProfile) -> tuple[int, list[str]]:
    """Prepare descriptors individually, then commit the load order once."""
    pending = []
    errors = []
    before = profile.enabled_mods.copy()
    for mod in mods:
        if mod.enabled == enabled:
            continue
        if enabled and mod.broken:
            errors.append(f"{mod.name}：{mod.reason or '缺少 MOD 文件'}")
            continue
        try:
            rel = ensure_enable_ready(mod, game) if enabled else mod.mod_rel
        except (OSError, ModError) as exc:
            errors.append(f"{mod.name}：{exc}")
            continue
        pending.append((mod, rel))
    if pending:
        for _, rel in pending:
            profile.set_mod_enabled(rel, enabled)
        try:
            profile.save()
        except (OSError, ProfileError) as exc:
            profile.enabled_mods = before
            raise ModError(str(exc)) from exc
        for mod, _ in pending:
            mod.enabled = enabled
    return len(pending), errors


def set_mod_enabled(mod: Mod, enabled: bool, game: GameInstall, profile: LoadProfile) -> None:
    _, errors = update_mods([mod], enabled, game, profile)
    if errors:
        raise ModError(errors[0])


def delete_mod(mod: Mod, game: GameInstall) -> str:
    """Delete a locally managed MOD. Workshop content is never removed."""
    if mod.source == "workshop":
        raise ModError("创意工坊 MOD 受 Steam 管理。请在 Steam 中取消订阅，启动器只会解除加载。")
    if not mod.path or not mod.path.is_dir():
        raise ModError("找不到 MOD 目录。")
    root = game.mod_dir
    try:
        resolved = mod.path.resolve()
    except OSError as exc:
        raise ModError(f"无法解析 MOD 目录：{exc}") from exc
    if not is_within(resolved, root) or resolved == root:
        raise ModError("出于安全考虑，只允许删除游戏数据目录 mod 内的 MOD。")
    if mod.path.is_symlink():
        raise ModError("该 MOD 目录是链接，启动器不会删除链接目标。")
    deleted_mb = _folder_size(mod.path)
    try:
        shutil.rmtree(mod.path)
    except OSError as exc:
        raise ModError(f"删除失败：{exc}") from exc
    if mod.descriptor_path and mod.descriptor_path.is_file() and is_within(
        mod.descriptor_path, root
    ):
        try:
            mod.descriptor_path.unlink()
        except OSError:
            pass
    # Local folders are registered through a generated top-level ``.mod``
    # wrapper; remove that wrapper too so the load order does not keep a
    # dangling entry.
    if mod.mod_rel.startswith("mod/"):
        wrapper = root / mod.mod_rel[4:]
        if wrapper.parent == root and wrapper.is_file() and is_within(wrapper, root):
            try:
                wrapper.unlink()
            except OSError:
                pass
    return f"已删除 {mod.name}（{human_bytes(deleted_mb)}）"


def _folder_size(path: Path) -> int:
    total = 0
    try:
        for item in path.rglob("*"):
            if item.is_file():
                try:
                    total += item.stat().st_size
                except OSError:
                    pass
    except OSError:
        return 0
    return total


def install_zip(
    archive: Path,
    game: GameInstall,
    profile: LoadProfile,
    *,
    name_hint: str = "",
    url: str = "",
    repo: str = "",
) -> Mod:
    """Safely extract a downloaded MOD archive and register it."""
    archive = Path(archive)
    if not archive.is_file():
        raise ModError("下载文件不存在。")
    if archive.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ModError(f"压缩包过大（上限 {human_bytes(MAX_ARCHIVE_BYTES)}）。")
    mod_dir = game.mod_dir
    mod_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="stellaris-mod-") as tmp:
        temp = Path(tmp)
        try:
            with zipfile.ZipFile(archive) as zf:
                infos = zf.infolist()
                if len(infos) > MAX_ARCHIVE_FILES:
                    raise ModError("压缩包内文件过多，已中止。")
                total = 0
                for info in infos:
                    if info.is_dir():
                        continue
                    name = info.filename.replace("\\", "/")
                    if name.startswith("/") or ".." in Path(name).parts:
                        raise ModError("压缩包包含不安全的路径，已中止。")
                    total += info.file_size
                if total > MAX_ARCHIVE_BYTES * 2:
                    raise ModError("解压后体积过大，已中止。")
                zf.extractall(temp)
        except zipfile.BadZipFile as exc:
            raise ModError("不是有效的 .zip 文件。") from exc
        except (OSError, RuntimeError) as exc:
            raise ModError(f"解压失败：{exc}") from exc

        descriptor = _pick_descriptor(temp)
        if descriptor:
            root = descriptor.parent
            values = _parse_descriptor(descriptor)
            name = str(values.get("name", "")).strip() or name_hint or root.name
            supported = str(values.get("supported_version", "")).strip()
            version = str(values.get("version", "")).strip()
        else:
            root = _pick_content_root(temp)
            name = name_hint or root.name
            supported = ""
            version = ""
            values = {}

        if not root.is_dir():
            raise ModError("压缩包内没有可安装的 MOD 内容。")
        clean_name = safe_filename(name, fallback="mod")
        destination = mod_dir / clean_name
        counter = 2
        while destination.exists():
            destination = mod_dir / f"{clean_name} ({counter})"
            counter += 1
        shutil.copytree(
            root,
            destination,
            ignore=shutil.ignore_patterns(*IGNORED_NAMES, "*.zip"),
        )
        _write_marker(
            destination,
            {
                "schema": 1,
                "source": "github" if repo else "local",
                "repo": repo,
                "url": url,
                "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "managed": True,
            },
        )
        wrapper = _wrapper_for(mod_dir, destination.name)
        _write_wrapper(
            wrapper,
            name=name,
            path_value=f"mod/{destination.name}",
            supported_version=supported,
            version=version,
        )
        mod = Mod(
            name=name,
            dir_name=destination.name,
            path=destination,
            descriptor_path=wrapper,
            mod_rel=f"mod/{wrapper.name}",
            source="github" if repo else "local",
            enabled=False,
            supported_version=supported,
            version=version,
            deletable=True,
            managed=True,
            install_url=url or (f"https://github.com/{repo}" if repo else ""),
        )
        mod.enabled = profile.is_mod_enabled(mod.mod_rel)
        return mod


def _pick_descriptor(root: Path) -> Path | None:
    candidates: list[Path] = []
    for path in root.rglob("*.mod"):
        if path.name.lower() == "descriptor.mod" or path.suffix.lower() == ".mod":
            try:
                rel = path.relative_to(root)
            except ValueError:
                continue
            if len(rel.parts) <= 3:
                candidates.append(path)
    if not candidates:
        return None
    candidates.sort(key=lambda p: (len(p.relative_to(root).parts), len(str(p))))
    return candidates[0]


def _pick_content_root(temp: Path) -> Path:
    entries = [p for p in temp.iterdir() if p.name not in IGNORED_NAMES]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return temp
