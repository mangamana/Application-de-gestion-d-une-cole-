"""Carte statistique : titre, valeur et bande de couleur."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.config import theme


class StatCard(QFrame):
    def __init__(
        self,
        title: str,
        value: str = "—",
        accent: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        accent = accent or theme.PRIMARY_LIGHT
        self.setObjectName("StatCard")
        self.setMinimumHeight(96)

        accent_bar = QFrame(self)
        accent_bar.setFixedWidth(5)
        accent_bar.setStyleSheet(f"background-color: {accent}; border-radius: 2px;")

        self._title = QLabel(title.upper(), self)
        self._title.setObjectName("StatCardTitle")

        self._value = QLabel(value, self)
        self._value.setObjectName("StatCardValue")
        self._value.setStyleSheet(f"color: {accent};")

        text_layout = QVBoxLayout()
        text_layout.setSpacing(4)
        text_layout.addWidget(self._title)
        text_layout.addWidget(self._value)
        text_layout.addStretch(1)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 14, 16, 14)
        layout.setSpacing(12)
        layout.addWidget(accent_bar)
        layout.addLayout(text_layout, 1)

    def set_value(self, value: str) -> None:
        self._value.setText(value)

    def value(self) -> str:
        return self._value.text()
