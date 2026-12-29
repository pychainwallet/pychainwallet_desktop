"""night palette, the same as the console wallet."""

EDGE = 76
# Frameless corners are painted; a Qt mask aliases.
WINDOW_RADIUS = 8

STYLESHEET = """
QWidget {
    color: #e0e2ea;
    background: transparent;
    font-family: "Plus Jakarta Sans";
    font-size: 14px;
}
QPushButton, QLineEdit, QPlainTextEdit, QLabel, QComboBox, QTableWidget, QHeaderView, QMenu, QToolTip, QCheckBox, QRadioButton {
    font-family: "Plus Jakarta Sans";
    color: #e0e2ea;
}
#appHeader {
    background: #06080b;
    border-bottom: 1px solid #1d222b;
}
#titlebar, #titlebar QWidget { background: transparent; }
#brand {
    color: #3e88f7;
    background: transparent;
    font-family: "Plus Jakarta Sans";
    font-size: 16px;
    font-weight: 600;
}
#netStatus { background: transparent; border: 0; padding: 0; }
#logout, #navButton {
    background: transparent;
    color: #3e88f7;
    border: 0;
    padding: 0 8px;
    font-weight: 400;
}
#navButton { color: #3e88f7; }
#card {
    background: #1c1c1d;
    border: 1px solid #3e88f7;
    border-radius: 8px;
}
#cardTitle {
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    font-size: 22px;
    font-weight: 600;
    background: transparent;
}
#hint, #fieldLabel, #muted { color: #c0c7d4; background: transparent; }
#error { color: #eb5545; background: transparent; font-weight: 700; }
#phrase {
    background: #1c1c1d;
    border: 0;
    border-radius: 8px;
    padding: 14px 16px;
    font-size: 16px;
    font-weight: 700;
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
}
QLineEdit, QPlainTextEdit {
    background: #1c1c1d;
    color: #e0e2ea;
    placeholder-text-color: #6e7684;
    font-family: "Plus Jakarta Sans";
    border: 1px solid #3e88f7;
    border-radius: 6px;
    padding: 8px 10px;
    selection-background-color: #3e88f7;
}
QLineEdit:focus, QPlainTextEdit:focus { border: 2px solid #3e88f7; }
QPushButton#primary {
    background: #3e88f7;
    color: #ffffff;
    border: 0;
    border-radius: 6px;
    padding: 8px 14px;
    font-weight: 700;
}
QPushButton#danger {
    background: #eb5545;
    color: #ffffff;
    border: 0;
    border-radius: 6px;
    padding: 8px 14px;
    font-weight: 700;
}
QLineEdit#sendField {
    background: #1c1c1d;
    color: #e0e2ea;
    placeholder-text-color: #6e7684;
    font-family: "Plus Jakarta Sans";
    border: 0;
    border-radius: 8px;
    padding: 14px 16px;
    font-size: 16px;
    min-height: 22px;
}
QLineEdit#sendField:focus {
    background: #2c2c2e;
    border: 0;
}
QPlainTextEdit#sendField {
    background: #1c1c1d;
    color: #e0e2ea;
    placeholder-text-color: #6e7684;
    font-family: "Plus Jakarta Sans";
    border: 0;
    border-radius: 8px;
    padding: 14px 16px;
    font-size: 16px;
}
QPlainTextEdit#sendField:focus {
    background: #2c2c2e;
    border: 0;
}
#sendLogo { background: transparent; }
QPushButton#ghost {
    background: #1d1d1d;
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    border: 1px solid #3a3a3c;
    border-radius: 6px;
    padding: 8px 14px;
}
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#danger:disabled, QPushButton#ghost:disabled {
    color: #8f8f8f;
    background: #3a3a3c;
    border: 0;
}
#walletName {
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    font-size: 16px;
    font-weight: 600;
    background: transparent;
}
#walletAccounts {
    color: #c0c7d4;
    font-family: "Plus Jakarta Sans";
    font-size: 12px;
    background: transparent;
}
#walletHint {
    color: #c0c7d4;
    font-family: "Plus Jakarta Sans";
    font-size: 14px;
    background: transparent;
}
#walletRow {
    background: transparent;
    border: 0;
    border-bottom: 1px solid #1d222b;
}
#walletRow[last="true"] {
    border-bottom: 0;
}
#walletRow[first="true"] {
    border-top-left-radius: 11px;
    border-top-right-radius: 11px;
}
#walletRow[last="true"] {
    border-bottom-left-radius: 11px;
    border-bottom-right-radius: 11px;
}
#walletRow[hover="true"] {
    background: #0b0e13;
}
#walletRow[selected="true"] {
    background: #12161d;
}
#walletRow[selected="true"][hover="true"] {
    background: #12161d;
}
#walletGear {
    background: transparent;
    color: #c0c7d4;
    border: 0;
    border-radius: 16px;
    font-size: 18px;
    padding: 0;
}
#walletGear:hover {
    background: #12161d;
    color: #e0e2ea;
}
#walletMenu {
    background: transparent;
    border: 0;
}
QPushButton#listPrimary {
    background: #3e88f7;
    color: #ffffff;
    border: 0;
    border-radius: 8px;
    padding: 12px 22px;
    font-size: 16px;
    font-weight: 700;
    min-width: 120px;
}
QPushButton#listGhost {
    background: #1d1d1d;
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    border: 1px solid #3a3a3c;
    border-radius: 8px;
    padding: 12px 22px;
    font-size: 16px;
    font-weight: 700;
    min-width: 120px;
}
QPushButton#listMonero, QPushButton#moneroCreate {
    background: #1d1d1d;
    color: #ff6600;
    border: 1px solid #3a3a3c;
    border-radius: 8px;
    padding: 12px 22px;
    font-size: 16px;
    font-weight: 700;
    min-width: 120px;
}
QPushButton#moneroCreate {
    padding: 8px 16px;
    font-size: 14px;
    min-width: 0;
}
QPushButton#moneroCreate:disabled {
    color: #5a5a5e;
    border-color: #2a2a2c;
}
QPushButton#moneroGear {
    background: transparent;
    color: #c0c7d4;
    border: 0;
    font-size: 16px;
    padding: 0;
    min-width: 0;
}
QPushButton#moneroGear:hover {
    color: #ff6600;
}
#moneroTitle {
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    font-size: 22px;
    font-weight: 700;
    background: transparent;
}
#moneroPrice {
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    font-size: 16px;
    font-weight: 700;
    background: transparent;
}
#moneroBlock {
    color: #c0c7d4;
    font-size: 14px;
    background: transparent;
}
#moneroChange { color: #c0c7d4; font-size: 14px; background: transparent; }
#moneroChangeUp { color: #30CF30; font-size: 14px; background: transparent; }
#moneroChangeDown { color: #EB5545; font-size: 14px; background: transparent; }
#moneroAccountTitle {
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    font-weight: 700;
    background: transparent;
}
#moneroBalance {
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    font-weight: 700;
    background: transparent;
}
QProgressBar#moneroProgress {
    background: #1d1d1d;
    border: 0;
    border-radius: 4px;
}
QProgressBar#moneroProgress::chunk {
    background: #ff6600;
    border-radius: 4px;
}
#unlockPage, #unlockTop, #unlockBottom {
    background: transparent;
}
#unlockLogo {
    background: transparent;
    padding: 0;
    margin: 0;
}
QPushButton#unlockButton {
    background: #1d1d1d;
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    border: 1px solid #3a3a3c;
    border-radius: 22px;
    padding: 0 22px;
    font-size: 16px;
    font-weight: 700;
}
#unlockHint {
    color: #c0c7d4;
    font-size: 14px;
    background: transparent;
}
#passwordBox {
    background: transparent;
    border: none;
}
QLineEdit#unlockField {
    background: transparent;
    color: #e0e2ea;
    placeholder-text-color: #6e7684;
    font-family: "Plus Jakarta Sans";
    border: 0;
    border-radius: 6px;
    padding: 10px 8px 10px 12px;
    font-size: 16px;
    min-height: 22px;
}
QLineEdit#unlockField:focus {
    border: 0;
}
QPushButton#eyeButton {
    background: transparent;
    border: 0;
    padding: 0;
}
QPushButton#forgotLink {
    background: transparent;
    color: #3e88f7;
    border: 0;
    font-size: 14px;
    font-weight: 600;
    padding: 4px 8px;
}
#resetVeil {
    background: rgba(0, 0, 0, 180);
}
#resetCard {
    background: transparent;
    border: 0;
}
#resetText {
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    font-size: 15px;
    background: transparent;
}
QPushButton#listDanger {
    background: #eb5545;
    color: #ffffff;
    border: 0;
    border-radius: 8px;
    padding: 12px 22px;
    font-size: 16px;
    font-weight: 700;
    min-width: 120px;
}
QPushButton#listDanger:disabled {
    color: #8f8f8f;
    background: #3a3a3c;
    border: 0;
}
#accountWalletName {
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    font-size: 22px;
    font-weight: 600;
    background: transparent;
}
#accountSwitch {
    color: #c0c7d4;
    background: transparent;
    border: 0;
    padding: 0;
    font-family: "Plus Jakarta Sans";
    font-size: 14px;
    font-weight: 600;
    text-align: left;
}
#accountSwitch:hover {
    color: #e0e2ea;
}
#accountTotal {
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    font-size: 40px;
    font-weight: 700;
    background: transparent;
}
#accountMenu, #accountMenuBody, #coinMenu {
    background: transparent;
    border: 0;
}
#accountChoice {
    background: transparent;
    border-radius: 8px;
}
#accountChoice[hover="true"] {
    background: rgba(255, 255, 255, 28);
}
#accountChoiceName, #accountChoiceTotal {
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    background: transparent;
}
#accountAdd {
    background: #3e88f7;
    color: #ffffff;
    border: 0;
    border-radius: 10px;
    padding: 10px 18px;
    font-weight: 700;
}
#tokensCaption {
    color: #c0c7d4;
    background: transparent;
    font-family: "Plus Jakarta Sans";
    font-size: 12px;
    font-weight: 600;
}
#addTokenPlus {
    background: transparent;
    border: 0;
    padding: 0;
}
#coinMore {
    background: transparent;
    color: #c0c7d4;
    border: 0;
    font-size: 20px;
    font-weight: 700;
    padding: 0;
}
#coinAction {
    background: transparent;
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    border: 0;
    border-radius: 8px;
    padding: 10px 12px;
    text-align: left;
    font-weight: 600;
}
#coinAction:hover {
    background: rgba(255, 255, 255, 28);
}
#copyAlert {
    background: #1c1c1d;
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    border: 1px solid #3a3a3c;
    border-radius: 10px;
    padding: 8px 16px;
    font-weight: 700;
}
#coinScroll, #coinScroll > QWidget, #coinScroll > QWidget > QWidget {
    background: transparent;
    border: 0;
}
#assetTitle { color: #e0e2ea; font-family: "Plus Jakarta Sans"; font-size: 22px; font-weight: 700; background: transparent; }
#assetSubtitle { color: #c0c7d4; font-family: "Plus Jakarta Sans"; font-size: 14px; background: transparent; }
#assetPrice { color: #e0e2ea; font-family: "Plus Jakarta Sans"; font-size: 22px; font-weight: 800; background: transparent; }
#assetChange { color: #c0c7d4; font-family: "Plus Jakarta Sans"; font-size: 14px; background: transparent; }
#assetChangeUp { color: #30CF30; font-family: "Plus Jakarta Sans"; font-size: 14px; font-weight: 700; background: transparent; }
#assetChangeDown { color: #EB5545; font-family: "Plus Jakarta Sans"; font-size: 14px; font-weight: 700; background: transparent; }
#assetSection { color: #e0e2ea; font-family: "Plus Jakarta Sans"; font-size: 16px; font-weight: 700; background: transparent; }
#assetFullAddress { color: #c0c7d4; font-family: "Source Code Pro"; font-size: 12px; background: transparent; }
#branchBox {
    background: #1d1d1d;
    border: 1px solid #3a3a3c;
    border-radius: 8px;
}
#branchRole { color: #e0e2ea; font-family: "Plus Jakarta Sans"; font-size: 14px; font-weight: 700; background: transparent; padding-top: 4px; }
#branchRow { background: transparent; }
#branchPath { color: #c0c7d4; font-family: "Plus Jakarta Sans"; font-size: 12px; background: transparent; }
#branchAddress { color: #e0e2ea; font-family: "Source Code Pro"; font-size: 13px; background: transparent; }
#branchAmount { color: #e0e2ea; font-family: "Plus Jakarta Sans"; font-size: 13px; font-weight: 700; background: transparent; }
#periodChip {
    background: #1c1c1d;
    color: #c0c7d4;
    border: 0;
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 700;
}
#periodChip[on="true"] {
    background: #2c2c2e;
    color: #e0e2ea;
}
#receivePopup { background: transparent; border: 0; }
#receiveWarn {
    background: #2a2118;
    color: #f0d2a8;
    border-radius: 10px;
    padding: 10px 12px;
}
#receiveAddress { color: #e0e2ea; font-family: "Source Code Pro"; font-size: 13px; background: transparent; }
#chartDate {
    color: #c0c7d4;
    background: transparent;
    font-family: "Plus Jakarta Sans";
    font-size: 13px;
}
#explorerBox {
    background: #000000;
    border: 1px dashed #5a5a5e;
    border-radius: 10px;
}
#explorerAsk { color: #c0c7d4; font-family: "Plus Jakarta Sans"; font-size: 14px; background: transparent; }
#explorerLink { color: #e0e2ea; font-family: "Plus Jakarta Sans"; font-size: 14px; font-weight: 700; background: transparent; }
#txDay { color: #c0c7d4; font-family: "Plus Jakarta Sans"; font-size: 13px; font-weight: 700; background: transparent; padding-top: 8px; }
#txCard { background: transparent; }
#txTitle { color: #e0e2ea; font-family: "Plus Jakarta Sans"; font-weight: 700; background: transparent; }
#txFailed { color: #eb5545; font-family: "Plus Jakarta Sans"; font-weight: 700; background: transparent; }
#txVoid { color: #6e7684; font-family: "Plus Jakarta Sans"; font-weight: 700; background: transparent; }
#txSubtitle { color: #c0c7d4; font-family: "Plus Jakarta Sans"; font-size: 13px; background: transparent; }
#txIn { color: #30CF30; font-family: "Plus Jakarta Sans"; font-weight: 700; background: transparent; }
#txOut { color: #e0e2ea; font-family: "Plus Jakarta Sans"; font-weight: 700; background: transparent; }
#accountRule {
    background: #1d222b;
    border: 0;
    max-height: 1px;
    min-height: 1px;
}
#coinRow {
    background: #000000;
    border-radius: 8px;
}
#coinRow[hover="true"] {
    background: #2c2c2e;
}
#coinIcon, #coinNames {
    background: transparent;
}
#coinName { color: #e0e2ea; font-family: "Plus Jakarta Sans"; font-weight: 700; background: transparent; }
#coinSubtitle, #coinNative { color: #c0c7d4; font-family: "Plus Jakarta Sans"; background: transparent; }
#coinAddress { color: #c0c7d4; background: transparent; font-family: "Source Code Pro"; font-size: 15px; }
#coinUsd { color: #e0e2ea; font-family: "Plus Jakarta Sans"; font-weight: 700; background: transparent; }
#tokenList {
    background: transparent;
    border: 0;
}
#tokenRow {
    background: transparent;
    border: 0;
    border-bottom: 1px solid #1d222b;
}
#tokenRow[last="true"] {
    border-bottom: 0;
}
#tokenRow[first="true"] {
    border-top-left-radius: 11px;
    border-top-right-radius: 11px;
}
#tokenRow[last="true"] {
    border-bottom-left-radius: 11px;
    border-bottom-right-radius: 11px;
}
#tokenRow[hover="true"] {
    background: #0b0e13;
}
#tokenRow[selected="true"] {
    background: #12161d;
}
#tokenName {
    color: #e0e2ea;
    background: transparent;
    font-family: "Plus Jakarta Sans";
    font-size: 16px;
    font-weight: 600;
}
#tokenSubtitle {
    color: #c0c7d4;
    background: transparent;
    font-family: "Plus Jakarta Sans";
    font-size: 12px;
    font-weight: 400;
}
#tokenAddressChip {
    background: transparent;
    border-radius: 8px;
}
#tokenAddressChip[hover="true"] {
    background: #12161d;
}
#tokenAddress {
    color: #c0c7d4;
    background: transparent;
    font-family: "Source Code Pro";
    font-size: 20px;
    font-weight: 500;
}
#tokenAddressChip[hover="true"] #tokenAddress {
    color: #e0e2ea;
}
#tokenCopyIcon { background: transparent; }
#tokenUsd {
    color: #e0e2ea;
    background: transparent;
    font-family: "Plus Jakarta Sans";
    font-size: 16px;
    font-weight: 600;
}
#tokenNative {
    color: #c0c7d4;
    background: transparent;
    font-family: "Source Code Pro";
    font-size: 14px;
    font-weight: 400;
}
#tokenMore {
    background: transparent;
    color: #c0c7d4;
    border: 0;
    border-radius: 16px;
    font-size: 18px;
    font-weight: 600;
    padding: 0;
}
#tokenMore:hover {
    background: #12161d;
    color: #e0e2ea;
}
QTableWidget {
    background: #1c1c1d;
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    border: 1px solid #3e88f7;
    gridline-color: #2c2c2e;
    selection-background-color: #3e88f7;
    selection-color: #ffffff;
}
QHeaderView::section {
    background: #1d1d1d;
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    border: 0;
    padding: 6px;
    font-weight: 700;
}
QTableWidget::item:alternate { background: #1d1d1d; }
#txPane {
    background: #1c1c1d;
    border: 1px solid #3e88f7;
    border-radius: 8px;
}
#preview {
    background: #1c1c1d;
    color: #e0e2ea;
    font-family: "Plus Jakarta Sans";
    border: 0;
    border-radius: 8px;
    padding: 12px;
    selection-background-color: #3e88f7;
    selection-color: #ffffff;
}
#previewFailed {
    background: #1c1c1d;
    border: 0;
    border-radius: 8px;
    padding: 12px;
    color: #eb5545;
    font-weight: 700;
    selection-background-color: #3e88f7;
    selection-color: #ffffff;
}
QScrollBar:vertical { background: #1d1d1d; width: 10px; margin: 0 0 8px 0; }
QScrollBar::handle:vertical { background: #3a3a3c; border-radius: 4px; }
QScrollBar:horizontal { background: #1d1d1d; height: 10px; margin: 0 8px 0 8px; }
QScrollBar::handle:horizontal { background: #3a3a3c; border-radius: 4px; }
"""
