"""matplotlib backend (default, always available)."""

from __future__ import annotations

import numpy as np
from PyQt5 import QtWidgets
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure

MATLAB_BLUE = "#0072BD"


class MatplotlibView(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._fig = Figure(figsize=(6.9, 4.9), dpi=100, layout="constrained")
        self._canvas = FigureCanvasQTAgg(self._fig)
        self._ax = self._fig.add_subplot(111)
        self._style_axes()

        self._toolbar = NavigationToolbar2QT(self._canvas, self)
        layout.addWidget(self._toolbar)
        layout.addWidget(self._canvas, 1)

        self._line, = self._ax.plot([], [], color=MATLAB_BLUE, linewidth=1.0)
        self._zero = self._ax.axhline(0.0, color="#BBBBBB", linewidth=0.8, linestyle="--", visible=False)

    def _style_axes(self) -> None:
        self._ax.set_xlabel("Time (ns)")
        self._ax.set_ylabel("Voltage (V)")
        self._ax.grid(True, color="#E6E6E6", linewidth=0.7)
        self._ax.set_axisbelow(True)
        for side in ("top", "right"):
            self._ax.spines[side].set_visible(False)
        self._ax.tick_params(labelsize=9)

    def clear(self) -> None:
        self._line.set_data([], [])
        self._zero.set_visible(False)
        self._canvas.draw_idle()

    def set_data(self, x, y, xlabel, ylabel, title) -> None:
        self._line.set_data(x, y)
        self._ax.set_xlabel(xlabel)
        self._ax.set_ylabel(ylabel)
        self._ax.set_title(title, fontsize=10)
        self.autoscale()

    def autoscale(self) -> None:
        self._ax.relim()
        self._ax.autoscale_view(tight=True)
        self._canvas.draw_idle()

    def mark_zero(self, visible: bool) -> None:
        self._zero.set_visible(visible)
        self._canvas.draw_idle()

    def savefig(self, path: str) -> None:
        self._fig.savefig(path, dpi=150)
