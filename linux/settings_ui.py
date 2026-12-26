from PyQt6.QtCore import QLocale, Qt, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QVBoxLayout, QWidget)
import preferences as prefs

# English source, Simplified Chinese and Italian.
STRINGS = """
Choose how to sign in|选择登录方式|Scegli come accedere
Continue in browser|在浏览器中继续|Continua nel browser
Use device code|使用设备代码|Usa codice dispositivo
Starting sign-in…|正在启动登录…|Accesso in corso…
Open this link on any device and enter the code.|在任意设备上打开此链接并输入代码。|Apri il link su un dispositivo e inserisci il codice.
Copy link|复制链接|Copia link
Copy code|复制代码|Copia codice
Cancel|取消|Annulla
Sign-in failed or expired. Try again.|登录失败或已过期，请重试。|Accesso non riuscito o scaduto. Riprova.
Settings|设置|Impostazioni
Accounts|账号|Account
General|通用|Generale
Launch at login|登录时启动|Avvia all’accesso
Show percentage in tray|在托盘显示剩余百分比|Mostra la percentuale nella barra
Tray usage window|托盘用量周期|Intervallo nella barra
Show 5-hour usage|显示 5 小时用量|Mostra utilizzo di 5 ore
5 hours|5 小时|5 ore
Weekly|每周|Settimanale
Language|语言|Lingua
System default|跟随系统|Predefinita di sistema
Automation|自动化|Automazione
Use expiring reset credits|自动使用即将过期的重置次数|Usa i ripristini in scadenza
Checks all accounts 10, 5 and 1 minute before expiry. This can spend a reset credit.|在到期前 10、5 和 1 分钟检查所有账号。可能会消耗重置次数。|Controlla tutti gli account 10, 5 e 1 minuto prima della scadenza. Può consumare un credito.
Open reset log|打开重置日志|Apri registro dei ripristini
Low quota reminder|低额度提醒|Avviso quota bassa
Off|关闭|Disattivato
Version|版本|Versione
Save current login|保存当前登录|Salva accesso attuale
+ Add account|+ 添加账号|+ Aggiungi account
Refresh all|全部刷新|Aggiorna tutto
Manage accounts|管理账号|Gestisci account
Quit|退出|Esci
Remove|移除|Rimuovi
Sign in again|重新登录|Accedi di nuovo
Switch account|切换账号|Cambia account
Active|当前|Attivo
Saved|已保存|Salvato
Check login|检查登录|Verifica accesso
Connect your first account|连接第一个账号|Collega il primo account
Save the current Codex login or add an account in your browser.|保存当前 Codex 登录或在浏览器中添加账号。|Salva l’accesso attuale o aggiungi un account nel browser.
Plan unavailable|套餐未知|Piano sconosciuto
Add a note or nickname|添加备注或昵称|Aggiungi nota o soprannome
Login verified|登录已验证|Accesso verificato
Waiting for first check|等待首次检查|In attesa di verifica
Last verified|上次验证|Ultima verifica
Auth refreshed|认证刷新|Ultimo rinnovo
Reset credits|重置次数|Ripristini
Keep the tray app running to check all saved accounts every five minutes.|保持托盘应用运行，每五分钟检查所有账号。|Lascia l’app in esecuzione per controllare gli account ogni cinque minuti.
Checking all accounts…|正在检查所有账号…|Verifica degli account…
Checking T3 and switching…|正在检查 T3 并切换…|Verifica di T3 e cambio account…
Complete sign-in in your browser…|请在浏览器中完成登录…|Completa l’accesso nel browser…
Low quota|剩余额度不足|Quota bassa
Codex account needs attention|请检查 Codex 账号|Verifica l’account Codex
No saved login active|未启用已保存账号|Nessun account salvato attivo
{0} saved   ·   {1} need attention   ·   Checks every 5 minutes|已保存 {0} 个账号   ·   {1} 个需检查   ·   每 5 分钟检查|{0} salvati   ·   {1} da verificare   ·   Controllo ogni 5 minuti
{0}% left|剩余 {0}%|{0}% residuo
Resets|重置于|Ripristino
Switch local Codex to {0}?|切换本地 Codex 至 {0}？|Passare a {0} in Codex?
The current login will be saved. Existing clients may need a restart.|将保存当前登录。可能需要重启已运行的客户端。|L’accesso attuale verrà salvato. Potrebbe essere necessario riavviare i client.
Delete the saved login and notes for {0}?|删除 {0} 的登录和备注？|Eliminare accesso e note per {0}?
Run codex login in a terminal for the active account, then click Save current login.|在终端运行 codex login，然后点击保存当前登录。|Esegui codex login nel terminale e salva l’accesso attuale.
"""
translations = {key: (zh, it) for key, zh, it in
                (row.split("|") for row in STRINGS.strip().splitlines())}


def translate(language, text):
    if language == "system":
        language = QLocale.system().name().split("_")[0]
    if language in ("zh", "it") and text in translations:
        return translations[text][language == "it"]
    return text


def tray_icon(percent):
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#164d70"))
    p.drawRoundedRect(0, 0, 64, 64, 14, 14)
    font = QFont("Sans Serif")
    font.setBold(True)
    font.setPixelSize(26 if percent == 100 else 38)
    p.setFont(font)
    p.setPen(QColor("white"))
    p.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, str(percent))
    p.end()
    return QIcon(pix)


def page(window):
    t = window.t
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    body = QWidget()
    area.setWidget(body)
    layout = QVBoxLayout(body)
    layout.setContentsMargins(24, 18, 24, 18)
    top = QHBoxLayout()
    layout.addLayout(top)
    back = QPushButton("‹  " + t("Accounts"))
    back.clicked.connect(lambda: window.pages.setCurrentIndex(0))
    top.addWidget(back)
    heading = QLabel(t("Settings"))
    heading.setStyleSheet("font-size:22px;font-weight:600")
    top.addWidget(heading, 1)

    def section(title):
        header = QLabel(t(title))
        header.setStyleSheet("font-size:16px;font-weight:600;margin-top:12px")
        layout.addWidget(header)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setVerticalSpacing(10)
        layout.addLayout(form)
        return form

    def toggle(key, text):
        box = QCheckBox(t(text))
        box.setObjectName(key)
        box.setChecked(prefs.startup_enabled() if key == "startup" else window.options[key])
        box.clicked.connect(lambda value: window.setting(key, value))
        form.addRow(box)

    def choice(key, text, values):
        box = QComboBox()
        box.setObjectName(key)
        for value, title in values:
            box.addItem(t(title), value)
        box.setCurrentIndex(box.findData(window.options[key]))
        box.currentIndexChanged.connect(lambda _: window.setting(key, box.currentData()))
        form.addRow(t(text), box)

    form = section("General")
    toggle("startup", "Launch at login")
    toggle("percentage", "Show percentage in tray")
    choice("period", "Tray usage window", [(300, "5 hours"), (10080, "Weekly")])
    toggle("five", "Show 5-hour usage")
    choice("language", "Language", [("system", "System default"), ("en", "English"),
                                     ("zh", "简体中文"), ("it", "Italiano")])
    form = section("Automation")
    toggle("auto_reset", "Use expiring reset credits")
    hint = QLabel(t("Checks all accounts 10, 5 and 1 minute before expiry. This can spend a reset credit."))
    hint.setWordWrap(True)
    form.addRow(hint)
    log = QPushButton(t("Open reset log"))
    def open_log():
        path = prefs.log_path()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path if path.exists() else path.parent)))
    log.clicked.connect(open_log)
    form.addRow(log)
    choice("threshold", "Low quota reminder", [(0, "Off")] + [(i, f"{i}%") for i in range(1, 100)])
    layout.addStretch()
    layout.addWidget(QLabel(t("Version") + " 0.2.1"))
    return area
