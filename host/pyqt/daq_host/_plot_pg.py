"""Optional pyqtgraph backend (only used when DAQ_PLOT_BACKEND=pyqtgraph)."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PyQt5 import QtWidgets

MATLAB_BLUE = "#0072BD"


class PyQtGraphView(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        pg.setConfigOptions(antialias=True)
        self._widget = pg.PlotWidget(background="w")
        self._widget.showGrid(x=True, y=True, alpha=0.25)
        self._widget.setLabel("bottom", "Time", units="ns")
        self._widget.setLabel("left", "Voltage", units="V")
        self._curve = self._widget.plot([], [], pen=pg.mkPen(MATLAB_BLUE, width=1.2))
        self._zero = pg.InfiniteLine(pos=0.0, angle=0, pen=pg.mkPen("#BBBBBB", style=pg.QtCore.Qt.DashLine))
        self._zero.setVisible(False)
        self._widget.addItem(self._zero)
        layout.addWidget(self._widget)

    def clear(self) -> None:
        self._curve.setData([], [])
        self._zero.setVisible(False)

    def set_data(self, x, y, xlabel, ylabel, title) -> None:
        self._widget.setLabel("bottom", xlabel)
        self._widget.setLabel("left", ylabel)
        self._widget.setTitle(title)
        self._curve.setData(x, y)
        self.autoscale()

    def autoscale(self) -> None:
        self._widget.enableAutoRange()

    def mark_zero(self, visible: bool) -> None:
        self._zero.setVisible(visible)

    def savefig(self, path: str) -> None:
        from pyqtgraph.exporters import ImageExporter
        exporter = ImageExporter(self._widget.plotItem)
        exporter.parameters()["width"] = 1400
        exporter.export(path)
