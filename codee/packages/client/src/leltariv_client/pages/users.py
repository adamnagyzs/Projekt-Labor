from leltariv_contracts.auth import ROLE_LABELS, Role, UserCreate, UserOut, UserUpdate
from PySide6.QtCore import Qt, QThreadPool, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from leltariv_client.worker import Worker


class NewUserDialog(QDialog):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Új felhasználó")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.name_input = QLineEdit()
        self.name_input.setMaxLength(100)
        self.email_input = QLineEdit()
        self.email_input.setMaxLength(200)
        self.role_combo = QComboBox()
        for role, label in ROLE_LABELS.items():
            self.role_combo.addItem(label, role)
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_again = QLineEdit()
        self.password_again.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Név", self.name_input)
        form.addRow("E-mail", self.email_input)
        form.addRow("Szerepkör", self.role_combo)
        form.addRow("Jelszó (legalább 10 karakter)", self.password_input)
        form.addRow("Jelszó még egyszer", self.password_again)

        self.error_label = QLabel()
        self.error_label.setStyleSheet("color: #b00020;")
        layout.addWidget(self.error_label)
        self.ok_button = QPushButton("Létrehozás")
        self.ok_button.setDefault(True)
        cancel = QPushButton("Mégse")
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok_button)
        layout.addLayout(buttons)
        self.ok_button.clicked.connect(self._check)
        cancel.clicked.connect(self.reject)
        self.request: UserCreate | None = None

    @Slot()
    def _check(self) -> None:
        if self.password_input.text() != self.password_again.text():
            self.error_label.setText("A két jelszó nem egyezik.")
            return
        try:
            self.request = UserCreate(
                display_name=self.name_input.text().strip(),
                email=self.email_input.text().strip(),
                role=self.role_combo.currentData(),
                password=self.password_input.text(),
            )
        except ValueError:
            self.error_label.setText(
                "Kell egy név, egy érvényes e-mail-cím és legalább 10 karakteres jelszó."
            )
            return
        self.accept()


class UsersPanel(QWidget):
    def __init__(self, api, token: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.api = api
        self.token = token
        self.users: list[UserOut] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("<b>Felhasználók</b>"))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Név", "E-mail", "Szerepkör", "Aktív"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

        self.error_label = QLabel()
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #b00020;")
        layout.addWidget(self.error_label)

        row = QHBoxLayout()
        self.new_button = QPushButton("Új felhasználó…")
        self.role_button = QPushButton("Szerepkör módosítása…")
        self.active_button = QPushButton("Letiltás")
        row.addWidget(self.new_button)
        row.addStretch()
        row.addWidget(self.role_button)
        row.addWidget(self.active_button)
        layout.addLayout(row)

        self.new_button.clicked.connect(self._new_user)
        self.role_button.clicked.connect(self._change_role)
        self.active_button.clicked.connect(self._toggle_active)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self._update_buttons()
        self.reload()

    def _run(self, fn, on_finished, *args) -> None:
        self.error_label.clear()
        worker = Worker(fn, self.token, *args)
        worker.signals.finished.connect(on_finished)
        worker.signals.error.connect(self._on_error)
        QThreadPool.globalInstance().start(worker)

    def reload(self) -> None:
        self._run(self.api.get_users, self._on_users)

    @Slot(object)
    def _on_users(self, users: list[UserOut]) -> None:
        self.users = users
        self.table.setRowCount(len(users))
        for row, user in enumerate(users):
            values = (
                user.display_name,
                user.email,
                ROLE_LABELS[user.role],
                "igen" if user.is_active else "letiltva",
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        self._update_buttons()

    def selected(self) -> UserOut | None:
        rows = self.table.selectionModel().selectedRows()
        return self.users[rows[0].row()] if rows else None

    @Slot()
    def _update_buttons(self) -> None:
        user = self.selected()
        self.role_button.setEnabled(user is not None)
        self.active_button.setEnabled(user is not None)
        self.active_button.setText("Engedélyezés" if user and not user.is_active else "Letiltás")

    @Slot()
    def _new_user(self) -> None:
        dialog = NewUserDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.request is not None:
            self._run(self.api.create_user, self._on_changed, dialog.request)

    @Slot()
    def _change_role(self) -> None:
        user = self.selected()
        if user is None:
            return
        labels = list(ROLE_LABELS.values())
        label, ok = QInputDialog.getItem(
            self,
            "Szerepkör módosítása",
            f"{user.display_name} szerepköre:",
            labels,
            labels.index(ROLE_LABELS[user.role]),
            False,
        )
        roles: dict[str, Role] = {text: r for r, text in ROLE_LABELS.items()}
        role = roles.get(label) if ok else None
        if role is not None and role != user.role:
            self._run(self.api.update_user, self._on_changed, user.id, UserUpdate(role=role))

    @Slot()
    def _toggle_active(self) -> None:
        user = self.selected()
        if user is None:
            return
        action = "letiltod" if user.is_active else "engedélyezed"
        answer = QMessageBox.question(
            self, "Megerősítés", f"Biztosan {action} {user.display_name} felhasználót?"
        )
        if answer == QMessageBox.StandardButton.Yes:
            request = UserUpdate(is_active=not user.is_active)
            self._run(self.api.update_user, self._on_changed, user.id, request)

    @Slot(object)
    def _on_changed(self, _user: UserOut) -> None:
        self.reload()

    @Slot(str)
    def _on_error(self, message: str) -> None:
        self.error_label.setText(message)
