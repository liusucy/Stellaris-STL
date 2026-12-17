"""Data directory validation, verified migration and boot-time selection."""
from __future__ import annotations

import hashlib
import json
import stat
from dataclasses import dataclass, field
import os
import shutil
import tempfile
from pathlib import Path

POINTER = "storage.json"
CORE = {"state.json", "cache", "training", "wallpapers"}
LOGS = {"launcher.log", "launcher.log.1", "launcher.log.2", "launcher.log.3"}
APP_ITEMS = {"config.json", "logs"} | CORE
last_move = ""
GAME_ITEMS = {"logs", "save games", "mod", "dlc_load.json", "dlc_load.json.bak",
              "settings.txt", "pdx_settings.txt", "user_empire_designs.txt",
              "user_empire_designs_v3.4.txt", "custom_shortcuts.txt", "screenshots"}


def directory(raw: str) -> Path:
    path = Path(os.path.expandvars(raw.strip().strip('"'))).expanduser()
    if not path.is_absolute() or not path.name:
        raise ValueError("请选择专用文件夹，不能使用相对路径或磁盘根目录。")
    path = path.resolve()
    if not path.name or path == Path.home().resolve():
        raise ValueError("请在此位置新建专用子目录。")
    return path


def separate(target: Path, *others: Path | None):
    target = target.resolve()
    for root in others:
        if root is None:
            continue
        root = root.resolve()
        if target.is_relative_to(root) or root.is_relative_to(target):
            raise ValueError(f"数据目录不能相同或互相嵌套。请另选文件夹。\n{root}")


def writable(target: Path):
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target, prefix=".stellaris-write-"):
        pass


def linked(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def check_path(path: Path, root: Path):
    if not path.is_relative_to(root) or path.resolve() != path or linked(path):
        raise ValueError(f"路径发生变化或包含链接，已停止迁移。{path}")


def stamp(path: Path):
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or linked(path):
        raise ValueError(f"文件类型发生变化。{path}")
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns


def digest(path: Path, expected: tuple):
    if stamp(path) != expected:
        raise ValueError(f"文件已变化。{path}")
    with path.open("rb") as f:
        result = hashlib.file_digest(f, "sha256").digest()
    if stamp(path) != expected:
        raise ValueError(f"校验期间文件发生变化。{path}")
    return result


@dataclass
class Transfer:
    source: Path
    target: Path
    files: list = field(default_factory=list)
    folders: list = field(default_factory=list)
    skipped: int = 0

    def verify_file(self, entry):
        src, dst, before, after, checksum = entry
        check_path(src, self.source)
        check_path(dst, self.target)
        if digest(dst, after) != checksum or digest(src, before) != checksum:
            raise ValueError(f"文件校验不一致，已保留原文件。{src}")

    def finish(self) -> str:
        """Called only once the new location is active. Never remove a whole tree."""
        removed = 0
        for entry in self.files:
            try:
                self.verify_file(entry)
                src, dst, before, after, _ = entry
                if stamp(src) == before and stamp(dst) == after:
                    src.unlink()
                    removed += 1
            except (OSError, ValueError, RuntimeError):
                continue
        for folder in reversed(self.folders):
            try:
                check_path(folder, self.source)
                folder.rmdir()  # Only succeeds for an empty directory.
            except (OSError, ValueError, RuntimeError):
                pass
        kept = len(self.files) - removed + self.skipped
        return f"已清理 {removed} 个旧文件。" + (f"另有 {kept} 项保留在 {self.source}。" if kept else "")


def selected(item, game):
    return item.name.lower() in (GAME_ITEMS if game else APP_ITEMS) or (
        game and item.match("user_empire_designs*.txt"))


def stage(source: Path, dest: Path, *, game=False, names=None) -> Transfer:
    """Copy only managed content. No source modification before commit."""
    separate(dest, source)
    if linked(source) or linked(dest) or not source.is_dir():
        raise ValueError("请检查来源目录和目标目录，不能使用链接。")
    source, dest = source.resolve(), dest.resolve()
    writable(dest)
    move = Transfer(source, dest)

    def visit(src, dst):
        if linked(src):
            move.skipped += 1
            return
        check_path(src, source)
        check_path(dst, dest)
        if src.parent == source:
            is_folder = src.name.lower() in ({"save games", "mod", "screenshots", "logs"}
                                              if game else {"logs", "cache", "training", "wallpapers"})
            if is_folder != src.is_dir():
                raise ValueError(f"数据类型不符合预期。{src}")
        if src.is_dir():
            dst.mkdir(exist_ok=True)
            move.folders.append(src)
            for item in src.iterdir():
                visit(item, dst / item.name)
            return
        before = stamp(src)
        checksum = digest(src, before)
        if not dst.exists():
            with src.open("rb") as reader, dst.open("xb") as writer:
                shutil.copyfileobj(reader, writer, 1024 * 1024)
                writer.flush()
                os.fsync(writer.fileno())
            shutil.copystat(src, dst)
        elif not dst.is_file() or src.samefile(dst) or digest(dst, stamp(dst)) != checksum:
            raise ValueError(f"目标有冲突，未覆盖文件。请使用空目录或先处理此文件。{dst}")
        move.files.append((src, dst, before, stamp(dst), checksum))

    for item in sorted(source.iterdir(), key=lambda p: p.name == "config.json"):
        if (item.name.lower() in names if names is not None else selected(item, game)):
            visit(item, dest / item.name)
    for entry in move.files:
        move.verify_file(entry)
    return move


def copy_selected(source: Path, dest: Path, *, game=False) -> int:
    if dest.exists() and any(dest.iterdir()):
        raise ValueError("复制需要一个空的目标目录。")
    return stage(source, dest, game=game).skipped


def read_pointer(base: Path) -> dict:
    path = base / POINTER
    if not path.exists():
        return {}
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict) or any(not isinstance(record.get(k, ""), str)
                                           for k in ("active", "pending")):
        raise ValueError("存储位置记录无法解析。")
    for name in ("locations", "next_locations"):
        value = record.get(name, {})
        if not isinstance(value, dict) or any(not isinstance(value.get(k, ""), str)
                                             for k in ("config", "logs")):
            raise ValueError("配置或日志位置记录无法解析。")
    return record


def write_pointer(base: Path, record: dict):
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=base,
                                     prefix=".location-", delete=False) as f:
        temp = Path(f.name)
        json.dump(record, f, ensure_ascii=False, indent=2)
    try:
        os.replace(temp, base / POINTER)
    finally:
        temp.unlink(missing_ok=True)


def current(base: Path) -> Path:
    raw = read_pointer(base).get("active")
    return directory(raw) if raw else base


def pending(base: Path) -> Path | None:
    raw = read_pointer(base).get("pending")
    return directory(raw) if raw else None


def check_config(target: Path) -> None:
    config = target / "config.json"
    if linked(config) or not config.is_file():
        raise ValueError("非空目录缺少启动器配置，请选择空目录或已有的启动器数据目录。")
    data = json.loads(config.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not {"game_path", "docs_path", "ai_provider"} <= data.keys():
        raise ValueError("该配置文件不属于STL。")


def check_destination(base, target):
    for item in target.iterdir():
        if target != base or selected(item, False):
            raise ValueError(f"请使用空的启动器目录。未覆盖已有内容。{item}")


def schedule(base: Path, target: Path, *, reuse: bool, move: bool = False):
    record = read_pointer(base)
    active = current(base)
    if target == active:
        record.pop("pending", None)
        record.pop("reuse", None)
        record.pop("move", None)
    else:
        separate(target, active)
        if target != base:
            separate(target, base)
        writable(target)
        if move:
            if reuse:
                raise ValueError("迁移不能覆盖已有启动器配置。")
            check_destination(base, target)
        elif reuse:
            check_config(target)
        elif any(p.name != POINTER or target != base for p in target.iterdir()):
            raise ValueError("请选择一个空目录。")
        record.update(pending=str(target), reuse=reuse, move=move)
    write_pointer(base, record)


@dataclass(frozen=True)
class Layout:
    home: Path
    config: Path
    logs: Path

    @classmethod
    def make(cls, home, config="", logs=""):
        return cls(home, directory(config) if config else home,
                   directory(logs) if logs else home / "logs")

    def overrides(self):
        return {"config": str(self.config) if self.config != self.home else "",
                "logs": str(self.logs) if self.logs != self.home / "logs" else ""}

    def changes(self, other):
        for label, old, new, names in (
                ("启动器数据", self.home, other.home, CORE),
                ("配置文件", self.config, other.config, {"config.json"}),
                ("日志目录", self.logs, other.logs, LOGS)):
            if old != new:
                yield label, old, new, names


def layout(base: Path, *, planned=False, home=None):
    record = read_pointer(base)
    if planned and record.get("pending"):
        home = directory(record["pending"])
        fields = record.get("next_locations", {})
    else:
        home = home or (directory(record["active"]) if record.get("active") else base)
        fields = record.get("locations", {})
    return Layout.make(home, fields.get("config"), fields.get("logs"))


def validate_layout(base, old, new, *, boot=False):
    if new.home != old.home:
        separate(new.home, old.home)
    if new.home != base:
        separate(new.home, base)
    if new.config != new.home:
        separate(new.config, base, new.home, old.home, new.logs)
    if new.logs != new.home / "logs":
        separate(new.logs, base, new.home, old.home, new.config)
    for prior in (old.config, old.logs):
        if prior not in (old.home, old.home / "logs"):
            separate(new.home, prior)
    for label, src, dst, names in old.changes(new):
        separate(dst, src)
        if boot and not dst.is_dir():
            raise OSError(f"{label}目标不可用。{dst}")
        writable(dst)
        for item in dst.iterdir():
            if item.name.lower() in names:
                raise ValueError(f"目标已存在同名数据，请使用空目录。{item}")


def cancel_pending(record):
    return {k: v for k, v in record.items()
            if k not in ("next_locations", "pending", "move", "reuse")}


def plan_layout(base, new):
    old = layout(base)
    validate_layout(base, old, new)
    record = cancel_pending(read_pointer(base))
    if new != old:
        record.update(pending=str(new.home), next_locations=new.overrides())
    write_pointer(base, record)


def activate_layout(base, record):
    global last_move
    old, new = layout(base), layout(base, planned=True)
    check_config(old.config)
    validate_layout(base, old, new, boot=True)
    batches = []
    for label, src, dst, names in old.changes(new):
        if names == LOGS and not src.exists() and src == old.home / "logs":
            continue
        batches.append((label, stage(src, dst, names=names)))
    check_config(new.config)
    writable(new.logs)
    for _, batch in batches:
        for entry in batch.files:
            batch.verify_file(entry)
    if read_pointer(base) != record:
        raise ValueError("迁移期间位置记录发生变化，请重试。")
    active = {"locations": new.overrides()}
    if new.home != base:
        active["active"] = str(new.home)
    write_pointer(base, active)
    if layout(base) == new:
        last_move = "\n".join(label + "已迁移。" + batch.finish() for label, batch in batches)
    return new.home


def activate(base: Path) -> Path:
    """Execute the requested switch before logging, cache and services are opened."""
    global last_move
    last_move = ""
    record = read_pointer(base)
    source = current(base)
    target = pending(base)
    if target is not None and "next_locations" in record:
        return activate_layout(base, record)
    if target is None:
        locations = layout(base)
        if locations.config != source:
            check_config(locations.config)
        if locations.logs != source / "logs" and not locations.logs.is_dir():
            raise OSError(f"日志目录不可用，请检查磁盘连接。{locations.logs}")
        if source != base and not source.is_dir():
            raise OSError(f"启动器数据目录不可用，请检查磁盘连接。\n{source}")
        return source
    separate(target, source)
    if target != base:
        separate(target, base)
    if not target.is_dir():
        raise OSError(f"目标目录不可用。\n{target}")
    writable(target)
    transfer = None
    if record.get("move") is True and not record.get("reuse"):
        check_config(source)
        check_destination(base, target)
        transfer = stage(source, target)
    elif not record.get("reuse"):  # Preserve the 1.3.0 copy-only promise.
        check_config(source)
        copy_selected(source, target)
    check_config(target)
    if record != read_pointer(base):
        raise ValueError("存储位置已被其他进程更改，迁移已中止。")
    write_pointer(base, {"active": str(target)} if target != base else {})
    if transfer and current(base) == target:
        last_move = "启动器数据已迁移。" + transfer.finish()
    return target
