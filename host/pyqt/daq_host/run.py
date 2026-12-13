"""Launch the DAQ host GUI."""

from __future__ import annotations

import sys

from PyQt5 import QtCore, QtGui, QtWidgets

from .mainwindow import APP_NAME, APP_VERSION, MainWindow


def _install_excepthook() -> None:
    """PyQt5 aborts the process if a slot raises; a field tool should not die."""
    import traceback

    def hook(exc_type, exc_value, tb):
        traceback.print_exception(exc_type, exc_value, tb)

    sys.excepthook = hook


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    _install_excepthook()
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
    app = QtWidgets.QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setFont(QtGui.QFont("Microsoft YaHei UI", 9))
    win = MainWindow()
    win.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
