"""DummyCast - PySide6 Masaüstü Arayüzü."""
from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import mss
import queue
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRegularExpression, QSize, QTime, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QRegularExpressionValidator,
    QShortcut,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSplitter,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from . import config
from .audio import (
    OtomatikSesYonlendirici,
    SesCihazi,
    SesYakalayici,
    ana_hoparloru_varsayilan_yap,
    cihaz_dummy_mi,
    cihaz_hoparlor_mu,
    dummy_ses_cihazini_bul,
    ses_cihazlarini_listele,
)
from .config import (
    COZUNURLUK_SECENEKLERI,
    FPS_SECENEKLERI,
    KALITE_SECENEKLERI,
    KODEK_SECENEKLERI,
    SES_BITRATE_SECENEKLERI,
    SESSIZLIK_SECENEKLERI,
    Ayarlar,
    aktif_kayit_dizini,
    saniyeyi_parcala,
    sure_aciklama_metni,
    sure_metni_coz,
)
from .displays import (
    VK_BACK,
    VK_CONTROL,
    VK_DELETE,
    VK_DOWN,
    VK_END,
    VK_ESCAPE,
    VK_F,
    VK_F5,
    VK_F11,
    VK_HOME,
    VK_LEFT,
    VK_MENU,
    VK_NEXT,
    VK_PRIOR,
    VK_RETURN,
    VK_RIGHT,
    VK_SHIFT,
    VK_SPACE,
    VK_TAB,
    VK_UP,
    _MEDYA_EXELER,
    AcikPencere,
    Ekran,
    acik_pencereleri_listele,
    dummy_ekrani_bul,
    ekrandaki_ust_pencereyi_bul,
    ekranlari_listele,
    kisayol_tus_gonder,
    metin_gonder,
    pencereyi_ekrana_tasi,
    tus_gonder,
    uzak_fare_surukle,
    uzak_fare_tekerlek,
    uzak_fare_tikla,
    uzak_fare_uyandir,
)
from .library import KayitOgesi, Kutuphane
from .recorder import YONTEMLER, Kaydedici, bos_alan_gb
from .winutil import uykuyu_engelle


def _sure_bicimle(saniye: float) -> str:
    sn = max(0, int(saniye))
    saat, kalan = divmod(sn, 3600)
    dk, sn = divmod(kalan, 60)
    if saat:
        return f"{saat:02d}:{dk:02d}:{sn:02d}"
    return f"{dk:02d}:{sn:02d}"


def _boyut_bicimle(bayt: int) -> str:
    if bayt < 1024 ** 2:
        return f"{bayt / 1024:.0f} KB"
    if bayt < 1024 ** 3:
        return f"{bayt / 1024 ** 2:.1f} MB"
    return f"{bayt / 1024 ** 3:.2f} GB"


_STIL = """
QMainWindow, QWidget {
    background-color: #0f141c;
    color: #e6edf3;
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}
QTabWidget::pane {
    border: 1px solid #232d3d;
    background-color: #0f141c;
    border-radius: 6px;
}
QTabBar::tab {
    background-color: #161d29;
    color: #9fb0c7;
    padding: 10px 20px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: #1f2a3a;
    color: #ffffff;
    border-bottom: 2px solid #3b82f6;
}
QTabBar::tab:hover:!selected {
    background-color: #1b2433;
}
QGroupBox {
    background-color: #161d29;
    border: 1px solid #243044;
    border-radius: 8px;
    margin-top: 12px;
    padding: 14px 12px 12px 12px;
    font-weight: 600;
    color: #b7c6db;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    color: #7fb3ff;
}
QComboBox, QLineEdit {
    background-color: #0f141c;
    border: 1px solid #2d3b52;
    border-radius: 6px;
    padding: 6px 10px;
    min-height: 20px;
    color: #e6edf3;
}
QComboBox:hover, QLineEdit:hover, QLineEdit:focus {
    border-color: #46618a;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #161d29;
    border: 1px solid #2d3b52;
    selection-background-color: #2563eb;
    color: #e6edf3;
}
QPushButton {
    background-color: #1f2a3a;
    border: 1px solid #2e3e56;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
    color: #e6edf3;
}
QPushButton:hover {
    background-color: #273549;
    border-color: #4b658c;
}
QPushButton:pressed {
    background-color: #18212e;
}
QPushButton:disabled {
    background-color: #141a24;
    color: #5b697d;
    border-color: #1e2634;
}
QPushButton#kayitBtn {
    background-color: #dc2626;
    border-color: #ef4444;
    color: #ffffff;
    font-size: 15px;
    padding: 12px 20px;
    border-radius: 8px;
}
QPushButton#kayitBtn:hover {
    background-color: #b91c1c;
}
QPushButton#kayitBtn[durum="kayitta"] {
    background-color: #f59e0b;
    border-color: #fbbf24;
    color: #111827;
}
QPushButton#kayitBtn[durum="kayitta"]:hover {
    background-color: #d97706;
}
QPushButton#silBtn {
    background-color: #3f1d24;
    border-color: #7f1d1d;
    color: #fca5a5;
}
QPushButton#silBtn:hover {
    background-color: #7f1d1d;
    color: #ffffff;
}
QProgressBar {
    background-color: #0b0f15;
    border: 1px solid #243044;
    border-radius: 5px;
    text-align: center;
    height: 14px;
}
QProgressBar::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                      stop:0 #22c55e, stop:0.7 #eab308, stop:1 #ef4444);
    border-radius: 4px;
}
QListWidget {
    background-color: #131a24;
    border: 1px solid #243044;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}
QListWidget::item {
    border-radius: 6px;
    padding: 6px;
    margin: 2px 0;
}
QListWidget::item:selected {
    background-color: #1e3a5f;
    border: 1px solid #3b82f6;
}
QListWidget::item:hover:!selected {
    background-color: #1a2332;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #232d3d;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #3b82f6;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #ffffff;
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
QCheckBox {
    spacing: 8px;
}
QLabel#uyariEtiketi {
    background-color: #3b2a10;
    border: 1px solid #854d0e;
    border-radius: 6px;
    padding: 8px 10px;
    color: #fde68a;
}
QLabel#bilgiKutusu {
    background-color: #122136;
    border: 1px solid #1e3a5f;
    border-radius: 6px;
    padding: 8px 10px;
    color: #bfdbfe;
}
"""


class _OnizlemeCalisani(QObject):
    """Seçili ekranın canlı önizlemesini üretir (boşta 2 FPS, fare üzerindeyken ~15 FPS)."""
    kare_hazir = Signal(QImage)
    hata_olustu = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._kilit = threading.Lock()
        self._uyandir = threading.Event()
        self._bolge: dict | None = None
        self._aktif = False
        self._hizli = False
        self._kayitta = False
        self._dur = False
        self._thread: threading.Thread | None = None

    def baslat(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._dur = False
        self._thread = threading.Thread(target=self._dongu, daemon=True, name="onizleme")
        self._thread.start()

    def kapat(self) -> None:
        self._dur = True
        self._uyandir.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)

    def ayarla(self, aktif: bool, ekran: Ekran | None, kayitta: bool = False) -> None:
        with self._kilit:
            self._aktif = aktif and (ekran is not None)
            self._kayitta = kayitta
            self._bolge = (
                {"left": ekran.x, "top": ekran.y, "width": ekran.genislik, "height": ekran.yukseklik}
                if ekran else None
            )
        self._uyandir.set()

    def hiz_ayarla(self, hizli: bool) -> None:
        with self._kilit:
            self._hizli = hizli
        if hizli:
            self._uyandir.set()

    def _dongu(self) -> None:
        sct = None
        son_hata = 0.0
        try:
            while not self._dur:
                with self._kilit:
                    aktif = self._aktif
                    bolge = self._bolge
                    if self._hizli:
                        aralik = 0.085 if self._kayitta else 0.065
                    else:
                        aralik = 1.00 if self._kayitta else 0.45
                if not aktif or not bolge:
                    self._uyandir.wait(timeout=0.25)
                    self._uyandir.clear()
                    continue
                t0 = time.time()
                try:
                    if sct is None:
                        sct = getattr(mss, "MSS", mss.mss)()
                    img = sct.grab(bolge)
                    qimg = QImage(img.bgra, img.width, img.height, img.width * 4,
                                  QImage.Format.Format_ARGB32).copy()
                    self.kare_hazir.emit(qimg)
                except Exception as e:
                    if time.time() - son_hata > 3.0:
                        son_hata = time.time()
                        self.hata_olustu.emit(str(e))
                    if sct is not None:
                        try:
                            sct.close()
                        except Exception:
                            pass
                        sct = None
                bekle = max(0.01, aralik - (time.time() - t0))
                self._uyandir.wait(timeout=bekle)
                self._uyandir.clear()
        finally:
            if sct is not None:
                try:
                    sct.close()
                except Exception:
                    pass


class _SureGirisAlani(QWidget):
    """Saat (3 hane) : Dakika (2 hane) : Saniye (2 hane) özel sayaç giriş bileşeni.
    0011205 şeklinde aralıksız yazıldığında otomatik olarak 001 : 12 : 05 kutularına yerleşir."""

    degisti = Signal(int)  # toplam saniye

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dahili = False
        self._secim_koru: QWidget | None = None

        satir = QHBoxLayout(self)
        satir.setContentsMargins(0, 0, 0, 0)
        satir.setSpacing(4)

        self.saat_edit = self._kutu_olustur(3, "000", 54)
        self.dk_edit = self._kutu_olustur(2, "00", 42)
        self.sn_edit = self._kutu_olustur(2, "00", 42)
        self._kutular = (self.saat_edit, self.dk_edit, self.sn_edit)

        satir.addWidget(self.saat_edit)
        satir.addWidget(self._birim_etiket("sa"))
        satir.addWidget(self._ayrac_etiket())
        satir.addWidget(self.dk_edit)
        satir.addWidget(self._birim_etiket("dk"))
        satir.addWidget(self._ayrac_etiket())
        satir.addWidget(self.sn_edit)
        satir.addWidget(self._birim_etiket("sn"))
        satir.addStretch()

        self.sifirla_btn = QPushButton("✕")
        self.sifirla_btn.setFixedWidth(30)
        self.sifirla_btn.setToolTip("Sayacı sıfırla (000:00:00 = Süresiz)")
        self.sifirla_btn.clicked.connect(lambda: self.deger_ata(0, bildirim=True))
        satir.addWidget(self.sifirla_btn)

        self.saat_edit.textEdited.connect(lambda t: self._metin_yazildi(0, t))
        self.dk_edit.textEdited.connect(lambda t: self._metin_yazildi(1, t))
        self.sn_edit.textEdited.connect(lambda t: self._metin_yazildi(2, t))
        for k in self._kutular:
            k.editingFinished.connect(self._bicimi_tamamla)
            k.installEventFilter(self)

        self.deger_ata(0, bildirim=False)

    def _kutu_olustur(self, hane: int, bos: str, genislik: int) -> QLineEdit:
        e = QLineEdit()
        e.setMaxLength(hane)
        e.setPlaceholderText(bos)
        e.setAlignment(Qt.AlignmentFlag.AlignCenter)
        e.setFixedWidth(genislik)
        e.setValidator(QRegularExpressionValidator(QRegularExpression(rf"^\d{{0,{hane}}}$"), e))
        e.setStyleSheet(
            "font-family: 'Consolas', 'Segoe UI', monospace; font-size: 14px; "
            "font-weight: 700; padding: 5px 4px;"
        )
        return e

    @staticmethod
    def _birim_etiket(metin: str) -> QLabel:
        lbl = QLabel(metin)
        lbl.setStyleSheet("color: #7c8ea6; font-size: 11px; font-weight: 600;")
        return lbl

    @staticmethod
    def _ayrac_etiket() -> QLabel:
        lbl = QLabel(":")
        lbl.setStyleSheet("color: #9fb0c7; font-size: 15px; font-weight: 700;")
        return lbl

    def eventFilter(self, obj, event) -> bool:
        if obj in self._kutular:
            if event.type() == QEvent.Type.FocusIn:
                self._secim_koru = obj
                QTimer.singleShot(0, obj.selectAll)
            elif event.type() == QEvent.Type.MouseButtonPress:
                if not obj.hasFocus():
                    self._secim_koru = obj
            elif event.type() == QEvent.Type.MouseButtonRelease:
                if self._secim_koru is obj:
                    self._secim_koru = None
                    obj.selectAll()
                    return True
            elif event.type() == QEvent.Type.KeyPress:
                if event.matches(QKeySequence.StandardKey.Paste):
                    pano = QApplication.clipboard().text().strip()
                    sn = sure_metni_coz(pano)
                    if sn > 0 or pano in ("0", "0000000"):
                        self.deger_ata(sn, bildirim=True)
                        return True
                idx = self._kutular.index(obj)
                if (
                    event.key() == Qt.Key.Key_Backspace
                    and idx > 0
                    and not obj.selectedText()
                    and obj.cursorPosition() == 0
                ):
                    onceki = self._kutular[idx - 1]
                    onceki.setFocus()
                    onceki.end(False)
                    return True
                # Dolu kutuda rakam yazılırsa taşan rakamı otomatik sonraki kutuya aktar
                metin = event.text()
                if (
                    metin.isdigit()
                    and idx < 2
                    and len(obj.text()) >= obj.maxLength()
                    and not obj.selectedText()
                ):
                    sonraki = self._kutular[idx + 1]
                    sonraki.setFocus()
                    sonraki.setText(metin)
                    self._metin_yazildi(idx + 1, metin)
                    return True
        return super().eventFilter(obj, event)

    def _metin_yazildi(self, idx: int, metin: str) -> None:
        if self._dahili:
            return
        kutu = self._kutular[idx]
        if idx < 2 and len(metin) >= kutu.maxLength():
            sonraki = self._kutular[idx + 1]
            sonraki.setFocus()
            sonraki.selectAll()
        self.degisti.emit(self.toplam_saniye())

    def _bicimi_tamamla(self) -> None:
        if self._dahili:
            return
        sa, dk, sn = self.parcalar()
        if dk >= 60 or sn >= 60:
            sa, dk, sn = saniyeyi_parcala(sa * 3600 + dk * 60 + sn)
        self._dahili = True
        try:
            self.saat_edit.setText(f"{sa:03d}")
            self.dk_edit.setText(f"{dk:02d}")
            self.sn_edit.setText(f"{sn:02d}")
        finally:
            self._dahili = False
        self.degisti.emit(self.toplam_saniye())

    def parcalar(self) -> tuple[int, int, int]:
        sa = int(self.saat_edit.text() or "0")
        dk = int(self.dk_edit.text() or "0")
        sn = int(self.sn_edit.text() or "0")
        return sa, dk, sn

    def toplam_saniye(self) -> int:
        sa, dk, sn = self.parcalar()
        return max(0, sa * 3600 + dk * 60 + sn)

    def kod_metni(self) -> str:
        toplam = self.toplam_saniye()
        if toplam <= 0:
            return ""
        sa, dk, sn = saniyeyi_parcala(toplam)
        return f"{sa:03d}{dk:02d}{sn:02d}"

    def aciklama(self) -> str:
        sa, dk, sn = saniyeyi_parcala(self.toplam_saniye())
        return sure_aciklama_metni(sa, dk, sn)

    def deger_ata(self, toplam_sn: int, bildirim: bool = False) -> None:
        sa, dk, sn = saniyeyi_parcala(toplam_sn)
        self._dahili = True
        try:
            self.saat_edit.setText(f"{sa:03d}")
            self.dk_edit.setText(f"{dk:02d}")
            self.sn_edit.setText(f"{sn:02d}")
        finally:
            self._dahili = False
        if bildirim:
            self.degisti.emit(self.toplam_saniye())


class _EtkilesimliOnizleme(QWidget):
    """Dummy ekranın görüntüsünü çizer ve fare tıklama / çift tıklama / tekerlek hareketlerini
    doğrudan Dummy ekrandaki koordinata iletir."""

    uzerinde_degisti = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(480, 290)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._pixmap = QPixmap()
        self._bos_metin = "Önizleme hazırlanıyor..."
        self._ekran: Ekran | None = None
        self._etkilesim_izni = True
        self._fare_iceride = False
        self._fare_pos = QPoint()
        self._bas_pos: QPoint | None = None
        self._bas_koord: tuple[int, int] | None = None
        self._cift_tik_islendi = False
        self._son_oto_uyandir = 0.0

        self._is_kuyrugu: queue.Queue = queue.Queue(maxsize=64)
        threading.Thread(target=self._is_calistir, daemon=True, name="uzak-fare").start()

    def _is_calistir(self) -> None:
        while True:
            gorev = self._is_kuyrugu.get()
            if gorev is None:
                break
            fn, args = gorev
            try:
                fn(*args)
            except Exception as e:
                logging.debug("Uzak fare hatası: %s", e)

    def ekran_ayarla(self, ekran: Ekran | None, etkilesim_izni: bool = True) -> None:
        self._ekran = ekran
        self._etkilesim_izni = etkilesim_izni
        self.update()

    def setPixmap(self, pm: QPixmap) -> None:
        self._pixmap = pm
        if not pm.isNull():
            self._bos_metin = ""
        self.update()

    def setText(self, metin: str) -> None:
        self._pixmap = QPixmap()
        self._bos_metin = metin
        self.update()

    def _hedef_dikdortgen(self) -> QRect:
        if self._pixmap.isNull():
            return QRect()
        alan = self.rect().adjusted(4, 4, -4, -4)
        boyut = self._pixmap.size().scaled(alan.size(), Qt.AspectRatioMode.KeepAspectRatio)
        x = alan.x() + (alan.width() - boyut.width()) // 2
        y = alan.y() + (alan.height() - boyut.height()) // 2
        return QRect(x, y, boyut.width(), boyut.height())

    def _ekran_koordinati(self, pos: QPoint) -> tuple[int, int] | None:
        if not self._etkilesim_izni or self._ekran is None:
            return None
        hedef = self._hedef_dikdortgen()
        if hedef.isEmpty() or not hedef.contains(pos):
            return None
        u = (pos.x() - hedef.x()) / max(1, hedef.width())
        v = (pos.y() - hedef.y()) / max(1, hedef.height())
        dx = self._ekran.x + int(u * self._ekran.genislik)
        dy = self._ekran.y + int(v * self._ekran.yukseklik)
        dx = max(self._ekran.x, min(self._ekran.x + self._ekran.genislik - 1, dx))
        dy = max(self._ekran.y, min(self._ekran.y + self._ekran.yukseklik - 1, dy))
        return dx, dy

    def enterEvent(self, event) -> None:
        self._fare_iceride = True
        self.uzerinde_degisti.emit(True)
        # Fare önizlemeye girdiğinde video oynatıcının gizlenmiş alt çubuğunu otomatik uyandır
        simdi = time.time()
        if self._etkilesim_izni and self._ekran is not None and (simdi - self._son_oto_uyandir) > 3.0:
            self._son_oto_uyandir = simdi
            cx = self._ekran.x + self._ekran.genislik // 2
            cy = self._ekran.y + int(self._ekran.yukseklik * 0.78)
            try:
                self._is_kuyrugu.put_nowait((uzak_fare_uyandir, (cx, cy)))
            except queue.Full:
                pass
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._fare_iceride = False
        self._bas_pos = None
        self._bas_koord = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.uzerinde_degisti.emit(False)
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:
        self._fare_pos = event.position().toPoint()
        koord = self._ekran_koordinati(self._fare_pos)
        self.setCursor(Qt.CursorShape.CrossCursor if koord else Qt.CursorShape.ArrowCursor)
        self.update()
        super().mouseMoveEvent(event)

    @staticmethod
    def _buton_adi(btn: Qt.MouseButton) -> str:
        if btn == Qt.MouseButton.LeftButton:
            return "sol"
        if btn == Qt.MouseButton.RightButton:
            return "sag"
        if btn == Qt.MouseButton.MiddleButton:
            return "orta"
        return ""

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        pos = event.position().toPoint()
        koord = self._ekran_koordinati(pos)
        if koord is None:
            return
        self._bas_pos = pos
        self._bas_koord = koord
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._cift_tik_islendi:
            self._cift_tik_islendi = False
            self._bas_pos = None
            self._bas_koord = None
            event.accept()
            return

        pos = event.position().toPoint()
        bitis_koord = self._ekran_koordinati(pos)
        bas_pos = self._bas_pos
        bas_koord = self._bas_koord
        self._bas_pos = None
        self._bas_koord = None

        tur = self._buton_adi(event.button())
        if not tur:
            return

        # Sol tuşla sürükleme yapıldıysa (film sarma / kaydırma çubuğu) sürükle-bırak gönder
        if (
            tur == "sol"
            and bas_pos is not None
            and bas_koord is not None
            and bitis_koord is not None
            and (pos - bas_pos).manhattanLength() >= 10
        ):
            try:
                self._is_kuyrugu.put_nowait(
                    (uzak_fare_surukle, (bas_koord[0], bas_koord[1], bitis_koord[0], bitis_koord[1]))
                )
            except queue.Full:
                pass
            event.accept()
            return

        hedef = bitis_koord or bas_koord
        if hedef is None:
            return
        try:
            self._is_kuyrugu.put_nowait((uzak_fare_tikla, (hedef[0], hedef[1], tur, False)))
        except queue.Full:
            pass
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        pos = event.position().toPoint()
        koord = self._ekran_koordinati(pos)
        if koord is None:
            return
        tur = self._buton_adi(event.button()) or "sol"
        self._cift_tik_islendi = True
        self._bas_pos = None
        self._bas_koord = None
        try:
            self._is_kuyrugu.put_nowait((uzak_fare_tikla, (koord[0], koord[1], tur, True)))
        except queue.Full:
            pass
        event.accept()

    def wheelEvent(self, event) -> None:
        koord = self._ekran_koordinati(event.position().toPoint())
        if koord is None:
            event.ignore()
            return
        delta = event.angleDelta().y()
        if delta:
            try:
                self._is_kuyrugu.put_nowait((uzak_fare_tekerlek, (koord[0], koord[1], delta)))
            except queue.Full:
                pass
        event.accept()

    def focusNextPrevChild(self, next_child: bool) -> bool:
        # Önizleme üzerindeyken Tab ve ok tuşları odağı başka butona kaçırmasın, Dummy'ye gitsin
        if self._fare_iceride and self._etkilesim_izni:
            return False
        return super().focusNextPrevChild(next_child)

    def focusInEvent(self, event) -> None:
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self.update()
        super().focusOutEvent(event)

    @staticmethod
    def _uzak_tus_calistir(ekran: Ekran, vk: int) -> None:
        hwnd = ekrandaki_ust_pencereyi_bul(ekran)
        if hwnd:
            tus_gonder(hwnd, vk)

    @staticmethod
    def _uzak_kisayol_calistir(ekran: Ekran, modlar: list[int], vk: int) -> None:
        hwnd = ekrandaki_ust_pencereyi_bul(ekran)
        if hwnd:
            kisayol_tus_gonder(hwnd, modlar, vk)

    @staticmethod
    def _uzak_metin_calistir(ekran: Ekran, metin: str) -> None:
        hwnd = ekrandaki_ust_pencereyi_bul(ekran)
        if hwnd:
            metin_gonder(hwnd, metin)

    def keyPressEvent(self, event) -> None:
        """Önizlemeye tıklandığında klavyeden basılan tüm yazı (Türkçe dahil), yön tuşları ve
        Ctrl+V / Ctrl+A gibi kısayolları doğrudan Dummy ekrandaki pencereye iletir."""
        if not self._etkilesim_izni or self._ekran is None:
            super().keyPressEvent(event)
            return

        key = event.key()
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
            event.accept()
            return

        ekran = self._ekran
        mods = event.modifiers()
        metin = event.text()

        ozel_harita = {
            Qt.Key.Key_Space: VK_SPACE,
            Qt.Key.Key_Return: VK_RETURN,
            Qt.Key.Key_Enter: VK_RETURN,
            Qt.Key.Key_Backspace: VK_BACK,
            Qt.Key.Key_Delete: VK_DELETE,
            Qt.Key.Key_Tab: VK_TAB,
            Qt.Key.Key_Escape: VK_ESCAPE,
            Qt.Key.Key_Left: VK_LEFT,
            Qt.Key.Key_Right: VK_RIGHT,
            Qt.Key.Key_Up: VK_UP,
            Qt.Key.Key_Down: VK_DOWN,
            Qt.Key.Key_Home: VK_HOME,
            Qt.Key.Key_End: VK_END,
            Qt.Key.Key_PageUp: VK_PRIOR,
            Qt.Key.Key_PageDown: VK_NEXT,
            Qt.Key.Key_F5: VK_F5,
            Qt.Key.Key_F11: VK_F11,
        }
        # F1..F12 tuşları
        if Qt.Key.Key_F1 <= key <= Qt.Key.Key_F12:
            ozel_harita.setdefault(key, 0x70 + (int(key) - int(Qt.Key.Key_F1)))

        ctrl_basili = bool(mods & Qt.KeyboardModifier.ControlModifier)
        alt_basili = bool(mods & Qt.KeyboardModifier.AltModifier)
        shift_basili = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        # Türkçe klavyede AltGr (@, €, {, [, \, | vb.) Ctrl+Alt olarak gelir ve metin üretir
        altgr_karakter = ctrl_basili and alt_basili and bool(metin) and ord(metin[0]) >= 32

        if (ctrl_basili or alt_basili) and not altgr_karakter:
            ana_vk = ozel_harita.get(key, 0)
            if not ana_vk and Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
                ana_vk = ord("A") + (int(key) - int(Qt.Key.Key_A))
            elif not ana_vk and Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
                ana_vk = ord("0") + (int(key) - int(Qt.Key.Key_0))
            if ana_vk:
                mod_vkler: list[int] = []
                if ctrl_basili:
                    mod_vkler.append(VK_CONTROL)
                if alt_basili:
                    mod_vkler.append(VK_MENU)
                if shift_basili:
                    mod_vkler.append(VK_SHIFT)
                try:
                    self._is_kuyrugu.put_nowait((self._uzak_kisayol_calistir, (ekran, mod_vkler, ana_vk)))
                except queue.Full:
                    pass
                event.accept()
                return

        if key in ozel_harita:
            try:
                self._is_kuyrugu.put_nowait((self._uzak_tus_calistir, (ekran, ozel_harita[key])))
            except queue.Full:
                pass
            event.accept()
            return

        if metin and any(ord(c) >= 32 for c in metin):
            try:
                self._is_kuyrugu.put_nowait((self._uzak_metin_calistir, (ekran, metin)))
            except queue.Full:
                pass
            event.accept()
            return

        super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        arka = self.rect()
        p.setBrush(QColor("#070a0f"))
        klavye_odakli = self.hasFocus() and self._etkilesim_izni and not self._pixmap.isNull()
        if klavye_odakli:
            kenar_renk = QColor("#10b981")
        elif self._fare_iceride and not self._pixmap.isNull() and self._etkilesim_izni:
            kenar_renk = QColor("#3b82f6")
        else:
            kenar_renk = QColor("#1e293b")
        p.setPen(QPen(kenar_renk, 1.8 if klavye_odakli else 1.5))
        p.drawRoundedRect(arka.adjusted(1, 1, -1, -1), 6, 6)

        if self._pixmap.isNull():
            p.setPen(QColor("#64748b"))
            p.drawText(arka.adjusted(16, 16, -16, -16), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self._bos_metin)
            return

        hedef = self._hedef_dikdortgen()
        p.drawPixmap(hedef, self._pixmap)

        if self._fare_iceride and self._etkilesim_izni and hedef.contains(self._fare_pos):
            # Sanal imleç halkası
            p.setBrush(QColor(59, 130, 246, 55))
            p.setPen(QPen(QColor("#60a5fa"), 1.6))
            p.drawEllipse(self._fare_pos, 9, 9)
            p.setBrush(QColor("#ffffff"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(self._fare_pos, 2, 2)

        if (self._fare_iceride or klavye_odakli) and self._etkilesim_izni:
            rozet_metin = (
                "⌨️ Klavye & Fare Aktif: Doğrudan Yazın • Oklar • Ctrl+V • Çift Tık • Sürükle"
                if klavye_odakli
                else "🖱️ Tıklayınca Klavye de Aktif Olur • Çift Tık (Tam Ekran) • Sürükle (Sarma)"
            )
            rozet = QRect(hedef.x() + 8, hedef.y() + 8, min(hedef.width() - 16, 500), 24)
            p.setBrush(QColor(15, 20, 28, 215))
            p.setPen(QPen(QColor("#10b981" if klavye_odakli else "#334155"), 1))
            p.drawRoundedRect(rozet, 5, 5)
            p.setPen(QColor("#d1fae5" if klavye_odakli else "#dbeafe"))
            p.drawText(rozet.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, rozet_metin)


class _VideoEkrani(QVideoWidget):
    """Çift tık ve Escape / F ile tam ekrandan çıkabilen video bileşeni."""
    tam_ekran_degisti = Signal(bool)
    oynat_duraklat_istendi = Signal()

    def mouseDoubleClickEvent(self, event) -> None:
        hedef = not self.isFullScreen()
        self.setFullScreen(hedef)
        self.tam_ekran_degisti.emit(hedef)
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self.setFullScreen(False)
            self.tam_ekran_degisti.emit(False)
            event.accept()
            return
        if event.key() == Qt.Key.Key_F:
            hedef = not self.isFullScreen()
            self.setFullScreen(hedef)
            self.tam_ekran_degisti.emit(hedef)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Space:
            self.oynat_duraklat_istendi.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class _KaydirmasizComboBox(QComboBox):
    """Açılır liste kapalıyken fare tekerleğiyle yanlışlıkla değer değişmesini önler."""

    def wheelEvent(self, event) -> None:
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()


class AnaPencere(QMainWindow):
    _kutuphane_hazir = Signal(list)
    _yonlendirme_hazir = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("DummyCast")
        if config.IKON_YOLU.exists():
            self.setWindowIcon(QIcon(str(config.IKON_YOLU)))
        self.resize(1220, 780)
        self.setMinimumSize(980, 640)

        self.ayar = Ayarlar.yukle()
        ana_hoparloru_varsayilan_yap()
        self.ses = SesYakalayici()
        self.yonlendirici = OtomatikSesYonlendirici()
        self.yonlendirici.acilista_temizle()
        self.kaydedici = Kaydedici(self.ses)
        self.kutuphane = Kutuphane(aktif_kayit_dizini(self.ayar))

        self._ekranlar: list[Ekran] = []
        self._ses_cihazlari: list[SesCihazi] = []
        self._pencereler: list[AcikPencere] = []
        self._sadece_ses_exeler: set[str] = set()
        self._ortak_onayli_exeler: set[str] = set()
        self._gecici_yonlendirme: dict[str, float] = {}
        self._son_hoparlor_kontrol = 0.0
        self._plan_hedef_zaman: datetime | None = None
        self._plan_link_acildi = False
        self._plan_sure_sn = 0
        self._plan_link = ""
        self._ogeler: list[KayitOgesi] = []
        self._secili_oge: KayitOgesi | None = None
        self._surukleniyor = False
        self._kapanis_bekleniyor = False
        self._ayar_yukleniyor = True
        self._son_secilecek_dosya = ""

        self._onizleme = _OnizlemeCalisani()
        self._onizleme.kare_hazir.connect(self._onizleme_guncelle)
        self._onizleme.hata_olustu.connect(self._onizleme_hata)
        self._yonlendirme_hazir.connect(self._yonlendirme_etiket_guncelle)

        self._arayuz_kur()
        self._baglantilari_kur()

        self._ayar_yukleniyor = False
        self._cihazlari_yenile()
        self._pencereleri_yenile()
        self._arşivi_yenile_arkaplan()
        self._onizleme.baslat()
        self._onizleme_durum_guncelle()

        self._ses_timer = QTimer(self)
        self._ses_timer.timeout.connect(self._ses_cubugu_guncelle)
        self._ses_timer.start(50)

        self._yonlendirme_timer = QTimer(self)
        self._yonlendirme_timer.timeout.connect(self._periyodik_pencere_ve_ses)
        self._yonlendirme_timer.start(1500)

        self._sayac_timer = QTimer(self)
        self._sayac_timer.timeout.connect(self._sayac_guncelle)
        self._sayac_timer.start(500)

        self._disk_timer = QTimer(self)
        self._disk_timer.timeout.connect(self._disk_guncelle)
        self._disk_timer.start(5000)
        self._disk_guncelle()

    # ================================================================== arayüz kurulumu
    def _arayuz_kur(self) -> None:
        self.sekmeler = QTabWidget()
        self.setCentralWidget(self.sekmeler)

        self.sekmeler.addTab(self._kayit_sekmesi_olustur(), "🎬  Kayıt Stüdyosu")
        self.sekmeler.addTab(self._arsiv_sekmesi_olustur(), "📂  Kayıt Arşivi ve İzleme")
        self.sekmeler.currentChanged.connect(self._sekme_degisti)

        self.statusBar().showMessage("Hazır")

    def _kayit_sekmesi_olustur(self) -> QWidget:
        kok = QWidget()
        ana = QHBoxLayout(kok)
        ana.setContentsMargins(12, 12, 12, 12)
        ana.setSpacing(14)

        # --- Sol kolon (ayarlar ve kaynaklar)
        sol_scroll = QScrollArea()
        sol_scroll.setWidgetResizable(True)
        sol_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sol_scroll.setMinimumWidth(440)
        sol_scroll.setMaximumWidth(520)

        sol_icerik = QWidget()
        sol = QVBoxLayout(sol_icerik)
        sol.setSpacing(12)

        # 1) Ekran ve Ses Kaynağı
        kaynak_grp = QGroupBox("Ekran ve Ses Kaynağı")
        kl = QVBoxLayout(kaynak_grp)
        kl.setSpacing(8)

        ust_row = QHBoxLayout()
        ust_row.addWidget(QLabel("Kaydedilecek Ekran:"))
        ust_row.addStretch()
        self.yenile_btn = QPushButton("🔄 Yenile")
        self.yenile_btn.setToolTip("Dummy plug sonradan takıldıysa ekran ve ses cihazlarını yeniden tarar.")
        ust_row.addWidget(self.yenile_btn)
        kl.addLayout(ust_row)

        self.ekran_combo = _KaydirmasizComboBox()
        kl.addWidget(self.ekran_combo)

        self.ekran_uyari = QLabel(
            "⚠️ İkinci ekran (dummy plug) algılanmadı. Dummy plug'ı takıp ekranı 'Genişlet' moduna alın "
            "ve Yenile'ye basın."
        )
        self.ekran_uyari.setWordWrap(True)
        self.ekran_uyari.setObjectName("uyariEtiketi")
        self.ekran_uyari.setVisible(False)
        kl.addWidget(self.ekran_uyari)

        kl.addWidget(QLabel("🎬 Film Linkini Dummy Ekranda Aç (%100 Ayrı Ses - Önerilen):"))
        link_row = QHBoxLayout()
        link_row.setSpacing(6)
        self.film_url_edit = QLineEdit()
        self.film_url_edit.setPlaceholderText("Film linkini buraya yapıştırın (Ctrl+V)...")
        self.film_url_edit.setClearButtonEnabled(True)
        self.link_ac_btn = QPushButton("🚀 Dummy'de Aç")
        self.link_ac_btn.setToolTip(
            "Yapıştırdığınız (veya panodaki) film linkini ana ekrandaki tarayıcınızdan tamamen bağımsız bir "
            "tarayıcıda (ör. Edge) doğrudan Dummy ekranda açar. Ana bilgisayar sesleriniz kayda asla karışmaz."
        )
        link_row.addWidget(self.film_url_edit, 1)
        link_row.addWidget(self.link_ac_btn)
        kl.addLayout(link_row)

        kl.addWidget(QLabel("Veya Açık Pencereyi Taşı:"))
        self.pencere_combo = _KaydirmasizComboBox()
        kl.addWidget(self.pencere_combo)

        pencere_btn_row = QHBoxLayout()
        self.dummy_gonder_btn = QPushButton("📺 Dummy'ye Gönder")
        self.dummy_gonder_btn.setToolTip("Seçili pencereyi Dummy ekrana taşır, ekranı kaplar ve sesini Dummy'ye yönlendirir.")
        self.ana_ekrana_al_btn = QPushButton("⬅️ Ana Ekrana Al")
        self.ana_ekrana_al_btn.setToolTip("Seçili pencereyi ana ekranınıza geri getirir ve sesini ana hoparlöre döndürür.")
        self.ses_yonlendir_btn = QPushButton("🔇 Sadece Sesini Al")
        self.ses_yonlendir_btn.setToolTip("Seçili uygulamanın ses çıkışını ana hoparlörden kesip Dummy'ye yönlendirir.")
        pencere_btn_row.addWidget(self.dummy_gonder_btn, 1)
        pencere_btn_row.addWidget(self.ana_ekrana_al_btn, 1)
        pencere_btn_row.addWidget(self.ses_yonlendir_btn, 1)
        kl.addLayout(pencere_btn_row)

        kl.addWidget(QLabel("Ses Kaynağı (Dummy Plug Çıkışı):"))
        self.ses_combo = _KaydirmasizComboBox()
        kl.addWidget(self.ses_combo)

        ses_seviye_row = QHBoxLayout()
        ses_seviye_row.addWidget(QLabel("Gelen Ses:"))
        self.ses_bar = QProgressBar()
        self.ses_bar.setRange(0, 100)
        self.ses_bar.setTextVisible(False)
        ses_seviye_row.addWidget(self.ses_bar, 1)
        kl.addLayout(ses_seviye_row)

        self.oto_yonlendir_cb = QCheckBox(
            "Film uygulamasının sesini otomatik Dummy'ye yönlendir (ana hoparlör serbest kalır)"
        )
        self.oto_yonlendir_cb.setChecked(self.ayar.otomatik_ses_yonlendir)
        kl.addWidget(self.oto_yonlendir_cb)

        self.dinle_cb = QCheckBox("Yakalanan sesi ana hoparlörden de dinle")
        self.dinle_cb.setChecked(self.ayar.sesi_dinle)
        kl.addWidget(self.dinle_cb)

        ses_onar_row = QHBoxLayout()
        self.ses_onar_btn = QPushButton("🔊 Bilgisayar Sesini Onar")
        self.ses_onar_btn.setToolTip(
            "Windows varsayılan hoparlörünü gerçek hoparlörünüze (Realtek/Kulaklık) geri alır "
            "ve yönlendirilmiş tüm uygulamaların sesini ana hoparlöre döndürür."
        )
        self.win_ses_btn = QPushButton("⚙️ Windows Ses Ayarları")
        ses_onar_row.addWidget(self.ses_onar_btn, 3)
        ses_onar_row.addWidget(self.win_ses_btn, 2)
        kl.addLayout(ses_onar_row)

        self.yonlendirme_bilgi = QLabel(
            "💡 Filmi açtığınız pencereyi yukarıdan 'Dummy'ye Gönder' ile atın; ses ve görüntü otomatik yakalanır."
        )
        self.yonlendirme_bilgi.setWordWrap(True)
        self.yonlendirme_bilgi.setObjectName("bilgiKutusu")
        kl.addWidget(self.yonlendirme_bilgi)

        sol.addWidget(kaynak_grp)

        # 2) Film Kalitesi, Otomatik Ad & Klasör Ayarları
        ayar_grp = QGroupBox("Kayıt, Otomatik Bitiş ve Klasör Ayarları")
        grid = QGridLayout(ayar_grp)
        grid.setSpacing(8)

        grid.addWidget(QLabel("Film / Kayıt Adı:"), 0, 0)
        self.film_adi_edit = QLineEdit()
        self.film_adi_edit.setPlaceholderText("Boşsa Dummy sekmesinden otomatik alır...")
        self.film_adi_edit.setClearButtonEnabled(True)
        grid.addWidget(self.film_adi_edit, 0, 1)

        self.oto_baslik_cb = QCheckBox("Sekme başlığından film adını otomatik algıla")
        self.oto_baslik_cb.setChecked(self.ayar.otomatik_film_adi)
        grid.addWidget(self.oto_baslik_cb, 1, 0, 1, 2)

        grid.addWidget(QLabel("Kayıt Klasörü:"), 2, 0)
        klasor_row = QHBoxLayout()
        klasor_row.setSpacing(4)
        self.klasor_edit = QLineEdit(str(aktif_kayit_dizini(self.ayar)))
        self.klasor_edit.setReadOnly(True)
        self.klasor_edit.setToolTip(str(aktif_kayit_dizini(self.ayar)))
        self.klasor_sec_btn = QPushButton("📁 Seç")
        self.klasor_sec_btn.setToolTip("Kayıtların yazılacağı klasörü (ör. D: sürücüsü / Harici Disk) seçin.")
        self.klasor_ac_btn = QPushButton("📂")
        self.klasor_ac_btn.setMaximumWidth(36)
        self.klasor_ac_btn.setToolTip("Aktif kayıt klasörünü Dosya Gezgini'nde açar.")
        self.klasor_sifirla_btn = QPushButton("↩️")
        self.klasor_sifirla_btn.setMaximumWidth(36)
        self.klasor_sifirla_btn.setToolTip("Varsayılan ./kayitlar klasörüne geri döner.")
        klasor_row.addWidget(self.klasor_edit, 1)
        klasor_row.addWidget(self.klasor_sec_btn)
        klasor_row.addWidget(self.klasor_ac_btn)
        klasor_row.addWidget(self.klasor_sifirla_btn)
        grid.addLayout(klasor_row, 2, 1)

        grid.addWidget(QLabel("Görüntü Kalitesi:"), 3, 0)
        self.kalite_combo = _KaydirmasizComboBox()
        for etiket, deger in KALITE_SECENEKLERI:
            self.kalite_combo.addItem(etiket, deger)
        self._combo_sec(self.kalite_combo, self.ayar.kalite)
        grid.addWidget(self.kalite_combo, 3, 1)

        grid.addWidget(QLabel("Kodek:"), 4, 0)
        self.kodek_combo = _KaydirmasizComboBox()
        for etiket, deger in KODEK_SECENEKLERI:
            self.kodek_combo.addItem(etiket, deger)
        self._combo_sec(self.kodek_combo, self.ayar.kodek)
        grid.addWidget(self.kodek_combo, 4, 1)

        grid.addWidget(QLabel("Kare Hızı (FPS):"), 5, 0)
        self.fps_combo = _KaydirmasizComboBox()
        for fps in FPS_SECENEKLERI:
            self.fps_combo.addItem(f"{fps} FPS", fps)
        self._combo_sec(self.fps_combo, self.ayar.fps)
        grid.addWidget(self.fps_combo, 5, 1)

        grid.addWidget(QLabel("Çözünürlük:"), 6, 0)
        self.coz_combo = _KaydirmasizComboBox()
        for etiket, deger in COZUNURLUK_SECENEKLERI:
            self.coz_combo.addItem(etiket, deger)
        self._combo_sec(self.coz_combo, self.ayar.cozunurluk)
        grid.addWidget(self.coz_combo, 6, 1)

        grid.addWidget(QLabel("Ses Kalitesi:"), 7, 0)
        self.bitrate_combo = _KaydirmasizComboBox()
        for br in SES_BITRATE_SECENEKLERI:
            self.bitrate_combo.addItem(f"{br} kbps AAC", br)
        self._combo_sec(self.bitrate_combo, self.ayar.ses_bitrate)
        grid.addWidget(self.bitrate_combo, 7, 1)

        grid.addWidget(QLabel("Film Bitince Durdur:"), 8, 0)
        self.sessizlik_combo = _KaydirmasizComboBox()
        for etiket, sn_deger in SESSIZLIK_SECENEKLERI:
            self.sessizlik_combo.addItem(etiket, sn_deger)
        self._combo_sec(self.sessizlik_combo, self.ayar.sessizlik_oto_durdur_sn)
        grid.addWidget(self.sessizlik_combo, 8, 1)

        grid.addWidget(QLabel("Kayıt Sayacı:"), 9, 0)
        self.sure_alani = _SureGirisAlani()
        baslangic_sn = self.ayar.hedef_saniye or sure_metni_coz(self.ayar.sure_metni)
        self.sure_alani.deger_ata(baslangic_sn, bildirim=False)
        grid.addWidget(self.sure_alani, 9, 1)

        self.sure_ozet_lbl = QLabel("")
        self.sure_ozet_lbl.setWordWrap(True)
        self.sure_ozet_lbl.setStyleSheet("color: #7fb3ff; font-size: 11px;")
        grid.addWidget(self.sure_ozet_lbl, 10, 0, 1, 2)
        self._sure_etiket_guncelle()

        self.fare_cb = QCheckBox("Fare imlecini kaydet")
        self.fare_cb.setChecked(self.ayar.fareyi_kaydet)
        grid.addWidget(self.fare_cb, 11, 0, 1, 2)

        self.onizleme_cb = QCheckBox("Canlı ekran önizlemesini göster")
        self.onizleme_cb.setChecked(self.ayar.onizleme)
        grid.addWidget(self.onizleme_cb, 12, 0, 1, 2)

        sol.addWidget(ayar_grp)

        # 3) Zamanlı Kayıt (Planlayıcı)
        plan_grp = QGroupBox("📅 Zamanlı Kayıt (Planlayıcı - Maç / Canlı Yayın)")
        pl = QVBoxLayout(plan_grp)
        pl.setSpacing(8)

        plan_ust = QHBoxLayout()
        plan_ust.addWidget(QLabel("Başlama Saati:"))
        self.plan_saat_edit = QTimeEdit()
        self.plan_saat_edit.setDisplayFormat("HH:mm")
        varsayilan_zaman = datetime.now() + timedelta(minutes=10)
        self.plan_saat_edit.setTime(QTime(varsayilan_zaman.hour, varsayilan_zaman.minute))
        self.plan_saat_edit.setMinimumWidth(82)
        plan_ust.addWidget(self.plan_saat_edit)
        plan_ust.addStretch()
        pl.addLayout(plan_ust)

        plan_sure_row = QHBoxLayout()
        plan_sure_row.addWidget(QLabel("Kayıt Süresi:"))
        self.plan_sure_alani = _SureGirisAlani()
        self.plan_sure_alani.deger_ata(2 * 3600, bildirim=False)  # Varsayılan 2 saat
        plan_sure_row.addWidget(self.plan_sure_alani)
        pl.addLayout(plan_sure_row)

        self.plan_url_edit = QLineEdit()
        self.plan_url_edit.setPlaceholderText("Saat gelince açılacak link (boşsa mevcut Dummy ekranı kaydeder)...")
        self.plan_url_edit.setClearButtonEnabled(True)
        pl.addWidget(self.plan_url_edit)

        self.plan_oto_tikla_cb = QCheckBox("Link açıldıktan 7 sn sonra ekran ortasına tıklayıp yayını başlat")
        self.plan_oto_tikla_cb.setChecked(True)
        pl.addWidget(self.plan_oto_tikla_cb)

        self.plan_btn = QPushButton("⏰ Planlı Kaydı Kur")
        pl.addWidget(self.plan_btn)

        self.plan_durum_lbl = QLabel("Plan kurulu değil. (Örn: 22:00 seçip 002:00:00 süreyle 2 saatlik maç/yayın kurun)")
        self.plan_durum_lbl.setWordWrap(True)
        self.plan_durum_lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
        pl.addWidget(self.plan_durum_lbl)

        sol.addWidget(plan_grp)
        sol.addStretch()
        sol_scroll.setWidget(sol_icerik)
        ana.addWidget(sol_scroll)

        # --- Sağ kolon (etkileşimli önizleme + kontrol + istatistikler)
        sag = QVBoxLayout()
        sag.setSpacing(12)

        oniz_grp = QGroupBox("Canlı Ekran Önizlemesi ve Fare Müdahalesi")
        oniz_l = QVBoxLayout(oniz_grp)
        oniz_l.setSpacing(8)

        self.onizleme_etiket = _EtkilesimliOnizleme()
        oniz_l.addWidget(self.onizleme_etiket, 1)

        uzak_row = QHBoxLayout()
        uzak_row.setSpacing(6)
        self.uzak_oynat_btn = QPushButton("⏯ Oynat/Duraklat")
        self.uzak_oynat_btn.setToolTip("Dummy ekrandaki pencereye Boşluk (Space) tuşu gönderir.")
        self.uzak_video_tam_btn = QPushButton("⛶ Video Tam Ekran (F)")
        self.uzak_video_tam_btn.setToolTip("YouTube / film oynatıcısını tam ekran yapmak için 'F' tuşu gönderir.")
        self.uzak_tarayici_tam_btn = QPushButton("🖥️ Tarayıcı Tam Ekran (F11)")
        self.uzak_tarayici_tam_btn.setToolTip("Tarayıcı sekme ve görev çubuğunu gizlemek için 'F11' tuşu gönderir.")
        self.uzak_uyandir_btn = QPushButton("👋 Çubuğu Göster")
        self.uzak_uyandir_btn.setToolTip("Video alt kontrol çubuğunu görünür yapmak için fareyi Dummy ekranda gezdirir.")
        self.kayitta_mudahale_cb = QCheckBox("Kayıtta önizleme ve fare açık")
        self.kayitta_mudahale_cb.setChecked(True)
        self.kayitta_mudahale_cb.setToolTip(
            "Kayıt sürerken de önizleme üzerinden videoyu durdurup başlatmanıza ve tam ekran yapmanıza izin verir."
        )

        uzak_row.addWidget(self.uzak_oynat_btn)
        uzak_row.addWidget(self.uzak_video_tam_btn)
        uzak_row.addWidget(self.uzak_tarayici_tam_btn)
        uzak_row.addWidget(self.uzak_uyandir_btn)
        uzak_row.addStretch()
        uzak_row.addWidget(self.kayitta_mudahale_cb)
        oniz_l.addLayout(uzak_row)

        sag.addWidget(oniz_grp, 1)

        kontrol_grp = QGroupBox("Kayıt Kontrolü ve Canlı Durum")
        kl2 = QVBoxLayout(kontrol_grp)
        kl2.setSpacing(10)

        self.kayit_btn = QPushButton("⏺  Kaydı Başlat")
        self.kayit_btn.setObjectName("kayitBtn")
        self.kayit_btn.setProperty("durum", "hazir")
        self.kayit_btn.setMinimumHeight(48)
        kl2.addWidget(self.kayit_btn)

        self.durum_etiket = QLabel("Kayıt için hazır.")
        self.durum_etiket.setStyleSheet("color: #9fb0c7; font-weight: 600;")
        kl2.addWidget(self.durum_etiket)

        istat_grid = QGridLayout()
        istat_grid.setSpacing(6)
        self.lbl_sure = self._istat_kutu(istat_grid, 0, 0, "Geçen Süre", "00:00")
        self.lbl_boyut = self._istat_kutu(istat_grid, 0, 1, "Dosya Boyutu", "0.0 MB")
        self.lbl_tahmin = self._istat_kutu(istat_grid, 0, 2, "Tahmini Saatlik", "-")
        self.lbl_fps = self._istat_kutu(istat_grid, 1, 0, "Kodlama FPS", "-")
        self.lbl_yontem = self._istat_kutu(istat_grid, 1, 1, "Motor", "Intel QSV")
        self.lbl_disk = self._istat_kutu(istat_grid, 1, 2, "Boş Disk Alanı", "-")
        kl2.addLayout(istat_grid)

        sag.addWidget(kontrol_grp)
        ana.addLayout(sag, 1)
        return kok

    def _istat_kutu(self, grid: QGridLayout, r: int, c: int, baslik: str, deger: str) -> QLabel:
        kutu = QFrame()
        kutu.setStyleSheet("background-color: #0f141c; border: 1px solid #232d3d; border-radius: 6px; padding: 6px;")
        vl = QVBoxLayout(kutu)
        vl.setContentsMargins(8, 6, 8, 6)
        vl.setSpacing(2)
        b = QLabel(baslik)
        b.setStyleSheet("color: #7c8ea6; font-size: 11px; border: none;")
        d = QLabel(deger)
        d.setStyleSheet("color: #f1f5f9; font-size: 14px; font-weight: 700; border: none;")
        vl.addWidget(b)
        vl.addWidget(d)
        grid.addWidget(kutu, r, c)
        return d

    def _arsiv_sekmesi_olustur(self) -> QWidget:
        kok = QWidget()
        ana = QHBoxLayout(kok)
        ana.setContentsMargins(12, 12, 12, 12)

        bolucu = QSplitter(Qt.Orientation.Horizontal)

        # --- Sol liste
        sol = QWidget()
        sol_l = QVBoxLayout(sol)
        sol_l.setContentsMargins(0, 0, 6, 0)
        sol_l.setSpacing(8)

        liste_ust = QHBoxLayout()
        self.arsiv_baslik = QLabel("Kayıtlar")
        self.arsiv_baslik.setStyleSheet("font-size: 15px; font-weight: 700;")
        liste_ust.addWidget(self.arsiv_baslik)
        liste_ust.addStretch()
        self.arsiv_klasor_btn = QPushButton("📁 Klasör Seç")
        self.arsiv_klasor_btn.setToolTip("Kayıt klasörünü (ör. harici disk / D: sürücüsü) değiştirir.")
        liste_ust.addWidget(self.arsiv_klasor_btn)
        self.arsiv_yenile_btn = QPushButton("🔄 Yenile")
        liste_ust.addWidget(self.arsiv_yenile_btn)
        sol_l.addLayout(liste_ust)

        self.kayit_listesi = QListWidget()
        self.kayit_listesi.setIconSize(QSize(128, 72))
        self.kayit_listesi.setMinimumWidth(330)
        sol_l.addWidget(self.kayit_listesi, 1)

        bolucu.addWidget(sol)

        # --- Sağ oynatıcı
        sag = QWidget()
        sag_l = QVBoxLayout(sag)
        sag_l.setContentsMargins(6, 0, 0, 0)
        sag_l.setSpacing(8)

        self.oynat_baslik = QLabel("İzlemek için soldan bir kayıt seçin")
        self.oynat_baslik.setStyleSheet("font-size: 15px; font-weight: 700; color: #dbeafe;")
        sag_l.addWidget(self.oynat_baslik)

        self.video_widget = _VideoEkrani()
        self.video_widget.setMinimumSize(520, 320)
        self.video_widget.setStyleSheet("background-color: #05070a; border-radius: 6px;")
        sag_l.addWidget(self.video_widget, 1)

        self.oynatici = QMediaPlayer(self)
        self.ses_cikisi = QAudioOutput(self._ana_qt_hoparloru_bul(), self)
        self.ses_cikisi.setVolume(1.0)
        self.oynatici.setAudioOutput(self.ses_cikisi)
        self.oynatici.setVideoOutput(self.video_widget)

        # Zaman çubuğu
        zaman_row = QHBoxLayout()
        self.zaman_slider = QSlider(Qt.Orientation.Horizontal)
        self.zaman_slider.setRange(0, 0)
        self.zaman_etiket = QLabel("00:00 / 00:00")
        self.zaman_etiket.setMinimumWidth(110)
        self.zaman_etiket.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        zaman_row.addWidget(self.zaman_slider, 1)
        zaman_row.addWidget(self.zaman_etiket)
        sag_l.addLayout(zaman_row)

        # Oynatıcı kontrolleri
        kont_row = QHBoxLayout()
        self.oynat_btn = QPushButton("▶ Oynat")
        self.geri10_btn = QPushButton("⏪ -10 sn")
        self.ileri10_btn = QPushButton("+10 sn ⏩")

        kont_row.addWidget(self.oynat_btn)
        kont_row.addWidget(self.geri10_btn)
        kont_row.addWidget(self.ileri10_btn)
        kont_row.addSpacing(12)

        kont_row.addWidget(QLabel("Hız:"))
        self.hiz_combo = _KaydirmasizComboBox()
        for h in (0.75, 1.0, 1.25, 1.5, 2.0):
            self.hiz_combo.addItem(f"{h:.2f}x".rstrip("0").rstrip(".") + "x", h)
        self._combo_sec(self.hiz_combo, 1.0)
        kont_row.addWidget(self.hiz_combo)

        kont_row.addSpacing(12)
        kont_row.addWidget(QLabel("🔊"))
        self.ses_slider = QSlider(Qt.Orientation.Horizontal)
        self.ses_slider.setRange(0, 100)
        self.ses_slider.setValue(100)
        self.ses_slider.setMaximumWidth(110)
        kont_row.addWidget(self.ses_slider)

        kont_row.addStretch()
        self.tam_ekran_btn = QPushButton("⛶ Tam Ekran")
        self.tam_ekran_btn.setToolTip("Çift tıklayarak veya F / Esc ile tam ekrandan çıkabilirsiniz.")
        kont_row.addWidget(self.tam_ekran_btn)
        sag_l.addLayout(kont_row)

        # Dosya yönetim çubuğu
        yon_row = QHBoxLayout()
        self.adlandir_btn = QPushButton("✏️ Başlığı Değiştir")
        self.klasorde_btn = QPushButton("📁 Klasörde Göster")
        self.harici_btn = QPushButton("🎬 Harici Oynatıcıda Aç")
        self.sil_btn = QPushButton("🗑️ Sil")
        self.sil_btn.setObjectName("silBtn")

        yon_row.addWidget(self.adlandir_btn)
        yon_row.addWidget(self.klasorde_btn)
        yon_row.addWidget(self.harici_btn)
        yon_row.addStretch()
        yon_row.addWidget(self.sil_btn)
        sag_l.addLayout(yon_row)

        self._oynatici_butonlari_durum(False)

        bolucu.addWidget(sag)
        bolucu.setStretchFactor(0, 1)
        bolucu.setStretchFactor(1, 2)
        ana.addWidget(bolucu)
        return kok

    # ================================================================== sinyaller
    def _baglantilari_kur(self) -> None:
        self.yenile_btn.clicked.connect(self._cihazlari_yenile)
        self.ekran_combo.currentIndexChanged.connect(self._ekran_degisti)
        self.ses_combo.currentIndexChanged.connect(self._ses_cihazi_degisti)
        self.link_ac_btn.clicked.connect(self._dummyde_ayri_tarayici_ac)
        self.film_url_edit.returnPressed.connect(self._dummyde_ayri_tarayici_ac)
        self.dummy_gonder_btn.clicked.connect(self._pencereyi_dummye_gonder)
        self.ana_ekrana_al_btn.clicked.connect(self._pencereyi_ana_ekrana_al)
        self.ses_yonlendir_btn.clicked.connect(self._secili_sesi_dummye_al)
        self.oto_yonlendir_cb.toggled.connect(self._oto_yonlendir_degisti)
        self.dinle_cb.toggled.connect(self._dinle_degisti)
        self.ses_onar_btn.clicked.connect(self._bilgisayar_sesini_onar)
        self.win_ses_btn.clicked.connect(self._win_ses_ac)

        for cb in (
            self.kalite_combo,
            self.kodek_combo,
            self.fps_combo,
            self.coz_combo,
            self.bitrate_combo,
            self.sessizlik_combo,
        ):
            cb.currentIndexChanged.connect(self._ayar_degisti)
        self.sure_alani.degisti.connect(self._ayar_degisti)
        self.fare_cb.toggled.connect(self._ayar_degisti)
        self.oto_baslik_cb.toggled.connect(self._ayar_degisti)
        self.onizleme_cb.toggled.connect(self._onizleme_ayar_degisti)
        self.kayitta_mudahale_cb.toggled.connect(lambda _v: self._onizleme_durum_guncelle())

        self.klasor_sec_btn.clicked.connect(self._kayit_klasoru_sec)
        self.arsiv_klasor_btn.clicked.connect(self._kayit_klasoru_sec)
        self.klasor_ac_btn.clicked.connect(self._aktif_klasoru_ac)
        self.klasor_sifirla_btn.clicked.connect(self._kayit_klasoru_sifirla)
        self.plan_btn.clicked.connect(self._plan_dugmesi)

        self.onizleme_etiket.uzerinde_degisti.connect(self._onizleme.hiz_ayarla)
        self.uzak_oynat_btn.clicked.connect(lambda: self._dummy_tus_gonder(VK_SPACE))
        self.uzak_video_tam_btn.clicked.connect(lambda: self._dummy_tus_gonder(VK_F))
        self.uzak_tarayici_tam_btn.clicked.connect(lambda: self._dummy_tus_gonder(VK_F11))
        self.uzak_uyandir_btn.clicked.connect(self._dummy_cubugu_goster)

        self.kayit_btn.clicked.connect(self._kayit_dugmesi)
        self.kaydedici.durum_degisti.connect(self._durum_degisti)
        self.kaydedici.istatistik.connect(self._istatistik_guncelle)
        self.kaydedici.kayit_bitti.connect(self._kayit_bitti)

        self._kutuphane_hazir.connect(self._listeyi_doldur)
        self.arsiv_yenile_btn.clicked.connect(self._arşivi_yenile_arkaplan)
        self.kayit_listesi.currentRowChanged.connect(self._oge_secildi)

        self.oynat_btn.clicked.connect(self._oynat_duraklat)
        self.geri10_btn.clicked.connect(lambda: self._sar(-10_000))
        self.ileri10_btn.clicked.connect(lambda: self._sar(10_000))
        self.hiz_combo.currentIndexChanged.connect(
            lambda: self.oynatici.setPlaybackRate(float(self.hiz_combo.currentData()))
        )
        self.ses_slider.valueChanged.connect(lambda v: self.ses_cikisi.setVolume(v / 100.0))
        self.tam_ekran_btn.clicked.connect(self._tam_ekran_ac)
        self.video_widget.oynat_duraklat_istendi.connect(self._oynat_duraklat)

        self.zaman_slider.sliderPressed.connect(lambda: setattr(self, "_surukleniyor", True))
        self.zaman_slider.sliderReleased.connect(self._slider_birakildi)
        self.zaman_slider.sliderMoved.connect(self._slider_suruklendi)

        self.oynatici.positionChanged.connect(self._pozisyon_degisti)
        self.oynatici.durationChanged.connect(self._sure_degisti)
        self.oynatici.playbackStateChanged.connect(self._oynatici_durumu)
        self.oynatici.errorOccurred.connect(self._oynatici_hatasi)

        self.adlandir_btn.clicked.connect(self._baslik_degistir)
        self.klasorde_btn.clicked.connect(self._klasorde_goster)
        self.harici_btn.clicked.connect(self._harici_oynat)
        self.sil_btn.clicked.connect(self._secili_sil)

        QShortcut(QKeySequence("Space"), self.kayit_listesi, self._oynat_duraklat)

    # ================================================================== cihaz ve ayar yönetimi
    def _combo_sec(self, combo: QComboBox, deger) -> None:
        for i in range(combo.count()):
            if combo.itemData(i) == deger:
                combo.setCurrentIndex(i)
                return

    def _secili_ekran(self) -> Ekran | None:
        idx = self.ekran_combo.currentData()
        if idx is not None and 0 <= idx < len(self._ekranlar):
            return self._ekranlar[idx]
        return None

    def _secili_ses(self) -> SesCihazi | None:
        idx = self.ses_combo.currentData()
        if idx is not None and 0 <= idx < len(self._ses_cihazlari):
            return self._ses_cihazlari[idx]
        return None

    @staticmethod
    def _ana_qt_hoparloru_bul():
        cikislar = QMediaDevices.audioOutputs()
        for d in cikislar:
            ad = d.description()
            if cihaz_hoparlor_mu(ad) and not cihaz_dummy_mi(ad):
                return d
        for d in cikislar:
            if not cihaz_dummy_mi(d.description()):
                return d
        return QMediaDevices.defaultAudioOutput()

    def _cihazlari_yenile(self) -> None:
        ana_hoparloru_varsayilan_yap()
        self._ayar_yukleniyor = True
        try:
            self._ekranlar = ekranlari_listele()
            self.ekran_combo.clear()
            for i, e in enumerate(self._ekranlar):
                self.ekran_combo.addItem(e.etiket, i)
            dummy_ekran = dummy_ekrani_bul(self._ekranlar, self.ayar.ekran_cihaz_adi)
            if dummy_ekran:
                self._combo_sec(self.ekran_combo, self._ekranlar.index(dummy_ekran))
            tek_ekran = len([e for e in self._ekranlar if not e.birincil]) == 0
            self.ekran_uyari.setVisible(tek_ekran)

            self._ses_cihazlari = ses_cihazlarini_listele()
            self.ses_combo.clear()
            for i, c in enumerate(self._ses_cihazlari):
                self.ses_combo.addItem(c.etiket, i)
            ekran_adi = dummy_ekran.ad if dummy_ekran else ""
            dummy_ses = dummy_ses_cihazini_bul(self._ses_cihazlari, self.ayar.ses_cihaz_adi, ekran_adi)
            if dummy_ses:
                self._combo_sec(self.ses_combo, self._ses_cihazlari.index(dummy_ses))
            elif self._ses_cihazlari:
                self.ses_combo.setCurrentIndex(0)
        finally:
            self._ayar_yukleniyor = False

        self._ses_baslat_secili()
        self._pencereleri_yenile()
        self._onizleme_durum_guncelle()

    def _pencereleri_yenile(self) -> None:
        if hasattr(self, "pencere_combo") and self.pencere_combo.view().isVisible():
            return
        secili_hwnd = self.pencere_combo.currentData()
        self._pencereler = acik_pencereleri_listele(self._ekranlar)
        self.pencere_combo.blockSignals(True)
        try:
            self.pencere_combo.clear()
            if not self._pencereler:
                self.pencere_combo.addItem("Açık uygulama penceresi bulunamadı", None)
            else:
                for p in self._pencereler:
                    self.pencere_combo.addItem(p.etiket, p.hwnd)
                if secili_hwnd is not None:
                    self._combo_sec(self.pencere_combo, secili_hwnd)
        finally:
            self.pencere_combo.blockSignals(False)

    def _secili_pencere(self) -> AcikPencere | None:
        hwnd = self.pencere_combo.currentData()
        if hwnd is None:
            return None
        for p in self._pencereler:
            if p.hwnd == hwnd:
                return p
        return None

    def _pencereyi_dummye_gonder(self) -> None:
        p = self._secili_pencere()
        ekran = self._secili_ekran()
        if p is None or ekran is None:
            QMessageBox.information(self, "Pencere Seçilmedi", "Önce listeden bir pencere seçin.")
            return

        exe_kucuk = p.exe.lower()
        ana_ekranda_ayni_exe = any(
            diger.hwnd != p.hwnd
            and diger.exe.lower() == exe_kucuk
            and diger.ekran_cihaz_adi != ekran.cihaz_adi
            for diger in self._pencereler
        )
        if ana_ekranda_ayni_exe and exe_kucuk not in self._ortak_onayli_exeler:
            cevap = QMessageBox.question(
                self,
                "Aynı Tarayıcı Ana Ekranda da Açık",
                f"Ana ekranınızda başka bir {p.exe} penceresi daha açık.\n\n"
                f"Windows sesi uygulama bazlı ayırdığı için {p.exe} sesini Dummy'ye yönlendirirsek "
                f"ana ekrandaki diğer {p.exe} sekmelerinin sesi de kayda girer.\n\n"
                "• Önerilen: 'Hayır'a basıp film linkini üstteki kutuya yapıştırarak '🚀 Dummy'de Aç' "
                "(farklı tarayıcı) ile açın; sesler %100 ayrılır.\n"
                f"• Yine de tüm {p.exe} sesleriyle birlikte Dummy'ye gönderilsin mi?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if cevap != QMessageBox.StandardButton.Yes:
                self.film_url_edit.setFocus()
                return
            self._ortak_onayli_exeler.add(exe_kucuk)

        self._gecici_yonlendirme[exe_kucuk] = time.time() + 6.0

        def _tasi():
            if pencereyi_ekrana_tasi(p.hwnd, ekran, tam_ekran=True):
                QTimer.singleShot(0, self._pencereleri_yenile)
                QTimer.singleShot(0, self._ses_yonlendir_calistir)

        threading.Thread(target=_tasi, daemon=True, name="pencere-tasi").start()
        self.statusBar().showMessage(f"{p.exe} Dummy ekrana tam ekran olarak gönderildi.", 4000)

    def _pencereyi_ana_ekrana_al(self) -> None:
        p = self._secili_pencere()
        ana = next((e for e in self._ekranlar if e.birincil), None)
        if p is None or ana is None:
            return
        self._sadece_ses_exeler.discard(p.exe.lower())
        self._ortak_onayli_exeler.discard(p.exe.lower())
        self._gecici_yonlendirme.pop(p.exe.lower(), None)

        def _geri():
            if pencereyi_ekrana_tasi(p.hwnd, ana, tam_ekran=False):
                QTimer.singleShot(0, self._pencereleri_yenile)
                QTimer.singleShot(0, self._ses_yonlendir_calistir)

        threading.Thread(target=_geri, daemon=True, name="pencere-geri").start()
        self.statusBar().showMessage(f"{p.exe} ana ekrana ve ana hoparlöre geri alındı.", 4000)

    @staticmethod
    def _tarayici_yollari() -> list[tuple[str, str]]:
        adaylar = [
            ("msedge.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            ("msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
            ("chrome.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            ("chrome.exe", os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")),
            ("brave.exe", r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"),
            ("firefox.exe", r"C:\Program Files\Mozilla Firefox\firefox.exe"),
        ]
        bulunan: list[tuple[str, str]] = []
        gorulen: set[str] = set()
        for exe, yol in adaylar:
            if exe not in gorulen and os.path.isfile(yol):
                gorulen.add(exe)
                bulunan.append((exe, yol))
        return bulunan

    @staticmethod
    def _tarayici_profil_hazirla(profil_klasoru: Path) -> None:
        """İlk açılış karşılama ekranlarını (First Run) engellemek için profil işaretlerini hazırlar."""
        try:
            import json
            default_dir = profil_klasoru / "Default"
            default_dir.mkdir(parents=True, exist_ok=True)
            first_run = profil_klasoru / "First Run"
            if not first_run.exists():
                first_run.write_text("", encoding="utf-8")
            prefs_file = default_dir / "Preferences"
            if not prefs_file.exists():
                prefs = {
                    "browser": {"has_seen_welcome_page": True, "check_default_browser": False},
                    "fre": {"has_user_seen_fre": True},
                    "distribution": {"skip_first_run_ui": True, "import_bookmarks": False},
                }
                prefs_file.write_text(json.dumps(prefs), encoding="utf-8")
        except Exception as e:
            logging.debug("Tarayıcı profili hazırlanamadı: %s", e)

    def _dummyde_ayri_tarayici_ac(self) -> None:
        ekran = self._secili_ekran()
        if ekran is None:
            QMessageBox.warning(self, "Ekran Yok", "Hedef ekran bulunamadı.")
            return
        tarayicilar = self._tarayici_yollari()
        if not tarayicilar:
            QMessageBox.warning(self, "Tarayıcı Bulunamadı", "Sistemde Edge veya Chrome bulunamadı.")
            return

        girilen = self.film_url_edit.text().strip()
        if not girilen:
            pano = (QApplication.clipboard().text() or "").strip()
            if pano.startswith(("http://", "https://", "www.")):
                girilen = pano
                self.film_url_edit.setText(girilen)

        hedef_url = girilen or "https://www.google.com"
        if "://" not in hedef_url:
            hedef_url = "https://" + hedef_url

        self._pencereleri_yenile()
        ana_ekran_exeler = {
            p.exe.lower() for p in self._pencereler
            if p.ekran_cihaz_adi != ekran.cihaz_adi
        }
        secilen_exe, secilen_yol = tarayicilar[0]
        for exe, yol in tarayicilar:
            if exe.lower() not in ana_ekran_exeler:
                secilen_exe, secilen_yol = exe, yol
                break

        mevcut_hwndler = {p.hwnd for p in self._pencereler}
        profil_dizini = config.TARAYICI_PROFIL_DIZINI / secilen_exe.replace(".exe", "")
        self._tarayici_profil_hazirla(profil_dizini)

        komut = [secilen_yol, "--new-window"]
        if secilen_exe.lower() in ("msedge.exe", "chrome.exe", "brave.exe"):
            komut.extend([
                f"--user-data-dir={profil_dizini}",
                "--no-first-run",
                "--no-default-browser-check",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-features=msEdgeWelcomePage,msFre,msSidebar,msHubApps,EdgeCollections",
                f"--window-position={ekran.x},{ekran.y}",
                f"--window-size={ekran.genislik},{ekran.yukseklik}",
            ])
        komut.append(hedef_url)

        logging.info("Dummy ekranda ayrı tarayıcı açılıyor: %s -> %s", secilen_exe, hedef_url)
        try:
            subprocess.Popen(komut)
        except Exception as e:
            logging.error("Tarayıcı açılamadı: %s", e)
            QMessageBox.warning(self, "Tarayıcı Açılamadı", str(e))
            return

        self._gecici_yonlendirme[secilen_exe.lower()] = time.time() + 12.0

        def _bekle_ve_tasi():
            bitis = time.time() + 8.0
            yeni_hwnd = None
            while time.time() < bitis:
                time.sleep(0.30)
                guncel = acik_pencereleri_listele(self._ekranlar)
                for p in guncel:
                    if p.hwnd not in mevcut_hwndler and p.exe.lower() == secilen_exe.lower():
                        yeni_hwnd = p.hwnd
                        break
                if yeni_hwnd:
                    break
            if yeni_hwnd is None:
                # Zaten Dummy'de açık olan aynı izole tarayıcı penceresinde sekme açıldıysa onu kullan
                for p in acik_pencereleri_listele(self._ekranlar):
                    if p.exe.lower() == secilen_exe.lower() and p.ekran_cihaz_adi == ekran.cihaz_adi:
                        yeni_hwnd = p.hwnd
                        break
            if yeni_hwnd:
                pencereyi_ekrana_tasi(yeni_hwnd, ekran, tam_ekran=True)
            QTimer.singleShot(0, self._pencereleri_yenile)
            QTimer.singleShot(0, self._ses_yonlendir_calistir)

        threading.Thread(target=_bekle_ve_tasi, daemon=True, name="ayri-tarayici").start()
        self.statusBar().showMessage(
            f"{secilen_exe} ile film Dummy ekranda açılıyor; ana bilgisayar hoparlörünüz tamamen serbest.", 6000
        )

    def _dummy_hedef_hwnd(self) -> int | None:
        ekran = self._secili_ekran()
        if ekran is not None:
            ust = ekrandaki_ust_pencereyi_bul(ekran)
            if ust:
                return ust
        p = self._secili_pencere()
        return p.hwnd if p else None

    def _dummy_tus_gonder(self, vk_code: int) -> None:
        def _is():
            hwnd = self._dummy_hedef_hwnd()
            if hwnd:
                tus_gonder(hwnd, vk_code)
        threading.Thread(target=_is, daemon=True, name="uzak-tus").start()

    def _dummy_cubugu_goster(self) -> None:
        ekran = self._secili_ekran()
        if ekran is None:
            return
        cx = ekran.x + ekran.genislik // 2
        cy = ekran.y + int(ekran.yukseklik * 0.75)
        threading.Thread(target=uzak_fare_uyandir, args=(cx, cy), daemon=True, name="uzak-uyandir").start()

    def _secili_sesi_dummye_al(self) -> None:
        p = self._secili_pencere()
        if p is None:
            QMessageBox.information(self, "Uygulama Seçilmedi", "Önce listeden bir uygulama penceresi seçin.")
            return
        exe = p.exe.lower()
        if exe in self._sadece_ses_exeler:
            self._sadece_ses_exeler.discard(exe)
            self._ses_yonlendir_calistir()
            self.statusBar().showMessage(f"{p.exe} sesi ana hoparlöre geri döndürüldü.", 4000)
        else:
            self._sadece_ses_exeler.add(exe)
            self._ses_yonlendir_calistir()
            self.statusBar().showMessage(f"{p.exe} sesi Dummy'ye yönlendiriliyor.", 4000)

    def _bilgisayar_sesini_onar(self) -> None:
        self._sadece_ses_exeler.clear()
        self._ortak_onayli_exeler.clear()
        self._gecici_yonlendirme.clear()

        def _onar():
            hoparlor_adi = ana_hoparloru_varsayilan_yap(zorla=True, ses_kontrol=True)
            self.yonlendirici.geri_al(ek_exeler=set(_MEDYA_EXELER))
            ad_goster = hoparlor_adi or "Ana Hoparlör"
            self._yonlendirme_hazir.emit(
                f"✅ Bilgisayar sesi onarıldı: Varsayılan çıkış '{ad_goster}' yapıldı ve tüm uygulamalar "
                "ana hoparlöre döndürüldü."
            )

        threading.Thread(target=_onar, daemon=True, name="ses-onar").start()
        hedef_cikis = self._ana_qt_hoparloru_bul()
        if hedef_cikis != self.ses_cikisi.device():
            self.ses_cikisi.setDevice(hedef_cikis)
        self.statusBar().showMessage("Bilgisayar sesi ana hoparlöre geri döndürüldü.", 5000)

    def _oto_yonlendir_degisti(self, aktif: bool) -> None:
        if not self._ayar_yukleniyor:
            self.ayar.otomatik_ses_yonlendir = aktif
            self.ayar.kaydet()
        self.ses.izole_ayarla(aktif)
        if not aktif:
            self._sadece_ses_exeler.clear()
            self._ortak_onayli_exeler.clear()
            self._gecici_yonlendirme.clear()
            self.yonlendirici.geri_al()
            self.yonlendirme_bilgi.setText(
                "💡 Otomatik ses yönlendirme kapalı. Bilgisayarınızdaki tüm sesler ana hoparlörden çalar."
            )
        else:
            self._ses_yonlendir_calistir()

    def _periyodik_pencere_ve_ses(self) -> None:
        simdi = time.time()
        if simdi - self._son_hoparlor_kontrol > 4.5:
            self._son_hoparlor_kontrol = simdi
            threading.Thread(target=ana_hoparloru_varsayilan_yap, daemon=True, name="hoparlor-koru").start()
        self._pencereleri_yenile()
        self._ses_yonlendir_calistir()

    def _ses_yonlendir_calistir(self) -> None:
        cihaz = self._secili_ses()
        if cihaz and (cihaz_dummy_mi(cihaz.ad) or (not cihaz.varsayilan and not cihaz_hoparlor_mu(cihaz.ad))):
            hedef_cihaz = cihaz
        else:
            hedef_cihaz = dummy_ses_cihazini_bul(self._ses_cihazlari)
        ekran = self._secili_ekran()
        if hedef_cihaz is None:
            self.yonlendirme_bilgi.setText("🔊 Şu an yalnızca ana hoparlör ses çıkışı bulunuyor.")
            return
        if not self.oto_yonlendir_cb.isChecked():
            return

        simdi = time.time()
        suresi_dolan = [k for k, bitis in self._gecici_yonlendirme.items() if bitis < simdi]
        for k in suresi_dolan:
            self._gecici_yonlendirme.pop(k, None)

        hedef_exeler = set(self._sadece_ses_exeler) | set(self._gecici_yonlendirme.keys())
        dummy_exeler: set[str] = set()
        ana_ekrandaki_exeler: set[str] = set()
        if ekran is not None and not ekran.birincil:
            for p in self._pencereler:
                if p.ekran_cihaz_adi == ekran.cihaz_adi:
                    dummy_exeler.add(p.exe.lower())
                else:
                    ana_ekrandaki_exeler.add(p.exe.lower())

        engellenen_ortaklar: list[str] = []
        for exe in sorted(dummy_exeler):
            if exe in ana_ekrandaki_exeler and exe not in self._ortak_onayli_exeler and exe not in self._sadece_ses_exeler:
                engellenen_ortaklar.append(exe)
            else:
                hedef_exeler.add(exe)

        ortak_exeler = sorted(hedef_exeler & ana_ekrandaki_exeler)
        cihaz_adi = hedef_cihaz.ad
        kaynak = self.ses.aktif_kaynak

        def is_yap():
            yonlendirilen = self.yonlendirici.yonlendir(hedef_exeler, cihaz_adi)
            kisa = cihaz_adi.split(" (")[0]
            if engellenen_ortaklar and not yonlendirilen:
                mesaj = (
                    f"⚠️ {', '.join(engellenen_ortaklar)} hem Ana Ekranda hem Dummy'de açık! Bilgisayar seslerinizin "
                    "kayda karışmaması için otomatik yönlendirilmedi. Filmi üstteki '🚀 Dummy'de Aç' kutusuyla açın "
                    "(farklı tarayıcıda %100 izole açılır)."
                )
            elif yonlendirilen and ortak_exeler:
                mesaj = (
                    f"⚠️ {', '.join(ortak_exeler)} hem Dummy'de hem Ana Ekranda açık; tüm sekmelerinin sesi {kisa} "
                    "kaydına girer. Sesleri tamamen ayırmak için filmi üstteki '🚀 Dummy'de Aç' ile açın."
                )
            elif yonlendirilen:
                mesaj = (
                    f"🎯 %100 İzole Ses Aktif: {', '.join(yonlendirilen)} → {kisa} "
                    "(Yalnızca film kaydedilir; ana ekrandaki Chrome/oyun/bilgisayar sesleri kayda GİRMEZ)"
                )
            elif kaynak == "dummy":
                mesaj = f"🎯 Dummy ses yakalanıyor: {kisa} (ana hoparlörünüz tamamen serbest)"
            else:
                mesaj = (
                    f"🔊 Ana hoparlörünüz serbest. Film linkini üstteki kutuya yapıştırıp '🚀 Dummy'de Aç'a basın; "
                    f"yalnızca filmin sesi {kisa} üzerinden kaydedilir."
                )
            self._yonlendirme_hazir.emit(mesaj)

        threading.Thread(target=is_yap, daemon=True, name="ses-yonlendir").start()

    def _yonlendirme_etiket_guncelle(self, mesaj: str) -> None:
        self.yonlendirme_bilgi.setText(mesaj)

    def _ekran_degisti(self) -> None:
        if self._ayar_yukleniyor:
            return
        e = self._secili_ekran()
        if e:
            self.ayar.ekran_cihaz_adi = e.cihaz_adi
            self.ayar.kaydet()
        self._onizleme_durum_guncelle()

    def _ses_cihazi_degisti(self) -> None:
        if self._ayar_yukleniyor:
            return
        c = self._secili_ses()
        if c:
            self.ayar.ses_cihaz_adi = c.ad
            self.ayar.kaydet()
            if self.kaydedici.durum == "hazir":
                self._ses_baslat_secili()

    def _ses_baslat_secili(self) -> None:
        c = self._secili_ses()
        if c is None:
            self.ses.durdur()
            return
        ok = self.ses.baslat(c, dinle=self.dinle_cb.isChecked(), izole_mod=self.oto_yonlendir_cb.isChecked())
        if not ok:
            self.statusBar().showMessage(f"Ses cihazı açılamadı: {self.ses.hata}", 5000)

    def _dinle_degisti(self, aktif: bool) -> None:
        self.ses.dinle_ayarla(aktif)
        if not self._ayar_yukleniyor:
            self.ayar.sesi_dinle = aktif
            self.ayar.kaydet()

    def _win_ses_ac(self) -> None:
        try:
            os.startfile("ms-settings:apps-volume")
        except Exception:
            try:
                os.startfile("ms-settings:sound")
            except Exception as e:
                QMessageBox.warning(self, "Açılamadı", f"Windows ses ayarları açılamadı:\n{e}")

    def _sure_etiket_guncelle(self) -> int:
        sn = self.sure_alani.toplam_saniye()
        sa, dk, s = saniyeyi_parcala(sn)
        kod = f"{sa:03d}:{dk:02d}:{s:02d}"
        if sn > 0:
            aciklama = sure_aciklama_metni(sa, dk, s)
            self.sure_ozet_lbl.setText(f"⏱ {kod} → {aciklama} kayıt yapılacak (sonra otomatik durur)")
            self.sure_ozet_lbl.setStyleSheet("color: #7fb3ff; font-size: 11px; font-weight: 600;")
        else:
            self.sure_ozet_lbl.setText("⏱ 000:00:00 → Süresiz kayıt (siz durdurana kadar devam eder)")
            self.sure_ozet_lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
        return sn

    def _ayar_degisti(self, *_args) -> None:
        sn = self._sure_etiket_guncelle()
        if self._ayar_yukleniyor:
            return
        self.ayar.kalite = int(self.kalite_combo.currentData())
        self.ayar.kodek = str(self.kodek_combo.currentData())
        self.ayar.fps = int(self.fps_combo.currentData())
        self.ayar.cozunurluk = int(self.coz_combo.currentData())
        self.ayar.ses_bitrate = int(self.bitrate_combo.currentData())
        self.ayar.sessizlik_oto_durdur_sn = int(self.sessizlik_combo.currentData())
        self.ayar.otomatik_film_adi = self.oto_baslik_cb.isChecked()
        self.ayar.sure_metni = self.sure_alani.kod_metni()
        self.ayar.hedef_saniye = sn
        self.ayar.hedef_dakika = sn // 60
        self.ayar.fareyi_kaydet = self.fare_cb.isChecked()
        self.ayar.kaydet()

    # ================================================================== kayıt klasörü yönetimi
    def _klasor_gorunumu_guncelle(self) -> None:
        aktif = aktif_kayit_dizini(self.ayar)
        self.klasor_edit.setText(str(aktif))
        self.klasor_edit.setToolTip(str(aktif))
        self.kutuphane.dizin_ayarla(aktif)
        self._disk_guncelle()
        self._arşivi_yenile_arkaplan()

    def _kayit_klasoru_sec(self) -> None:
        if self.kaydedici.durum != "hazir":
            QMessageBox.information(self, "Kayıt Sürüyor", "Kayıt devam ederken klasör değiştirilemez.")
            return
        mevcut = str(aktif_kayit_dizini(self.ayar))
        secilen = QFileDialog.getExistingDirectory(self, "Kayıtların Kaydedileceği Klasörü Seçin", mevcut)
        if not secilen:
            return
        hedef = Path(secilen)
        try:
            (hedef / ".gecici").mkdir(parents=True, exist_ok=True)
        except Exception as e:
            QMessageBox.warning(self, "Klasöre Yazılamıyor", f"Seçilen klasöre yazma izni yok:\n{e}")
            return
        self.ayar.kayit_klasoru = "" if hedef.resolve() == config.KAYIT_DIZINI.resolve() else str(hedef)
        self.ayar.kaydet()
        self._klasor_gorunumu_guncelle()
        self.statusBar().showMessage(f"Kayıt klasörü güncellendi: {hedef}", 5000)

    def _kayit_klasoru_sifirla(self) -> None:
        if self.kaydedici.durum != "hazir":
            return
        self.ayar.kayit_klasoru = ""
        self.ayar.kaydet()
        self._klasor_gorunumu_guncelle()
        self.statusBar().showMessage(f"Varsayılan kayıt klasörüne dönüldü: {config.KAYIT_DIZINI}", 4000)

    def _aktif_klasoru_ac(self) -> None:
        hedef = aktif_kayit_dizini(self.ayar)
        hedef.mkdir(parents=True, exist_ok=True)
        os.startfile(str(hedef.resolve()))

    # ================================================================== zamanlı kayıt (planlayıcı)
    def _dummy_ortasina_tikla(self) -> None:
        ekran = dummy_ekrani_bul(self._ekranlar, self.ayar.ekran_cihaz_adi) or self._secili_ekran()
        if ekran is None:
            return
        cx = ekran.x + ekran.genislik // 2
        cy = ekran.y + ekran.yukseklik // 2
        threading.Thread(target=uzak_fare_tikla, args=(cx, cy, "sol", False), daemon=True, name="plan-tikla").start()

    def _plan_dugmesi(self) -> None:
        if self._plan_hedef_zaman is not None:
            self._plan_iptal("Planlı kayıt iptal edildi.")
            return
        if self.kaydedici.durum != "hazir":
            QMessageBox.information(self, "Kayıt Sürüyor", "Şu anda aktif bir kayıt var.")
            return

        secili_saat = self.plan_saat_edit.time()
        simdi = datetime.now()
        hedef = simdi.replace(
            hour=secili_saat.hour(), minute=secili_saat.minute(), second=0, microsecond=0
        )
        if hedef <= simdi:
            hedef += timedelta(days=1)

        self._plan_hedef_zaman = hedef
        self._plan_link_acildi = False
        self._plan_sure_sn = self.plan_sure_alani.toplam_saniye()
        self._plan_link = self.plan_url_edit.text().strip() or self.film_url_edit.text().strip()

        uykuyu_engelle(True)
        self.plan_btn.setText("❌ Planlı Kaydı İptal Et")
        self.plan_saat_edit.setEnabled(False)
        self.plan_sure_alani.setEnabled(False)
        self.plan_url_edit.setEnabled(False)
        self._plan_etiket_guncelle()
        self.statusBar().showMessage(
            f"Zamanlı kayıt kuruldu: {hedef.strftime('%H:%M')} itibarıyla otomatik başlayacak.", 6000
        )

    def _plan_iptal(self, mesaj: str = "") -> None:
        self._plan_hedef_zaman = None
        self._plan_link_acildi = False
        self.plan_btn.setText("⏰ Planlı Kaydı Kur")
        self.plan_saat_edit.setEnabled(True)
        self.plan_sure_alani.setEnabled(True)
        self.plan_url_edit.setEnabled(True)
        self.plan_durum_lbl.setText(mesaj or "Plan kurulu değil.")
        self.plan_durum_lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
        if self.kaydedici.durum == "hazir":
            uykuyu_engelle(False)

    def _plan_etiket_guncelle(self) -> None:
        if self._plan_hedef_zaman is None:
            return
        simdi = datetime.now()
        kalan_sn = max(0.0, (self._plan_hedef_zaman - simdi).total_seconds())

        # Başlamaya 10 saniye kala link varsa Dummy ekranda önceden aç
        if kalan_sn <= 10.0 and not self._plan_link_acildi:
            self._plan_link_acildi = True
            if self._plan_link:
                self.film_url_edit.setText(self._plan_link)
                self._dummyde_ayri_tarayici_ac()
                if self.plan_oto_tikla_cb.isChecked():
                    QTimer.singleShot(7000, self._dummy_ortasina_tikla)

        if kalan_sn <= 0.0:
            plan_sure = self._plan_sure_sn
            self._plan_iptal("⏰ Planlanan kayıt başlatıldı!")
            if self.kaydedici.durum == "hazir":
                if plan_sure > 0:
                    self.sure_alani.deger_ata(plan_sure, bildirim=True)
                self._kayit_baslat_ic(planli=True)
            return

        sa, dk, sn = saniyeyi_parcala(int(kalan_sn))
        sure_aciklama = (
            sure_aciklama_metni(*saniyeyi_parcala(self._plan_sure_sn))
            if self._plan_sure_sn > 0
            else "Süresiz / Film bitene kadar"
        )
        gun_etiket = "Bugün" if self._plan_hedef_zaman.date() == simdi.date() else "Yarın"
        self.plan_durum_lbl.setText(
            f"⏳ Plan Aktif: {gun_etiket} {self._plan_hedef_zaman.strftime('%H:%M')} "
            f"(Kalan: {sa:02d}:{dk:02d}:{sn:02d}) • Süre: {sure_aciklama}"
        )
        self.plan_durum_lbl.setStyleSheet("color: #34d399; font-size: 11px; font-weight: 600;")

    def _onizleme_ayar_degisti(self, aktif: bool) -> None:
        if not self._ayar_yukleniyor:
            self.ayar.onizleme = aktif
            self.ayar.kaydet()
        self._onizleme_durum_guncelle()

    def _sekme_degisti(self, _idx: int) -> None:
        self._onizleme_durum_guncelle()

    def _onizleme_durum_guncelle(self) -> None:
        kayitta = self.kaydedici.durum != "hazir"
        kayitta_izin = self.kayitta_mudahale_cb.isChecked()
        aktif = (
            self.onizleme_cb.isChecked()
            and self.sekmeler.currentIndex() == 0
            and (not kayitta or kayitta_izin)
        )
        ekran = self._secili_ekran()
        self.onizleme_etiket.ekran_ayarla(ekran, etkilesim_izni=aktif)
        self._onizleme.ayarla(aktif, ekran, kayitta=kayitta)
        if not aktif:
            if kayitta and self.sekmeler.currentIndex() == 0:
                self.onizleme_etiket.setText(
                    "🔴 Kayıt Sürüyor — Maksimum 60 FPS akıcılık için önizleme duraklatıldı.\n"
                    "(Tıklamanız gerekirse alttaki 'Kayıtta da müdahale et' kutusunu açabilirsiniz.)"
                )
            else:
                self.onizleme_etiket.setText(
                    "Önizleme duraklatıldı" if self.sekmeler.currentIndex() == 0 else ""
                )

    def _onizleme_guncelle(self, qimg: QImage) -> None:
        kayitta = self.kaydedici.durum != "hazir"
        if (
            not self.onizleme_cb.isChecked()
            or self.sekmeler.currentIndex() != 0
            or (kayitta and not self.kayitta_mudahale_cb.isChecked())
        ):
            return
        self.onizleme_etiket.setPixmap(QPixmap.fromImage(qimg))

    def _onizleme_hata(self, hata: str) -> None:
        self.onizleme_etiket.setPixmap(QPixmap())
        self.onizleme_etiket.setText(f"Önizleme alınamıyor:\n{hata}")

    def _ses_cubugu_guncelle(self) -> None:
        val = int(min(100, self.ses.seviye * 140))
        self.ses_bar.setValue(val)

    def _disk_guncelle(self) -> None:
        dizin = aktif_kayit_dizini(self.ayar)
        surucu = dizin.drive or ""
        etiket = f"{surucu} {bos_alan_gb(dizin):.1f} GB".strip()
        self.lbl_disk.setText(etiket)

    # ================================================================== kayıt kontrolü
    def _kayit_dugmesi(self) -> None:
        if self.kaydedici.durum == "hazir":
            self._kayit_baslat_ic(planli=False)
        elif self.kaydedici.durum == "kayitta":
            self.kaydedici.durdur()

    def _kayit_baslat_ic(self, planli: bool = False) -> None:
        ekran = self._secili_ekran()
        if planli and (ekran is None or ekran.birincil):
            dummy = dummy_ekrani_bul(self._ekranlar, self.ayar.ekran_cihaz_adi)
            if dummy is not None:
                ekran = dummy
        if ekran is None:
            if not planli:
                QMessageBox.warning(self, "Ekran Yok", "Kaydedilecek ekran bulunamadı.")
            return
        if not planli and ekran.birincil and len(self._ekranlar) > 1:
            yanit = QMessageBox.question(
                self, "Ana Ekran Seçili",
                "Şu an dummy plug yerine ana ekranınız seçili. Yine de devam edilsin mi?",
            )
            if yanit != QMessageBox.StandardButton.Yes:
                return
        if not self.ses.calisiyor:
            self._ses_baslat_secili()
        self._ses_yonlendir_calistir()
        self._ayar_degisti()
        uykuyu_engelle(True)
        ozel_ad = self.film_adi_edit.text().strip()
        self.kaydedici.baslat(ekran, self.ayar, ozel_baslik=ozel_ad)

    def _durum_degisti(self, durum: str, mesaj: str) -> None:
        kilitli = durum != "hazir"
        for w in (self.ekran_combo, self.ses_combo, self.yenile_btn, self.kalite_combo,
                  self.kodek_combo, self.fps_combo, self.coz_combo, self.bitrate_combo,
                  self.sessizlik_combo, self.sure_alani, self.fare_cb, self.film_adi_edit,
                  self.oto_baslik_cb, self.klasor_sec_btn, self.klasor_sifirla_btn, self.arsiv_klasor_btn):
            w.setEnabled(not kilitli)
        self._onizleme_durum_guncelle()

        self.kayit_btn.setProperty("durum", durum)
        self.kayit_btn.style().unpolish(self.kayit_btn)
        self.kayit_btn.style().polish(self.kayit_btn)

        if durum == "hazir":
            self.kayit_btn.setText("⏺  Kaydı Başlat")
            self.kayit_btn.setEnabled(True)
            self.durum_etiket.setText("Kayıt için hazır.")
            self.statusBar().showMessage("Hazır")
            if self._plan_hedef_zaman is None:
                uykuyu_engelle(False)
        elif durum == "basliyor":
            self.kayit_btn.setText("⏳ Başlatılıyor...")
            self.kayit_btn.setEnabled(False)
            self.durum_etiket.setText(mesaj)
            self.statusBar().showMessage(mesaj)
        elif durum == "kayitta":
            self.kayit_btn.setText("⏹  Kaydı Durdur")
            self.kayit_btn.setEnabled(True)
            self.durum_etiket.setText(mesaj)
            self.lbl_yontem.setText("Intel QSV" if "cpu" not in self.kaydedici.yontem else "İşlemci (yedek)")
            self.statusBar().showMessage(mesaj)
            self._sayac_guncelle()
        elif durum == "bitiriliyor":
            self.kayit_btn.setText("⏳ Dosya Hazırlanıyor...")
            self.kayit_btn.setEnabled(False)
            self.durum_etiket.setText(mesaj)
            self.statusBar().showMessage(mesaj)

    def _sayac_guncelle(self) -> None:
        if self._plan_hedef_zaman is not None:
            self._plan_etiket_guncelle()
        if self.kaydedici.durum != "kayitta":
            return
        gecen = self.kaydedici.gecen_sure
        hedef = self.kaydedici.hedef_saniye
        sure_txt = _sure_bicimle(gecen)
        if hedef > 0:
            kalan = max(0.0, hedef - gecen)
            sure_txt += f"  (Kalan: {_sure_bicimle(kalan)})"
        self.lbl_sure.setText(sure_txt)

        sessizlik = self.kaydedici.sessizlik_suresi
        limit = self.kaydedici.sessizlik_limiti
        if limit > 0 and sessizlik >= 10.0:
            self.durum_etiket.setText(
                f"🔇 Film bitiş kontrolü: {int(sessizlik)} / {int(limit)} sn sessizlik "
                "(ses gelmezse kayıt otomatik tamamlanır)"
            )
        elif self.kaydedici._algilanan_baslik:
            self.durum_etiket.setText(f"🔴 Kaydediliyor: {self.kaydedici._algilanan_baslik}")

    def _istatistik_guncelle(self, st: dict) -> None:
        self._sayac_guncelle()
        self.lbl_boyut.setText(_boyut_bicimle(st["boyut"]))
        self.lbl_tahmin.setText(f"{st['saatlik_gb']:.2f} GB/saat" if st["saatlik_gb"] > 0 else "-")
        self.lbl_fps.setText(f"{st['fps']}  (atlanan: {st['atlanan']})")

    def _kayit_bitti(self, dosya_yolu: str, mesaj: str) -> None:
        if self._plan_hedef_zaman is None:
            uykuyu_engelle(False)
        if self._kapanis_bekleniyor:
            self.close()
            return
        if dosya_yolu:
            yol_obj = Path(dosya_yolu)
            if self.kaydedici.son_film_basligi:
                self.kutuphane.baslik_kaydet(yol_obj, self.kaydedici.son_film_basligi)
            self._son_secilecek_dosya = yol_obj.name
            self._arşivi_yenile_arkaplan()
            self.statusBar().showMessage(f"Kayıt tamamlandı: {yol_obj.name} ({mesaj})", 8000)
            if "beklenmedik" in mesaj.lower() or "kısım" in mesaj.lower():
                QMessageBox.warning(self, "Kayıt Kurtarıldı", mesaj)
        else:
            QMessageBox.warning(self, "Kayıt Uyarısı", mesaj or "Kayıt tamamlanamadı.")

    # ================================================================== arşiv ve oynatıcı
    def _arşivi_yenile_arkaplan(self) -> None:
        def tara():
            ogeler = self.kutuphane.listele()
            self._kutuphane_hazir.emit(ogeler)
        threading.Thread(target=tara, daemon=True, name="arsiv-tara").start()

    def _listeyi_doldur(self, ogeler: list[KayitOgesi]) -> None:
        onceki = self._son_secilecek_dosya or (self._secili_oge.dosya_adi if self._secili_oge else "")
        self._son_secilecek_dosya = ""
        self._ogeler = ogeler

        self.kayit_listesi.blockSignals(True)
        self.kayit_listesi.clear()
        secilecek_satir = -1

        for i, o in enumerate(ogeler):
            tarih_str = datetime.fromtimestamp(o.tarih).strftime("%d.%m.%Y %H:%M")
            metin = f"{o.baslik}\n⏱ {_sure_bicimle(o.sure)}  •  💾 {_boyut_bicimle(o.boyut)}  •  {o.kodek.upper()}\n{tarih_str}"
            item = QListWidgetItem(metin)
            if o.kucuk_resim.exists():
                item.setIcon(QIcon(str(o.kucuk_resim)))
            item.setSizeHint(QSize(0, 82))
            self.kayit_listesi.addItem(item)
            if o.dosya_adi == onceki:
                secilecek_satir = i

        self.kayit_listesi.blockSignals(False)
        self.arsiv_baslik.setText(f"Kayıtlar ({len(ogeler)})")

        if secilecek_satir >= 0:
            self.kayit_listesi.setCurrentRow(secilecek_satir)
        elif ogeler and self._secili_oge is None:
            self.kayit_listesi.setCurrentRow(0)
        elif not ogeler:
            self._oynatici_sifirla()

    def _oge_secildi(self, satir: int) -> None:
        if satir < 0 or satir >= len(self._ogeler):
            self._oynatici_sifirla()
            return
        oge = self._ogeler[satir]
        self._secili_oge = oge
        self.oynat_baslik.setText(f"{oge.baslik}  ({_boyut_bicimle(oge.boyut)})")
        self._oynatici_butonlari_durum(True)
        hedef_cikis = self._ana_qt_hoparloru_bul()
        if hedef_cikis != self.ses_cikisi.device():
            self.ses_cikisi.setDevice(hedef_cikis)
        self.oynatici.stop()
        self.oynatici.setSource(QUrl.fromLocalFile(str(oge.yol.resolve())))
        self.oynat_btn.setText("▶ Oynat")

    def _oynatici_sifirla(self) -> None:
        self._secili_oge = None
        self.oynatici.stop()
        self.oynatici.setSource(QUrl())
        self.oynat_baslik.setText("İzlemek için soldan bir kayıt seçin")
        self.zaman_slider.setRange(0, 0)
        self.zaman_etiket.setText("00:00 / 00:00")
        self._oynatici_butonlari_durum(False)

    def _oynatici_butonlari_durum(self, aktif: bool) -> None:
        for w in (self.oynat_btn, self.geri10_btn, self.ileri10_btn, self.hiz_combo,
                  self.tam_ekran_btn, self.adlandir_btn, self.klasorde_btn,
                  self.harici_btn, self.sil_btn, self.zaman_slider):
            w.setEnabled(aktif)

    def _oynat_duraklat(self) -> None:
        if self._secili_oge is None:
            return
        if self.oynatici.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.oynatici.pause()
        else:
            self.oynatici.play()

    def _oynatici_durumu(self, durum) -> None:
        if durum == QMediaPlayer.PlaybackState.PlayingState:
            self.oynat_btn.setText("⏸ Duraklat")
        else:
            self.oynat_btn.setText("▶ Oynat")

    def _sar(self, delta_ms: int) -> None:
        yeni = max(0, min(self.oynatici.duration(), self.oynatici.position() + delta_ms))
        self.oynatici.setPosition(yeni)

    def _pozisyon_degisti(self, ms: int) -> None:
        if not self._surukleniyor:
            self.zaman_slider.setValue(ms)
        self.zaman_etiket.setText(f"{_sure_bicimle(ms / 1000)} / {_sure_bicimle(self.oynatici.duration() / 1000)}")

    def _sure_degisti(self, ms: int) -> None:
        self.zaman_slider.setRange(0, ms)
        self.zaman_etiket.setText(f"{_sure_bicimle(self.oynatici.position() / 1000)} / {_sure_bicimle(ms / 1000)}")

    def _slider_suruklendi(self, ms: int) -> None:
        self.zaman_etiket.setText(f"{_sure_bicimle(ms / 1000)} / {_sure_bicimle(self.oynatici.duration() / 1000)}")

    def _slider_birakildi(self) -> None:
        self._surukleniyor = False
        self.oynatici.setPosition(self.zaman_slider.value())

    def _tam_ekran_ac(self) -> None:
        self.video_widget.setFullScreen(not self.video_widget.isFullScreen())

    def _oynatici_hatasi(self, _hata, mesaj: str) -> None:
        if not mesaj:
            return
        logging.warning("Dahili oynatıcı hatası: %s", mesaj)
        self.statusBar().showMessage(f"Dahili oynatıcı hatası: {mesaj} (Harici Oynatıcıda Aç deneyebilirsiniz)", 8000)

    def _baslik_degistir(self) -> None:
        if self._secili_oge is None:
            return
        yeni, ok = QInputDialog.getText(self, "Başlığı Değiştir", "Yeni başlık:", text=self._secili_oge.baslik)
        if ok and yeni.strip():
            if self.kutuphane.yeniden_adlandir(self._secili_oge.dosya_adi, yeni.strip()):
                self._son_secilecek_dosya = self._secili_oge.dosya_adi
                self._arşivi_yenile_arkaplan()

    def _klasorde_goster(self) -> None:
        if self._secili_oge is None:
            return
        subprocess.Popen(["explorer", f"/select,{self._secili_oge.yol.resolve()}"])

    def _harici_oynat(self) -> None:
        if self._secili_oge is None:
            return
        self.oynatici.pause()
        os.startfile(str(self._secili_oge.yol.resolve()))

    def _secili_sil(self) -> None:
        if self._secili_oge is None:
            return
        oge = self._secili_oge
        yanit = QMessageBox.question(
            self, "Kaydı Sil",
            f"'{oge.baslik}' kaydını kalıcı olarak silmek istiyor musunuz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if yanit != QMessageBox.StandardButton.Yes:
            return
        self._oynatici_sifirla()
        if self.kutuphane.sil(oge.dosya_adi):
            self._arşivi_yenile_arkaplan()
        else:
            QMessageBox.warning(self, "Silinemedi", "Dosya başka bir program tarafından kullanılıyor olabilir.")

    # ================================================================== pencere kapanışı
    def closeEvent(self, event) -> None:
        if self._plan_hedef_zaman is not None and not getattr(self, "_smoke_kapanis", False):
            yanit = QMessageBox.question(
                self,
                "Planlı Kayıt Kurulu",
                f"Saat {self._plan_hedef_zaman.strftime('%H:%M')} için zamanlanmış bir kayıt var.\n"
                "Programı kapatırsanız planlı kayıt çalışmaz. Yine de çıkılsın mı?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if yanit != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._plan_hedef_zaman = None

        if self.kaydedici.durum in ("basliyor", "kayitta"):
            yanit = QMessageBox.question(
                self, "Kayıt Devam Ediyor",
                "Şu anda aktif bir kayıt var. Durdurulup MP4 olarak kaydedildikten sonra çıkılsın mı?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if yanit != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._kapanis_bekleniyor = True
            self.kaydedici.durdur("Uygulama kapatılıyor, kayıt kaydediliyor...")
            event.ignore()
            return
        if self.kaydedici.durum == "bitiriliyor":
            self._kapanis_bekleniyor = True
            event.ignore()
            return

        self._ses_timer.stop()
        self._yonlendirme_timer.stop()
        self._sayac_timer.stop()
        self._disk_timer.stop()
        self._onizleme.kapat()
        self.oynatici.stop()
        self.ses.durdur()
        self.yonlendirici.geri_al()
        uykuyu_engelle(False)
        event.accept()


def uygulamayi_calistir(smoke_test: bool = False) -> int:
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(_STIL)
    pencere = AnaPencere()
    pencere.show()
    if smoke_test:
        pencere._smoke_kapanis = True
        QTimer.singleShot(1500, pencere.close)
    return app.exec()
