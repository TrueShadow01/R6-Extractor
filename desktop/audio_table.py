"""Read-only view of the installed audio catalog."""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt


class AudioTable(QAbstractTableModel):
    HEADERS = ("Sound", "Archive", "Stream key", "Size")

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []
        self.labels = []
        self.visible = []

    def set_catalog(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.labels = [
            f"{label or 'Unnamed sound'} - {key} - {archive}".casefold()
            for archive, key, _, label in rows
        ]
        self.visible = range(len(rows))
        self.endResetModel()

    def filter(self, query, scope):
        query = query.strip().casefold()
        self.beginResetModel()

        named = {0: None, 1: True, 2: False}[scope]

        self.visible = [
            i for i, label in enumerate(self.labels)
            if query in label and (named is None or bool(self.rows[i][3]) == named)
        ]

        self.endResetModel()

    def source_row(self, index):
        return self.visible[index.row()] if index.isValid() else -1

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.visible)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]

    def data(self, index, role):
        if not index.isValid():
            return None

        archive, key, size, label = self.rows[self.source_row(index)]

        if role == Qt.ItemDataRole.ToolTipRole:
            return f"{label or 'Unnamed sound'}\n{archive}\n{key}  |  {size:,} bytes"

        if role != Qt.ItemDataRole.DisplayRole:
            return None

        column = index.column()

        if column == 0:
            return label.partition(" | ")[0] or "Unnamed sound"

        if column == 1:
            return archive.removeprefix("datapc64_merged_").removesuffix(".forge")

        if column == 2:
            return key

        return f"{size / 1024:,.1f} KiB"