"""Original Stage 1 desktop window with injected application composition."""

from collections.abc import Callable
import sys
from typing import TYPE_CHECKING, Any

from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMainWindow

from apps.desktop.views import ShellView
from virgo.infrastructure.config import AppSettings

if TYPE_CHECKING:
    from apps.desktop.controller import DesktopApplicationController


class VirgoMainWindow(QMainWindow):
    """Own the shell and one optional application controller."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        *,
        controller_factory: Callable[..., DesktopApplicationController] | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("Virgo AI")
        available = self.screen().availableGeometry()
        self.resize(min(1440, available.width() - 32), min(900, available.height() - 64))
        self.setMinimumSize(800, 540)
        if sys.platform == "win32":
            from ctypes import byref, c_int, c_void_p, windll

            # Keep native snap, resize and system menu behavior.
            caption_color = c_int(0x080808)
            windll.dwmapi.DwmSetWindowAttribute(
                c_void_p(int(self.winId())), 35, byref(caption_color), 4
            )

        self.shell_view = ShellView()
        self.setCentralWidget(self.shell_view)
        self.controller: Any = None
        if settings is not None:
            if controller_factory is None:
                from apps.desktop.controller import DesktopApplicationController

                controller_factory = DesktopApplicationController
            self.controller = controller_factory(
                self.shell_view.content,
                self.shell_view.status,
                settings,
            )

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.controller is not None:
            self.controller.close()
        super().closeEvent(event)
