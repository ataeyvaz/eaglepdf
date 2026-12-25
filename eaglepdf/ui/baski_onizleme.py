"""Eagle Office — Türkçe baskı önizleme penceresi (Tabcel, EaglePDF).

TEK KAYNAK: eagle-office/kopru/baski_onizleme.py. Uygulamalardaki kopyalarda değişiklik yapma;
`python eagle-office\\kopru\\esitle.py` ile eşitle (`--denetle` farkı yakalar).

Qt'nin QPrintPreviewWidget'ı üzerine kurulu; Qt'nin hazır QPrintPreviewDialog'u Türkçe çevirisi olmadığı için
kullanılmaz. Uygulama yalnız "bu yazıcıya çiz" işlevini verir (yazdırmada kullandığı yolun aynısı), böylece önizlenen
çıktı yazdırılanla aynıdır.

    OnizlemePenceresi(ust, ciz=lambda yazici: ..., yazdir=self.yazdir, pdf=self.pdf_aktar, duzen=duzen).exec()

`duzen` verilirse üstte "Sayfa Yapısı" çubuğu çıkar (yön, kâğıt, kenar boşlukları, ölçekleme; ortak
`sayfa_duzeni_cubugu.py`); değişiklikte önizleme yeniden çizilir, taşma uyarısı bilgi satırında görünür.
"""

from PySide6.QtCore import QSizeF, Qt, QTimer
from PySide6.QtGui import QKeySequence, QPageLayout, QShortcut
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewWidget
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from .sayfa_duzeni_cubugu import SayfaDuzeniCubugu

YAKINLASTIRMALAR = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
TAM_SAYFA, SAYFA_GENISLIGI = "sayfa", "genislik"


class OnizlemePenceresi(QDialog):
    """`ciz(yazici)`: önizleme yazıcısına sayfaları çizer. `yazdir()` / `pdf()`: önizleme kapanınca çağrılır
    (None ise düğme gösterilmez). `yazici`: ayarlanmış QPrinter (kâğıt, yön…); verilmezse yüksek çözünürlüklü.
    `duzen`: sayfa yapısı nesnesi (bkz. `sayfa_duzeni_cubugu`); None ise çubuk gösterilmez."""

    def __init__(self, ust, ciz, yazdir=None, pdf=None, yazici=None, baslik="Baskı Önizleme", duzen=None):
        super().__init__(ust)
        self.setWindowTitle(baslik)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.resize(1000, 760)
        self._ciz, self._yazdir, self._pdf, self._duzen = ciz, yazdir, pdf, duzen
        self.duzen_cubugu, self.hata = None, None
        self.yazici = yazici or QPrinter(QPrinter.HighResolution)

        self.onizleme = QPrintPreviewWidget(self.yazici, self)
        self.onizleme.paintRequested.connect(self._cizdir)
        self.onizleme.previewChanged.connect(self._guncelle)

        cubuk = QHBoxLayout()
        cubuk.setContentsMargins(10, 8, 10, 8)
        if yazdir is not None:
            self.yazdir_dugmesi = QPushButton("Yazdır…")
            self.yazdir_dugmesi.setToolTip("Yazdır (Ctrl+P)")
            self.yazdir_dugmesi.setDefault(True)
            self.yazdir_dugmesi.clicked.connect(self._yazdir_tikla)
            cubuk.addWidget(self.yazdir_dugmesi)
        if pdf is not None:
            self.pdf_dugmesi = QPushButton("PDF Olarak Kaydet…")
            self.pdf_dugmesi.setAutoDefault(False)
            self.pdf_dugmesi.clicked.connect(self._pdf_tikla)
            cubuk.addWidget(self.pdf_dugmesi)
        cubuk.addSpacing(18)

        self.onceki = self._ok("‹", "Önceki sayfa (Page Up)", lambda: self.git(-1))
        self.sonraki = self._ok("›", "Sonraki sayfa (Page Down)", lambda: self.git(1))
        self.sayfa_kutusu = QSpinBox()
        self.sayfa_kutusu.setMinimum(1)
        self.sayfa_kutusu.setToolTip("Sayfaya git")
        self.sayfa_kutusu.valueChanged.connect(self._sayfa_secildi)
        self.toplam = QLabel("/ 1")
        cubuk.addWidget(self.onceki)
        cubuk.addWidget(QLabel("Sayfa"))
        cubuk.addWidget(self.sayfa_kutusu)
        cubuk.addWidget(self.toplam)
        cubuk.addWidget(self.sonraki)
        cubuk.addSpacing(18)

        cubuk.addWidget(QLabel("Görünüm:"))
        self.gorunum = QComboBox()
        for metin, kip in (("Tek sayfa", QPrintPreviewWidget.SinglePageView),
                           ("İki sayfa yan yana", QPrintPreviewWidget.FacingPagesView),
                           ("Tüm sayfalar", QPrintPreviewWidget.AllPagesView)):
            self.gorunum.addItem(metin, kip)
        self.gorunum.activated.connect(lambda _: self._gorunum_sec())
        cubuk.addWidget(self.gorunum)
        cubuk.addWidget(QLabel("Yakınlaştırma:"))
        self.yakinlik = QComboBox()
        self.yakinlik.addItem("Tam sayfa", TAM_SAYFA)
        self.yakinlik.addItem("Sayfa genişliği", SAYFA_GENISLIGI)
        for z in YAKINLASTIRMALAR:
            self.yakinlik.addItem(f"%{round(z * 100)}", z)
        self.yakinlik.setToolTip("Yakınlaştırma (Ctrl++ / Ctrl+-)")
        self.yakinlik.activated.connect(lambda _: self._yakinlik_sec())
        cubuk.addWidget(self.yakinlik)
        cubuk.addStretch()
        kapat = QPushButton("Kapat")
        kapat.setToolTip("Önizlemeyi kapat (Esc)")
        kapat.setAutoDefault(False)
        kapat.clicked.connect(self.reject)
        cubuk.addWidget(kapat)

        ust_bant = QWidget(objectName="onizlemeCubugu")
        ust_bant.setAttribute(Qt.WA_StyledBackground, True)
        ust_bant.setStyleSheet("#onizlemeCubugu { background: #FFFFFF; border-bottom: 1px solid #D0D0D0; }")
        ust_bant.setLayout(cubuk)
        self.bilgi = QLabel(objectName="onizlemeBilgi")
        self.bilgi.setStyleSheet("#onizlemeBilgi { padding: 4px 12px; color: #605E5C; background: #F3F2F1; }")
        duzen = QVBoxLayout(self)
        duzen.setContentsMargins(0, 0, 0, 0)
        duzen.setSpacing(0)
        duzen.addWidget(ust_bant)
        if self._duzen is not None:
            self.duzen_cubugu = SayfaDuzeniCubugu(self._duzen, self)
            self.duzen_cubugu.degisti.connect(self.yeniden_ciz)
            duzen.addWidget(self.duzen_cubugu)
        duzen.addWidget(self.onizleme, 1)
        duzen.addWidget(self.bilgi)

        for tus, islev in ((QKeySequence.Print, self._yazdir_tikla), ("PgDown", lambda: self.git(1)),
                           ("PgUp", lambda: self.git(-1)), (QKeySequence.ZoomIn, lambda: self.adim(1)),
                           ("Ctrl+=", lambda: self.adim(1)), (QKeySequence.ZoomOut, lambda: self.adim(-1)),
                           ("Home", lambda: self.sayfaya_git(1)), ("End", lambda: self.sayfaya_git(self.sayfa_sayisi()))):
            QShortcut(QKeySequence(tus), self, activated=islev)
        self.onizleme.fitInView()
        self.hata = None

    # ------------------------------------------------------------------
    def _ok(self, metin, ipucu, islev):
        d = QToolButton()
        d.setText(metin)
        d.setToolTip(ipucu)
        d.setAutoRaise(True)
        d.setStyleSheet("QToolButton { font-size: 16px; padding: 0 6px; }")
        d.clicked.connect(islev)
        return d

    def _cizdir(self, yazici):
        try:
            self._ciz(yazici)
            self.hata = None
        except Exception as h:            # önizlemede hata pencereyi çökertmesin; bilgi satırında görünsün
            self.hata = str(h) or h.__class__.__name__

    def sayfa_sayisi(self):
        return max(1, self.onizleme.pageCount())

    def _guncelle(self):
        n = self.sayfa_sayisi()
        self.sayfa_kutusu.blockSignals(True)
        self.sayfa_kutusu.setMaximum(n)
        self.sayfa_kutusu.setValue(max(1, self.onizleme.currentPage()))
        self.sayfa_kutusu.blockSignals(False)
        self.toplam.setText(f"/ {n}")
        self.onceki.setEnabled(self.sayfa_kutusu.value() > 1)
        self.sonraki.setEnabled(self.sayfa_kutusu.value() < n)
        if self.hata:
            self.bilgi.setText(f"Önizleme çizilemedi: {self.hata}")
            return
        yerlesim = self.yazici.pageLayout()
        boyut = yerlesim.fullRectPoints().size()                       # yönlendirme uygulanmış, nokta (1/72 inç)
        boyut = QSizeF(boyut.width() * 25.4 / 72, boyut.height() * 25.4 / 72)   # → mm
        yon = "yatay" if yerlesim.orientation() == QPageLayout.Landscape else "dikey"
        def cm(mm):
            return f"{mm / 10:.1f}".replace(".0", "").replace(".", ",")
        metin = f"{n} sayfa · Kâğıt {cm(boyut.width())} × {cm(boyut.height())} cm ({yon})"
        tasma = self.duzen_cubugu.tasma() if self.duzen_cubugu is not None else None
        if tasma:
            self.bilgi.setText(f"{metin} · <span style='color:#A4262C'>⚠ {tasma}</span>")
        else:
            self.bilgi.setText(f"{metin} · Görünen, yazdırılacak çıktının aynısıdır.")

    def yeniden_ciz(self):
        """Sayfa yapısı değişti: önizleme yeniden çizilir (yakınlaştırma korunur)."""
        self.onizleme.updatePreview()
        self._yakinlik_sec()
        QTimer.singleShot(0, self._guncelle)

    def git(self, adim):
        self.sayfaya_git(self.onizleme.currentPage() + adim)

    def sayfaya_git(self, n):
        self.onizleme.setCurrentPage(max(1, min(self.sayfa_sayisi(), n)))
        QTimer.singleShot(0, self._guncelle)

    def _sayfa_secildi(self, n):
        self.onizleme.setCurrentPage(n)
        QTimer.singleShot(0, self._guncelle)

    def _gorunum_sec(self):
        self.onizleme.setViewMode(self.gorunum.currentData())
        self._yakinlik_sec()

    def _yakinlik_sec(self):
        z = self.yakinlik.currentData()
        if z == TAM_SAYFA:
            self.onizleme.fitInView()
        elif z == SAYFA_GENISLIGI:
            self.onizleme.fitToWidth()
        else:
            self.onizleme.setZoomMode(QPrintPreviewWidget.CustomZoom)
            self.onizleme.setZoomFactor(z)

    def adim(self, yon):
        z = self.onizleme.zoomFactor()
        yeni = (next((v for v in YAKINLASTIRMALAR if v > z + 1e-3), YAKINLASTIRMALAR[-1]) if yon > 0
                else next((v for v in reversed(YAKINLASTIRMALAR) if v < z - 1e-3), YAKINLASTIRMALAR[0]))
        self.yakinlik.setCurrentIndex(self.yakinlik.findData(yeni))
        self._yakinlik_sec()

    def _yazdir_tikla(self):
        if self._yazdir is not None:
            self.accept()
            self._yazdir()

    def _pdf_tikla(self):
        if self._pdf is not None:
            self.accept()
            self._pdf()
