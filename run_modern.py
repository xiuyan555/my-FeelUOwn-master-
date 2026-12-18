# -*- coding: utf-8 -*-
"""Optional polished-UI launcher for the FeelUOwn 5.1.2 source tree.

Run this file beside pyproject.toml with the project's GUI interpreter.
Theme switching, light/dark stylesheets, the horizontal now-playing layout
and the new features are part of the application itself; this launcher only
adds cover placeholders and an empty-homepage guide.

This is a custom add-on, not an official FeelUOwn release. Internal GUI APIs
may change in later FeelUOwn versions.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parent
_INSTALLED = False


def prepare_process() -> None:
    """Change only this process's environment before importing Qt/mpv."""
    if not (ROOT / "feeluown" / "gui" / "theme.py").is_file():
        raise RuntimeError(
            "请把 run_modern.py 放到项目根目录："
            "与 pyproject.toml、feeluown 文件夹在同一层。"
        )
    os.chdir(ROOT)

    if sys.platform == "win32":
        # Exclude the Conda root identified in this conversation and roots
        # inherited from an active Conda shell. No permanent PATH change.
        roots = [r"D:\ancan"]
        roots.extend(
            value for name, value in os.environ.items()
            if name == "CONDA_PREFIX" or name.startswith("CONDA_PREFIX_")
        )
        normalized_roots = [
            os.path.normcase(os.path.abspath(p)).rstrip("\\/")
            for p in roots if p
        ]
        entries = []
        for entry in os.environ.get("PATH", "").split(os.pathsep):
            clean = entry.strip().strip('"')
            if not clean:
                continue
            candidate = os.path.normcase(os.path.abspath(clean)).rstrip("\\/")
            if any(candidate == root or candidate.startswith(root + os.sep)
                   for root in normalized_roots):
                continue
            entries.append(entry)
        os.environ["PATH"] = os.pathsep.join(entries)
        dll = ROOT / "native" / "mpv-1.dll"
        if not dll.is_file():
            dll = ROOT / "demo-home" / "mpv-1.dll"
        if dll.is_file():
            os.environ["MPV_DYLIB_PATH"] = str(dll)

    for name in ("PYTHONHOME", "PYTHONPATH", "QT_PLUGIN_PATH",
                 "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_STYLE_OVERRIDE"):
        os.environ.pop(name, None)
    # Do not erase QT_QPA_PLATFORM: developers may use offscreen for tests.


def install_modern_ui() -> None:
    """Install optional visual hooks before FeelUOwn creates its widgets.

    Theme switching and the modern light/dark stylesheets are now built into
    FeelUOwn itself, so this launcher no longer replaces ThemeManager.
    """
    global _INSTALLED
    if _INSTALLED:
        return
    _install_cover_placeholder()
    _install_empty_homepage()
    _INSTALLED = True


def _install_cover_placeholder() -> None:
    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import (
        QColor, QFont, QLinearGradient, QPainter, QPalette, QPen,
    )
    from feeluown.gui.widgets.cover_label import CoverLabel

    original_paint = CoverLabel.paintEvent

    def paint_cover(widget, event) -> None:
        if widget.drawer.get_img() is not None:
            # Preserve real artwork and the original image-loading pipeline.
            original_paint(widget, event)
            return
        painter = QPainter(widget)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            side = max(
                1.0,
                min(float(widget.width()), float(widget.height()), 380.0) - 2,
            )
            rect = QRectF((widget.width() - side) / 2,
                          (widget.height() - side) / 2, side, side)
            palette = widget.palette()
            alt = palette.color(QPalette.ColorRole.AlternateBase)
            base = palette.color(QPalette.ColorRole.Base)
            disc = palette.color(QPalette.ColorRole.Midlight)
            ring = palette.color(QPalette.ColorRole.Mid)
            ink = palette.color(QPalette.ColorRole.Text)
            hint = palette.color(QPalette.ColorRole.PlaceholderText)
            gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
            gradient.setColorAt(0.0, alt)
            gradient.setColorAt(1.0, base)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(rect, min(18.0, side / 7), min(18.0, side / 7))
            center = QPointF(
                rect.center().x(),
                rect.top() + side * (0.43 if side > 150 else 0.5),
            )
            radius = side * 0.25
            painter.setBrush(QColor(disc.red(), disc.green(), disc.blue(), 190))
            painter.drawEllipse(center, radius, radius)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ring, max(1.0, side / 250)))
            for fraction in (0.76, 0.90):
                painter.drawEllipse(center, radius * fraction, radius * fraction)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(base)
            painter.drawEllipse(center, radius * 0.33, radius * 0.33)
            painter.setBrush(palette.color(QPalette.ColorRole.HighlightedText))
            painter.drawEllipse(center, radius * 0.10, radius * 0.10)
            if side >= 180:
                font = QFont(widget.font())
                font.setPixelSize(14)
                painter.setFont(font)
                painter.setPen(ink)
                painter.drawText(QRectF(rect.left(), rect.top() + side * .75, side, 25),
                                 Qt.AlignmentFlag.AlignCenter, "暂无封面")
                font.setPixelSize(11)
                painter.setFont(font)
                painter.setPen(hint)
                painter.drawText(QRectF(rect.left(), rect.top() + side * .84, side, 22),
                                 Qt.AlignmentFlag.AlignCenter, "这里会显示歌曲的真实封面")
        finally:
            painter.end()

    CoverLabel.paintEvent = paint_cover


def _install_empty_homepage() -> None:
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
    from feeluown.gui.pages.homepage import View
    from feeluown.gui.components.avatar import Avatar

    original_render = View.render

    async def render(view) -> None:
        await original_render(view)
        # Only add a guide when there are no recommendation panels or AI card.
        # Existing provider results are never replaced by demonstration data.
        if view._layout.count() != 1 or view._overview._ai_radio_card is not None:
            return
        if getattr(view, "_modern_welcome", None) is not None:
            return

        welcome = QFrame(view)
        welcome.setObjectName("modernWelcome")
        main = QVBoxLayout(welcome)
        main.setContentsMargins(28, 26, 28, 28)
        main.setSpacing(13)
        eyebrow = QLabel("FEELUOWN  /  你的音乐空间", welcome)
        eyebrow.setObjectName("modernEyebrow")
        title = QLabel("从一首歌开始", welcome)
        title.setObjectName("modernTitle")
        description = QLabel("当前没有可展示的首页推荐。先接入音乐来源，或准备一首本地歌曲。", welcome)
        description.setObjectName("modernDescription")
        description.setWordWrap(True)
        main.addWidget(eyebrow)
        main.addWidget(title)
        main.addWidget(description)
        view._layout.addWidget(welcome)

        row = QHBoxLayout()
        row.setSpacing(16)

        def make_card(title_text: str, body_text: str, button_text: str, callback):
            card = QFrame(view)
            card.setObjectName("modernStep")
            layout = QVBoxLayout(card)
            layout.setContentsMargins(22, 22, 22, 22)
            layout.setSpacing(14)
            heading = QLabel(title_text, card)
            heading.setObjectName("modernStepTitle")
            body = QLabel(body_text, card)
            body.setObjectName("modernDescription")
            body.setWordWrap(True)
            button = QPushButton(button_text, card)
            button.setObjectName("modernAction")
            button.setMinimumHeight(36)
            button.clicked.connect(callback)
            layout.addWidget(heading)
            layout.addWidget(body)
            layout.addStretch(1)
            layout.addWidget(button)
            return card

        def open_music_dir(_checked=False):
            directory = Path.home() / "Music"
            try:
                directory.mkdir(exist_ok=True)
            except OSError as exc:
                view._app.show_msg(f"无法打开音乐目录：{exc}")
                return
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory))):
                view._app.show_msg(f"请手动打开音乐目录：{directory}")

        def open_account(_checked=False):
            avatar = view._app.ui.left_panel.provider_bar.findChild(Avatar)
            if avatar is not None:
                avatar.on_clicked()
            else:
                view._app.show_msg("请点击左侧的“添加账号”，选择音乐来源。")

        row.addWidget(
            make_card(
                "01  本地音乐",
                "打开默认 Music 目录放入歌曲，再使用本地音乐功能扫描。"
                "这个按钮只打开文件夹，不会自动导入歌曲。",
                "打开音乐文件夹",
                open_music_dir,
            )
        )
        row.addWidget(
            make_card(
                "02  音乐账号",
                "进入原有的账号入口，选择音乐来源。平台插件和登录仍由原项目管理，"
                "美化包不包含音乐资源。",
                "打开账号入口",
                open_account,
            )
        )
        view._layout.addLayout(row)
        recent = QPushButton("查看最近播放 →", view)
        recent.setObjectName("modernRecent")
        recent.clicked.connect(
            lambda _=False: view._app.browser.goto(page="/recently_played")
        )
        view._layout.addWidget(recent)
        view._modern_welcome = welcome

    View.render = render


def main() -> int:
    prepare_process()
    # Apply the project's own compatibility patches before importing GUI modules.
    from feeluown.entry_points.run import run
    install_modern_ui()
    print("[Modern UI] 美化入口已启用；主题切换等新功能由项目内置代码提供。", flush=True)
    print("[Modern UI] 原版启动：python -m feeluown --no-server --debug", flush=True)
    run()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        traceback.print_exc()
        print("\n美化入口未能完成运行。可先使用原来的 python -m feeluown 启动；"
              "无需重装环境，请保留上面的完整错误信息。", file=sys.stderr)
        raise SystemExit(1)
