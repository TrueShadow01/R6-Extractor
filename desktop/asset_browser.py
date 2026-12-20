"""Operator, outfit, gadget and environment selection for the desktop app"""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QLineEdit, QListWidget, QListWidgetItem,
    QTabBar, QTabWidget, QVBoxLayout, QWidget
)

from src.environment import ENVIRONMENT_GROUPS
from src.gadgets import GADGETS

ATTACKERS = set("""
    Ace Amaru Ash Blackbeard Blitz Brava Buck Capitao Deimos Dokkaebi
    Finka Flores Fuze Glaz Gridlock Grim Hibana Iana IQ Jackal Kali Lion
    Maverick Montagne Nokk Nomad Osa Ram Rauora Sens Sledge Striker
    Thatcher Thermite Twitch Ying Zero Zofia
""".split()) | {"Solid Snake"}

DEFENDERS = set("""
    Alibi Aruni Azami Bandit Castle Caveira Clash Denari Doc Echo Ela Fenrir
    Frost Goyo Jager Kaid Kapkan Lesion Maestro Melusi Mira Mozzie Mute Noor
    Oryx Pulse Rook Sentry Skopos Smoke Solis Tachanka Thorn Thunderbird
    Tubarao Valkyrie Vigil Wamai Warden
""".split())

class AssetBrowser(QTabWidget):
    asset_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._variants = {}

        self.operator_page = QWidget()
        layout = QVBoxLayout(self.operator_page)

        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Search operators...")
        layout.addWidget(self.search)

        self.team = QTabBar()
        self.team.setObjectName("teamFilter")

        for label in ("All", "Attackers", "Defenders"):
            self.team.addTab(label)

        layout.addWidget(self.team)

        self.operators = QListWidget()
        self.operators.setSpacing(2)
        layout.addWidget(self.operators)

        self.asset_selector = QComboBox(self)
        self.asset_selector.setMinimumContentsLength(12)
        self.asset_selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.asset_selector.setObjectName("inspectorLayers")
        self.asset_selector.addItem("Default Outfit", None)
        self.asset_selector.setToolTip("Choose the Default Outfit, an Elite Outfit or a Gadget.")

        self.environment_list = QListWidget()
        for title, assets in ENVIRONMENT_GROUPS.items():
            heading = QListWidgetItem(title)
            heading.setFlags(Qt.ItemFlag.NoItemFlags)
            font = heading.font()
            font.setBold(True)
            heading.setFont(font)
            self.environment_list.addItem(heading)

            for asset in assets:
                row = QListWidgetItem(asset.name)
                row.setData(Qt.ItemDataRole.UserRole, asset)
                self.environment_list.addItem(row)

        self.environment_list.setCurrentRow(1)
        self.addTab(self.operator_page, "Operators")
        self.addTab(self.environment_list, "Environment")

        self.team.currentChanged.connect(lambda: self.filter_operators(self.search.text()))
        self.search.textChanged.connect(self.filter_operators)
        self.operators.currentItemChanged.connect(self._operator_changed)
        self.asset_selector.currentIndexChanged.connect(self.asset_changed)
        self.environment_list.currentRowChanged.connect(self.asset_changed)
        self.currentChanged.connect(self.asset_changed)

    def set_registry(self, operators, outfits):
        self._variants.clear()
        for outfit in outfits:
            self._variants.setdefault(outfit.operator_uid, []).append((f"Elite - {outfit.name}", outfit))
        for gadget in GADGETS:
            self._variants.setdefault(gadget.operator_uid, []).append((gadget.name, gadget))

        self.operators.clear()
        for operator in sorted(operators, key=lambda item: item.name.casefold()):
            row = QListWidgetItem(operator.name)
            row.setData(Qt.ItemDataRole.UserRole, operator)
            self.operators.addItem(row)

        self.filter_operators(self.search.text())

    def filter_operators(self, text):
        query = text.strip().casefold()
        team = (None, ATTACKERS, DEFENDERS)[self.team.currentIndex()]

        for index in range(self.operators.count()):
            item = self.operators.item(index)
            wrong_team = team is not None and item.text() not in team
            item.setHidden(wrong_team or query not in item.text().casefold())

        current = self.operators.currentItem()
        if current is not None and current.isHidden():
            self.operators.setCurrentRow(-1)

    def _operator_changed(self, item, previous):
        with QSignalBlocker(self.asset_selector):
            self.asset_selector.clear()
            self.asset_selector.addItem("Default Outfit", None)
            if item is not None:
                operator = item.data(Qt.ItemDataRole.UserRole)
                for label, asset in self._variants.get(operator.uid, ()):
                    self.asset_selector.addItem(label, asset)

        if self.currentWidget() is self.operator_page:
            self.asset_changed.emit()

    def is_environment(self):
        return self.currentWidget() is self.environment_list

    def selected_operator(self):
        if self.currentWidget() is not self.operator_page:
            return None
        item = self.operators.currentItem()
        if item is None or item.isHidden():
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def selected_asset(self):
        if self.is_environment():
            item = self.environment_list.currentItem()
            return item.data(Qt.ItemDataRole.UserRole) if item else None

        operator = self.selected_operator()
        if operator is None:
            return None
        return self.asset_selector.currentData() or operator
