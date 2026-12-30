"""Minimalist Linear-inspired dark theme stylesheet for Zpěvník (brand Cyan / Teal / Amber palette)."""

DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #0A0B0E;
    color: #F2F4F8;
    font-family: "Inter", "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
}

QFrame#Sidebar {
    background-color: #0E1015;
    border-right: 1px solid #1C2029;
}

QLabel#BrandTitle {
    font-size: 20px;
    font-weight: 700;
    color: #FFFFFF;
    background: transparent;
}

QLabel#VersionBadge {
    background-color: #151820;
    color: #28B5F6;
    border: 1px solid #232836;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#PageTitle {
    font-size: 22px;
    font-weight: 700;
    color: #FFFFFF;
    background: transparent;
}

QLabel#PageSubtitle {
    font-size: 13px;
    color: #8B93A4;
    background: transparent;
}

QLabel#SectionLabel {
    font-size: 13px;
    font-weight: 600;
    color: #E2E6EE;
    background: transparent;
}

QLabel#MutedLabel {
    color: #8B93A4;
    background: transparent;
}

QLabel#StatusOk {
    color: #14B886;
    font-weight: 600;
    background: transparent;
}

QLabel#StatusWarn {
    color: #F59E0B;
    font-weight: 600;
    background: transparent;
}

QLabel#StatusErr {
    color: #F87171;
    font-weight: 600;
    background: transparent;
}

QLabel#PlatformBadge {
    background-color: #151A22;
    color: #28B5F6;
    border: 1px solid #222B38;
    border-radius: 6px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#GifHintBadge {
    background-color: #10241F;
    color: #5EEAD4;
    border: 1px solid #1C453B;
    border-radius: 6px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 600;
}

QFrame#Card {
    background-color: #111318;
    border: 1px solid #1E222B;
    border-radius: 10px;
}

QFrame#DropZone {
    background-color: #0E1015;
    border: 1px dashed #2A303E;
    border-radius: 10px;
}

QFrame#DropZone[dragging="true"] {
    background-color: #131922;
    border: 1px dashed #28B5F6;
}

QFrame#DropZone:hover {
    border-color: #3B4354;
    background-color: #13161D;
}

QPushButton#NavButton {
    background-color: transparent;
    color: #8B93A4;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 10px 12px;
    text-align: left;
    font-size: 13.5px;
    font-weight: 500;
}

QPushButton#NavButton:hover {
    background-color: #171A21;
    color: #F2F4F8;
}

QPushButton#NavButton[active="true"] {
    background-color: #1A1E27;
    color: #FFFFFF;
    font-weight: 600;
    border-left: 2px solid #28B5F6;
}

QPushButton#NavButton[collapsed="true"] {
    text-align: center;
    padding: 10px 0px;
    font-size: 17px;
    border-left: none;
    border: 1px solid transparent;
}

QPushButton#NavButton[collapsed="true"][active="true"] {
    background-color: #1A1E27;
    border: 1px solid #2C3344;
    border-left: 1px solid #28B5F6;
}

QPushButton#SidebarToggle {
    background-color: transparent;
    color: #8B93A4;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 6px;
    font-size: 14px;
    font-weight: 600;
}

QPushButton#SidebarToggle:hover {
    background-color: #171A21;
    color: #FFFFFF;
    border-color: #252A36;
}

QPushButton {
    background-color: #14171E;
    color: #E5E8EF;
    border: 1px solid #232834;
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #1C202A;
    border-color: #32394A;
}

QPushButton:pressed {
    background-color: #111318;
}

QPushButton:disabled {
    background-color: #0F1116;
    color: #4A5162;
    border-color: #1A1E26;
}

QPushButton#PrimaryButton {
    background-color: #F2F4F8;
    color: #0A0B0E;
    border: 1px solid #F2F4F8;
    border-radius: 7px;
    padding: 8px 18px;
    font-weight: 600;
    font-size: 13px;
}

QPushButton#PrimaryButton:hover {
    background-color: #FFFFFF;
    border-color: #FFFFFF;
}

QPushButton#PrimaryButton:pressed {
    background-color: #DCE2EC;
}

QPushButton#PrimaryButton:disabled {
    background-color: #1C2029;
    color: #5C6475;
    border-color: #232834;
}

QPushButton#DangerButton {
    background-color: transparent;
    color: #F87171;
    border: 1px solid #3D2026;
    border-radius: 7px;
    padding: 7px 13px;
    font-weight: 500;
}

QPushButton#DangerButton:hover {
    background-color: #28151A;
    border-color: #5E2B35;
}

QPushButton#UpdateButton {
    background-color: #14171E;
    color: #CBD5E1;
    border: 1px solid #232834;
    border-radius: 7px;
    padding: 9px 12px;
    font-weight: 500;
    text-align: center;
}

QPushButton#UpdateButton:hover {
    background-color: #1C202A;
    border-color: #32394A;
    color: #FFFFFF;
}

QPushButton#UpdateButton[available="true"] {
    background-color: #0E2922;
    color: #5EEAD4;
    border: 1px solid #14B886;
}

QPushButton#UpdateButton[available="true"]:hover {
    background-color: #13362C;
    color: #FFFFFF;
}

QPushButton#SegmentButton {
    background-color: transparent;
    color: #8B93A4;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 500;
}

QPushButton#SegmentButton:hover {
    color: #F2F4F8;
    background-color: #171A21;
}

QPushButton#SegmentButton[selected="true"] {
    background-color: #1D222D;
    color: #FFFFFF;
    border-color: #2E3545;
    font-weight: 600;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit {
    background-color: #0E1015;
    color: #F2F4F8;
    border: 1px solid #232834;
    border-radius: 7px;
    padding: 7px 11px;
    selection-background-color: #28B5F6;
    selection-color: #0A0B0E;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTextEdit:focus {
    border-color: #28B5F6;
}

QComboBox::drop-down {
    border: none;
    width: 26px;
}

QComboBox QAbstractItemView {
    background-color: #111318;
    color: #F2F4F8;
    border: 1px solid #282E3D;
    selection-background-color: #1E2430;
    selection-color: #FFFFFF;
    outline: none;
}

QListWidget {
    background-color: #0E1015;
    border: 1px solid #1E222B;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    padding: 7px 10px;
    border-radius: 6px;
    margin: 2px 0px;
}

QListWidget::item:selected {
    background-color: #1B202A;
    color: #FFFFFF;
}

QListWidget::item:hover {
    background-color: #151820;
}

QCheckBox {
    spacing: 8px;
    background: transparent;
    color: #CBD5E1;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid #32394A;
    background-color: #0E1015;
}

QCheckBox::indicator:checked {
    background-color: #14B886;
    border-color: #14B886;
}

QProgressBar {
    background-color: #0E1015;
    border: 1px solid #1E222B;
    border-radius: 6px;
    height: 12px;
    text-align: center;
    color: #F2F4F8;
    font-size: 11px;
    font-weight: 600;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #28B5F6, stop:1 #14B886);
    border-radius: 5px;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #252A36;
    border-radius: 4px;
    min-height: 28px;
}

QScrollBar::handle:vertical:hover {
    background: #363E4F;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QFrame#LibraryCard {
    background-color: #111318;
    border: 1px solid #1E222B;
    border-radius: 10px;
}

QFrame#LibraryCard:hover {
    background-color: #171A21;
    border: 1px solid #2F3646;
}

QTableWidget#LibraryTable {
    background-color: #111318;
    border: 1px solid #1E222B;
    border-radius: 10px;
    gridline-color: #1A1E26;
    outline: none;
    padding: 4px;
}

QTableWidget#LibraryTable::item {
    padding: 6px 10px;
    border-bottom: 1px solid #191C24;
}

QTableWidget#LibraryTable::item:selected {
    background-color: #1B202A;
    color: #FFFFFF;
}

QTableWidget#LibraryTable::item:hover {
    background-color: #161920;
}

QHeaderView::section {
    background-color: #111318;
    color: #8B93A4;
    border: none;
    border-bottom: 1px solid #1E222B;
    padding: 8px 10px;
    font-weight: 600;
    font-size: 12px;
}

QMenu {
    background-color: #111318;
    color: #F2F4F8;
    border: 1px solid #282E3D;
    border-radius: 8px;
    padding: 4px;
}

QMenu::item {
    padding: 6px 16px;
    border-radius: 5px;
}

QMenu::item:selected {
    background-color: #1D222D;
    color: #FFFFFF;
}

/* Linear Ghost Buttons & 34px Inline Segmented Controls */
QPushButton#GhostButton {
    background-color: transparent;
    color: #8B93A4;
    border: none;
    border-radius: 7px;
    padding: 6px 10px;
    font-weight: 500;
}

QPushButton#GhostButton:hover {
    background-color: #171A21;
    color: #FFFFFF;
}

QPushButton#GhostIconButton {
    background-color: transparent;
    color: #8B93A4;
    border: none;
    border-radius: 7px;
    padding: 0px;
    font-size: 15px;
    font-weight: 600;
}

QPushButton#GhostIconButton:hover {
    background-color: #171A21;
    color: #FFFFFF;
}

QFrame#SegmentedPill {
    background-color: #151820;
    border: none;
    border-radius: 8px;
}

QPushButton#SegBtn {
    background-color: transparent;
    color: #94A3B8;
    border: none;
    border-radius: 6px;
    padding: 0px 8px;
    font-size: 13px;
    font-weight: 600;
}

QPushButton#SegBtn:hover {
    background-color: #202531;
    color: #FFFFFF;
}

QLabel#SegKeyLabel {
    background-color: transparent;
    color: #28B5F6;
    font-size: 13px;
    font-weight: 700;
    padding: 0px 8px;
    border-left: 1px solid #222632;
    border-right: 1px solid #222632;
}

QLabel#SegValLabel {
    background-color: transparent;
    color: #E2E8F0;
    font-size: 12.5px;
    font-weight: 600;
    padding: 0px 7px;
    border-left: 1px solid #222632;
    border-right: 1px solid #222632;
}

QPushButton#TogglePill {
    background-color: #151820;
    color: #8B93A4;
    border: none;
    border-radius: 8px;
    padding: 0px 12px;
    font-size: 12.5px;
    font-weight: 600;
}

QPushButton#TogglePill:hover {
    background-color: #1D222D;
    color: #FFFFFF;
}

QPushButton#TogglePill[active="true"] {
    background-color: rgba(40, 181, 246, 0.16);
    color: #28B5F6;
}
"""
