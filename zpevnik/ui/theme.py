"""Modern dark theme stylesheet for Zpěvník (Windows 11 / Fluent inspired)."""

DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #0F1117;
    color: #E2E8F0;
    font-family: "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
}

QFrame#Sidebar {
    background-color: #141821;
    border-right: 1px solid #222838;
}

QLabel#BrandTitle {
    font-size: 20px;
    font-weight: 700;
    color: #F8FAFC;
    background: transparent;
}

QLabel#VersionBadge {
    background-color: #1E2538;
    color: #93C5FD;
    border: 1px solid #2E3B59;
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#PageTitle {
    font-size: 22px;
    font-weight: 700;
    color: #F8FAFC;
    background: transparent;
}

QLabel#PageSubtitle {
    font-size: 13px;
    color: #94A3B8;
    background: transparent;
}

QLabel#SectionLabel {
    font-size: 13px;
    font-weight: 600;
    color: #CBD5E1;
    background: transparent;
}

QLabel#MutedLabel {
    color: #94A3B8;
    background: transparent;
}

QLabel#StatusOk {
    color: #4ADE80;
    font-weight: 600;
    background: transparent;
}

QLabel#StatusWarn {
    color: #FBBF24;
    font-weight: 600;
    background: transparent;
}

QLabel#StatusErr {
    color: #F87171;
    font-weight: 600;
    background: transparent;
}

QLabel#PlatformBadge {
    background-color: #252E47;
    color: #A5B4FC;
    border: 1px solid #3B4970;
    border-radius: 8px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}

QLabel#GifHintBadge {
    background-color: #163329;
    color: #4ADE80;
    border: 1px solid #22543D;
    border-radius: 8px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}

QFrame#Card {
    background-color: #171B26;
    border: 1px solid #242B3D;
    border-radius: 12px;
}

QFrame#DropZone {
    background-color: #141925;
    border: 2px dashed #33415C;
    border-radius: 14px;
}

QFrame#DropZone[dragging="true"] {
    background-color: #1B243B;
    border: 2px dashed #6366F1;
}

QFrame#DropZone:hover {
    border-color: #55648A;
    background-color: #171D2C;
}

QPushButton#NavButton {
    background-color: transparent;
    color: #94A3B8;
    border: none;
    border-radius: 9px;
    padding: 11px 14px;
    text-align: left;
    font-size: 13.5px;
    font-weight: 500;
}

QPushButton#NavButton:hover {
    background-color: #1C2230;
    color: #F1F5F9;
}

QPushButton#NavButton[active="true"] {
    background-color: #232C44;
    color: #FFFFFF;
    font-weight: 600;
    border-left: 3px solid #6366F1;
}

QPushButton#NavButton[collapsed="true"] {
    text-align: center;
    padding: 10px 0px;
    font-size: 17px;
    border-left: none;
    border: 1px solid transparent;
}

QPushButton#NavButton[collapsed="true"][active="true"] {
    background-color: #232C44;
    border: 1px solid #6366F1;
    border-left: 1px solid #6366F1;
}

QPushButton#SidebarToggle {
    background-color: transparent;
    color: #94A3B8;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 4px 6px;
    font-size: 14px;
    font-weight: 600;
}

QPushButton#SidebarToggle:hover {
    background-color: #1F2636;
    color: #F8FAFC;
    border-color: #2E374D;
}

QPushButton {
    background-color: #1F2636;
    color: #E2E8F0;
    border: 1px solid #2E374D;
    border-radius: 8px;
    padding: 8px 15px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #273045;
    border-color: #3E4B68;
}

QPushButton:pressed {
    background-color: #1A202E;
}

QPushButton:disabled {
    background-color: #151923;
    color: #475569;
    border-color: #1E2433;
}

QPushButton#PrimaryButton {
    background-color: #6366F1;
    color: #FFFFFF;
    border: 1px solid #7577F5;
    border-radius: 9px;
    padding: 10px 20px;
    font-weight: 600;
    font-size: 13.5px;
}

QPushButton#PrimaryButton:hover {
    background-color: #5558E6;
}

QPushButton#PrimaryButton:pressed {
    background-color: #484BD1;
}

QPushButton#PrimaryButton:disabled {
    background-color: #292E47;
    color: #64748B;
    border-color: #2E3452;
}

QPushButton#DangerButton {
    background-color: #3B1D24;
    color: #FCA5A5;
    border: 1px solid #5B2834;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}

QPushButton#DangerButton:hover {
    background-color: #4D222C;
}

QPushButton#UpdateButton {
    background-color: #1D2538;
    color: #CBD5E1;
    border: 1px solid #2E3B59;
    border-radius: 9px;
    padding: 10px 12px;
    font-weight: 600;
    text-align: center;
}

QPushButton#UpdateButton:hover {
    background-color: #253049;
    border-color: #4C6091;
    color: #FFFFFF;
}

QPushButton#UpdateButton[available="true"] {
    background-color: #164E3A;
    color: #86EFAC;
    border: 1px solid #22C55E;
}

QPushButton#UpdateButton[available="true"]:hover {
    background-color: #1A6248;
    color: #FFFFFF;
}

QPushButton#SegmentButton {
    background-color: #161B26;
    color: #94A3B8;
    border: 1px solid #262E42;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: 600;
}

QPushButton#SegmentButton:hover {
    color: #E2E8F0;
    background-color: #1D2433;
}

QPushButton#SegmentButton[selected="true"] {
    background-color: #6366F1;
    color: #FFFFFF;
    border-color: #7577F5;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit {
    background-color: #11151E;
    color: #F1F5F9;
    border: 1px solid #2A3245;
    border-radius: 8px;
    padding: 7px 11px;
    selection-background-color: #6366F1;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTextEdit:focus {
    border-color: #6366F1;
}

QComboBox::drop-down {
    border: none;
    width: 26px;
}

QComboBox QAbstractItemView {
    background-color: #171C28;
    color: #F1F5F9;
    border: 1px solid #33415C;
    selection-background-color: #6366F1;
    outline: none;
}

QListWidget {
    background-color: #11151E;
    border: 1px solid #242C3E;
    border-radius: 9px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    padding: 7px 10px;
    border-radius: 6px;
    margin: 2px 0px;
}

QListWidget::item:selected {
    background-color: #232D47;
    color: #FFFFFF;
}

QListWidget::item:hover {
    background-color: #1B2233;
}

QCheckBox {
    spacing: 8px;
    background: transparent;
    color: #CBD5E1;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid #3B4661;
    background-color: #11151E;
}

QCheckBox::indicator:checked {
    background-color: #6366F1;
    border-color: #6366F1;
}

QProgressBar {
    background-color: #11151E;
    border: 1px solid #262E42;
    border-radius: 7px;
    height: 14px;
    text-align: center;
    color: #F8FAFC;
    font-size: 11px;
    font-weight: 600;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366F1, stop:1 #8B5CF6);
    border-radius: 6px;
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
    background: #2C354A;
    border-radius: 4px;
    min-height: 28px;
}

QScrollBar::handle:vertical:hover {
    background: #3F4C69;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QFrame#LibraryCard {
    background-color: #171B26;
    border: 1px solid #242B3D;
    border-radius: 12px;
}

QFrame#LibraryCard:hover {
    background-color: #1E2436;
    border: 1px solid #6366F1;
}

QTableWidget#LibraryTable {
    background-color: #141821;
    border: 1px solid #242B3D;
    border-radius: 12px;
    gridline-color: #1E2433;
    outline: none;
    padding: 4px;
}

QTableWidget#LibraryTable::item {
    padding: 6px 10px;
    border-bottom: 1px solid #1C2230;
}

QTableWidget#LibraryTable::item:selected {
    background-color: #232D47;
    color: #FFFFFF;
}

QTableWidget#LibraryTable::item:hover {
    background-color: #1C2336;
}

QHeaderView::section {
    background-color: #171C28;
    color: #94A3B8;
    border: none;
    border-bottom: 1px solid #262E42;
    padding: 8px 10px;
    font-weight: 600;
    font-size: 12px;
}

QMenu {
    background-color: #171C28;
    color: #E2E8F0;
    border: 1px solid #2E374D;
    border-radius: 8px;
    padding: 4px;
}

QMenu::item {
    padding: 6px 16px;
    border-radius: 5px;
}

QMenu::item:selected {
    background-color: #6366F1;
    color: #FFFFFF;
}
"""
