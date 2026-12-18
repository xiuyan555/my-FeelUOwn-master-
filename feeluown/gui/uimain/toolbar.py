from typing import TYPE_CHECKING

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import (
    QWidget,
    QPushButton,
    QHBoxLayout,
    QStackedWidget,
    QMenu,
)

from feeluown.gui.widgets import (
    LeftArrowButton,
    RightArrowButton,
    SearchSwitchButton,
    SettingsButton,
)
from feeluown.gui.widgets.feature_btns import (
    MicrophoneButton,
    ThemeButton,
    TimerButton,
)
from feeluown.gui.widgets.magicbox import MagicBox
from feeluown.gui.accent import ACCENTS, ACCENT_LABEL_KEYS
from feeluown.gui.theme import AUTO, DARK, LIGHT, MacOSDark, ThemeManager
from feeluown.player.scheduler import (
    ScheduledPlaybackManager,
    format_remaining,
    format_run_time,
)
from feeluown.i18n import t

if TYPE_CHECKING:
    from feeluown.app.gui_app import GuiApp

ButtonSize = (30, 30)
ButtonSpacing = int(ButtonSize[0] / 6)
RECOGNITION_SHORTCUT = "Ctrl+Shift+I"
TIMER_SHORTCUT = "Ctrl+Shift+T"
THEME_SHORTCUT = "Ctrl+Shift+D"


class ToolbarButton(QPushButton):
    def __init__(self, text, parent=None):
        super().__init__(text, parent=parent)


class BottomPanel(QWidget):
    def __init__(self, app: "GuiApp", parent=None):
        super().__init__(parent)
        self._app = app

        self._layout = QHBoxLayout(self)
        self.back_btn = LeftArrowButton(length=ButtonSize[0])
        self.forward_btn = RightArrowButton(length=ButtonSize[0])

        self.magicbox = MagicBox(self._app)

        self._stack_switch = SearchSwitchButton(length=ButtonSize[0])
        self._stack_switch.setToolTip(t("search-bar-show"))
        self._stack_switch.setCheckable(True)
        self._stacked_widget = QStackedWidget(self)
        self._stacked_widget.addWidget(self.magicbox)
        self._stack_switch.hide()

        self.settings_btn = SettingsButton(length=ButtonSize[0])
        self.recognition_btn = MicrophoneButton(
            length=ButtonSize[0], padding=0.2, parent=self
        )
        self._set_feature_tooltip(
            self.recognition_btn,
            t("recognition-button-tooltip"),
            RECOGNITION_SHORTCUT,
        )
        self.recognition_btn.setAccessibleName(
            t("recognition-button-tooltip")
        )
        self.timer_btn = TimerButton(
            length=ButtonSize[0], padding=0.2, parent=self
        )
        self.timer_btn.setAccessibleName(t("timer-button-tooltip"))
        self.theme_btn = ThemeButton(
            length=ButtonSize[0], padding=0.2, parent=self
        )
        self.theme_btn.setAccessibleName(t("theme-button-tooltip"))
        scheduler = getattr(self._app, "playback_scheduler", None)
        self._scheduler = (
            scheduler
            if isinstance(scheduler, ScheduledPlaybackManager)
            else None
        )
        theme_mgr = getattr(self._app, "theme_mgr", None)
        self._theme_mgr = (
            theme_mgr if isinstance(theme_mgr, ThemeManager) else None
        )

        # initialize widgets
        self.back_btn.setEnabled(False)
        self.forward_btn.setEnabled(False)

        self.back_btn.clicked.connect(self._app.browser.back)
        self.forward_btn.clicked.connect(self._app.browser.forward)
        self._stack_switch.clicked.connect(self._show_next_stacked_widget)
        self._stack_switch.toggled.connect(self._on_stack_switch_toggled)
        self._stacked_widget.currentChanged.connect(self._on_stacked_widget_changed)
        self.timer_btn.clicked.connect(self.open_timer_dialog)
        self.theme_btn.clicked.connect(self.open_theme_menu)
        self.recognition_btn.clicked.connect(self.open_recognition_dialog)
        if self._scheduler is not None:
            self._scheduler.changed.connect(self._update_timer_button)
            self._scheduler.tick.connect(self._update_timer_button)
        if self._theme_mgr is not None:
            self._theme_mgr.theme_changed.connect(self._on_theme_changed)
        self._update_timer_button()
        self._update_theme_button()

        self._setup_ui()

    def _setup_ui(self):
        self.setObjectName("bottom_panel")

        self._layout.addWidget(self.back_btn)
        self._layout.addWidget(self.forward_btn)

        self._layout.addSpacing(80)
        self._layout.addWidget(self._stacked_widget)
        self._layout.addWidget(self._stack_switch)
        self._layout.addSpacing(12)
        self._layout.addWidget(self.recognition_btn)
        self._layout.addWidget(self.timer_btn)
        self._layout.addWidget(self.theme_btn)
        self._layout.addSpacing(6)
        self._layout.addWidget(self.settings_btn)

        # assume the magicbox height is about 30
        # h_margin = 20(TableContainer h_spacing) - 30*0.25(back_btn padding)
        h_margin, v_margin = 11, 7
        height = self.magicbox.height()

        self.setFixedHeight(height + v_margin * 2 + 8)
        self._layout.setContentsMargins(h_margin, v_margin, h_margin, v_margin)
        self._layout.setAlignment(self._stacked_widget, Qt.AlignmentFlag.AlignVCenter)
        self._layout.setSpacing(ButtonSpacing)

    def _show_next_stacked_widget(self):
        current_index = self._stacked_widget.currentIndex()
        if current_index < self._stacked_widget.count() - 1:
            next_index = current_index + 1
        else:
            next_index = 0
        self._stacked_widget.setCurrentIndex(next_index)
        if self._stacked_widget.currentWidget() == self.magicbox:
            self.magicbox.setFocus()

    def _on_stack_switch_toggled(self, checked):
        if checked:
            self._stack_switch.setToolTip(t("search-bar-hide"))
        else:
            self._stack_switch.setToolTip(t("search-bar-show"))

    def _on_stacked_widget_changed(self, _):
        self._stack_switch.setChecked(
            self._stacked_widget.currentWidget() == self.magicbox
        )

    def add_stacked_widget(self, widget):
        """

        .. versionadded:: 3.7.10
        """
        self._stacked_widget.addWidget(widget)
        if self._stacked_widget.count() > 1:
            self._stack_switch.show()

    def set_top_stacked_widget(self, widget):
        """

        .. versionadded:: 3.7.10
        """
        self._stacked_widget.setCurrentWidget(widget)

    def clear_stacked_widget(self):
        """

        .. versionadded:: 3.7.10
        """
        while self._stacked_widget.count() > 0:
            self._stacked_widget.removeWidget(self._stacked_widget.currentWidget())
        self._stack_switch.hide()

    def show_and_focus_magicbox(self):
        """Show and focus magicbox

        .. versionadded:: 3.7.10
        """
        if self._stacked_widget.indexOf(self.magicbox) != -1:
            self.set_top_stacked_widget(self.magicbox)
            self.magicbox.setFocus()

    # ------------------------------------------------------------------
    # Feature actions
    # ------------------------------------------------------------------
    def _set_feature_tooltip(self, button, text, shortcut):
        shortcut_line = t("shortcut-tooltip", shortcut=shortcut)
        button.setToolTip(f"{text}\n{shortcut_line}")

    def open_timer_dialog(self):
        if self._scheduler is None:
            return
        from feeluown.gui.components.playback_timer import PlaybackTimerDialog

        dialog = PlaybackTimerDialog(self._app, self)
        dialog.exec()

    def _update_timer_button(self, *_args):
        scheduler = self._scheduler
        if scheduler is None:
            return
        action = scheduler.next_action
        if action is None:
            self.timer_btn.set_active(False)
            base = t("timer-button-tooltip")
            self.timer_btn.setAccessibleDescription(base)
            self._set_feature_tooltip(
                self.timer_btn, base, TIMER_SHORTCUT
            )
            return
        self.timer_btn.set_active(True)
        timestamp = scheduler.next_run_time
        remaining = scheduler.seconds_until_next() or 0.0
        summary = t(
            "timer-status-next",
            time=format_run_time(timestamp or 0),
            remaining=format_remaining(remaining),
        )
        self._set_feature_tooltip(
            self.timer_btn,
            f"{t('timer-button-tooltip')}\n{summary}",
            TIMER_SHORTCUT,
        )
        self.timer_btn.setAccessibleDescription(summary)

    def open_recognition_dialog(self):
        dialog = getattr(self._app.ui, "recognition_dialog", None)
        if dialog is None:
            from feeluown.gui.components.recognition import RecognitionDialog

            dialog = RecognitionDialog(self._app, self._app)
            self._app.ui.recognition_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def open_theme_menu(self):
        theme_mgr = self._theme_mgr
        if theme_mgr is None:
            return
        menu = QMenu(self)
        group = QActionGroup(menu)
        group.setExclusive(True)
        current = theme_mgr.requested_theme
        for theme, label_key in (
            (AUTO, "theme-auto"),
            (LIGHT, "theme-light"),
            (DARK, "theme-dark"),
        ):
            action = QAction(t(label_key), menu)
            action.setCheckable(True)
            if current == theme or (theme == DARK and current == MacOSDark):
                action.setChecked(True)
            action.triggered.connect(
                lambda _checked=False, value=theme:
                theme_mgr.set_theme(value)
            )
            group.addAction(action)
            menu.addAction(action)
        menu.addSeparator()
        accent_menu = menu.addMenu(t("theme-accent-menu"))
        accent_group = QActionGroup(accent_menu)
        accent_group.setExclusive(True)
        for accent_id in ACCENTS:
            action = QAction(
                t(ACCENT_LABEL_KEYS[accent_id]), accent_menu
            )
            action.setCheckable(True)
            action.setChecked(theme_mgr.accent == accent_id)
            action.triggered.connect(
                lambda _checked=False, value=accent_id:
                theme_mgr.set_accent(value)
            )
            accent_group.addAction(action)
            accent_menu.addAction(action)
        menu.exec(
            self.theme_btn.mapToGlobal(
                QPoint(0, self.theme_btn.height())
            )
        )

    def _on_theme_changed(self, _theme):
        self._update_theme_button()

    def _update_theme_button(self):
        theme_mgr = self._theme_mgr
        if theme_mgr is None:
            return
        labels = {
            AUTO: t("theme-auto"),
            LIGHT: t("theme-light"),
            DARK: t("theme-dark"),
            MacOSDark: t("theme-dark"),
        }
        current = labels.get(theme_mgr.requested_theme, t("theme-auto"))
        self._set_feature_tooltip(
            self.theme_btn,
            t("theme-button-tooltip-current", theme=current),
            THEME_SHORTCUT,
        )
        self.theme_btn.setAccessibleDescription(current)
