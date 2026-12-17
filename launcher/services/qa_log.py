"""Append-only training log for questions asked to the in-app AI.

Two representations are produced for every successful answer:

* ``guide-qa.md`` – human-readable notes with metadata and separators.
* ``guide-qa.jsonl`` – one JSON object per line, convenient for later
  fine-tuning or retrieval-augmented datasets.

The log is deliberately local-only.  API keys and raw HTTP payloads are never
written here.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

MARKDOWN_FILE = "guide-qa.md"
JSONL_FILE = "guide-qa.jsonl"

HEADER = """# Stellaris 攻略问答训练记录

> 由「STL」自动生成。每条回答都包含问题、答案、模型与服务元数据。
> 可用于后续整理 SFT / RAG / 评测数据；原文会保留，便于人工复核。
> 分隔线 `---` 用于区分条目，请不要手工删除。

"""


class QALogStore:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.markdown_path = self.directory / MARKDOWN_FILE
        self.jsonl_path = self.directory / JSONL_FILE
        self._lock = threading.Lock()
        self.ensure()

    def ensure(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        if not self.markdown_path.exists():
            self.markdown_path.write_text(HEADER, encoding="utf-8", newline="\n")
        if not self.jsonl_path.exists():
            self.jsonl_path.touch()

    def count(self) -> int:
        try:
            with self.jsonl_path.open("r", encoding="utf-8", errors="replace") as handle:
                return sum(1 for line in handle if line.strip())
        except OSError:
            return 0

    def append(
        self,
        question: str,
        answer: str,
        *,
        reference: str = "",
        source_url: str = "",
        model: str = "",
        provider: str = "",
        game_version: str = "",
        language: str = "zh-CN",
        tags: Iterable[str] = (),
    ) -> dict[str, Any]:
        question = (question or "").strip()
        answer = (answer or "").strip()
        if not question or not answer:
            raise ValueError("问题和答案都不能为空。")
        now = datetime.now().astimezone()
        with self._lock:
            index = self.count() + 1
            entry: dict[str, Any] = {
                "index": index,
                "id": f"{now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}",
                "timestamp": now.isoformat(timespec="seconds"),
                "question": question,
                "answer": answer,
                "reference": (reference or "").strip(),
                "source_url": (source_url or "").strip(),
                "model": (model or "").strip(),
                "provider": (provider or "").strip(),
                "game_version": (game_version or "").strip(),
                "language": (language or "zh-CN").strip(),
                "tags": [str(tag) for tag in tags if str(tag).strip()],
            }
            line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
            with self.jsonl_path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(line + "\n")
            with self.markdown_path.open(
                "a", encoding="utf-8", newline="\n"
            ) as handle:
                handle.write(self._markdown_block(entry))
        return entry

    @staticmethod
    def _markdown_block(entry: dict[str, Any]) -> str:
        meta = [
            f"记录 #{entry['index']}",
            f"时间：{entry['timestamp']}",
        ]
        if entry.get("model"):
            provider = f"（{entry['provider']}）" if entry.get("provider") else ""
            meta.append(f"模型：{entry['model']}{provider}")
        if entry.get("game_version"):
            meta.append(f"游戏版本：{entry['game_version']}")
        if entry.get("reference"):
            meta.append(f"参考：{entry['reference']}")
        if entry.get("source_url"):
            meta.append(f"来源：{entry['source_url']}")
        return (
            "---\n\n"
            + " · ".join(meta)
            + "\n\n### 问题\n\n"
            + entry["question"]
            + "\n\n### 回答\n\n"
            + entry["answer"]
            + "\n\n"
        )

    def entries(self, limit: int = 50) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        try:
            with self.jsonl_path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict):
                        rows.append(item)
        except OSError:
            return []
        if limit > 0:
            rows = rows[-limit:]
        return rows

    def clear(self) -> int:
        with self._lock:
            removed = self.count()
            self.jsonl_path.write_text("", encoding="utf-8")
            self.markdown_path.write_text(HEADER, encoding="utf-8", newline="\n")
        return removed
