"""Application entry point.

Run with ``python main.py`` from the project root, or ``python -m launcher``.
"""

from __future__ import annotations

import logging
import os
import sys
import traceback
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from launcher.constants import APP_TITLE, APP_TITLE_EN, APP_VERSION
from launcher.paths import default_home, logs_dir, resource_path, start_storage
from launcher.storage import cancel_pending, read_pointer, write_pointer
from launcher.ui.main_window import LauncherWindow
from launcher.ui.theme import apply_theme

logger = logging.getLogger("stellaris_launcher")


def _configure_logging() -> None:
    path = logs_dir() / "launcher.log"
    handler = RotatingFileHandler(path, maxBytes=1_500_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s  %(levelname)-7s  %(name)s  %(message)s")
    )
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(levelname)s  %(message)s"))
        root.addHandler(console)
    logger.info("starting %s %s on %s", APP_TITLE_EN, APP_VERSION, sys.platform)


def _install_excepthook(app: QApplication) -> None:
    def handle(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.critical("unhandled exception\n%s", detail)
        QMessageBox.critical(
            None,
            f"{APP_TITLE} 遇到错误",
            f"启动器遇到未处理的错误：\n{exc_value}\n\n详细信息已写入日志。",
        )

    sys.excepthook = handle


def main() -> int:
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "STL.Desktop.1"
            )
        except Exception:  # noqa: BLE001
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE_EN)
    app.setApplicationDisplayName(APP_TITLE)
    app.setOrganizationName("STL")
    app.setApplicationVersion(APP_VERSION)
    icon_path = resource_path("assets", "app.png")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    apply_theme(app)
    if "--self-test" in sys.argv:
        return run_self_test(app)
    try:
        start_storage()
    except (OSError, ValueError, RuntimeError) as exc:
        base = default_home()
        try:
            record = read_pointer(base)
        except (OSError, ValueError):
            QMessageBox.critical(None, "存储位置无法读取", f"{exc}\\n{base}")
            return 1
        cancel = "取消待切换操作并使用原目录" if record.get("pending") else "改用默认目录"
        choice = QMessageBox.question(
            None, "存储位置不可用", f"{exc}\\n\\n是否{cancel}？原文件将保留。选择否可退出并检查磁盘。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if choice != QMessageBox.StandardButton.Yes:
            return 1
        try:
            write_pointer(base, cancel_pending(record) if record.get("pending") else {})
            start_storage()
        except (OSError, ValueError, RuntimeError) as err:
            QMessageBox.critical(None, "无法打开原目录", str(err))
            return 1
    _configure_logging()
    _install_excepthook(app)

    window = LauncherWindow()
    window.show()
    logger.info("window ready")
    return app.exec()


def run_self_test(app):
    """Smoke-test the packaged GUI without touching the player's profile or network."""
    import tempfile
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QImageReader

    class OfflineWindow(LauncherWindow):
        def _detect(self, explicit=None):
            return None

        def _load_news(self, **kwargs):
            pass

        def run_task(self, *args, **kwargs):
            pass

    with tempfile.TemporaryDirectory(prefix="STL-test-") as folder:
        os.environ["STELLARIS_LAUNCHER_HOME"] = folder
        start_storage()
        window = OfflineWindow()
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        window.show()
        for name in window.pages:
            window.navigate(name, persist=False)
            app.processEvents()
        formats = {bytes(kind) for kind in QImageReader.supportedImageFormats()}
        valid = (window.windowTitle() == "STL 1.0" and not window.windowIcon().isNull()
                 and bool(window.catalog.items) and len(window.pages) == 7
                 and {b"png", b"jpeg", b"webp"} <= formats
                 and window.guide_page.translation and window.discover_page.translation
                 and not window.grab().isNull())
        QTimer.singleShot(50, window.close)
        code = app.exec()
        return code if valid else 3


if __name__ == "__main__":
    raise SystemExit(main())
