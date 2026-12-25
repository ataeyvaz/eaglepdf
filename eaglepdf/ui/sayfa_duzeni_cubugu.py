"""Eagle Office — baskı önizlemedeki "Sayfa Yapısı" çubuğu (Sözcük, Tabcel, EaglePDF).

TEK KAYNAK: eagle-office/kopru/sayfa_duzeni_cubugu.py. Uygulamalardaki kopyalarda değişiklik yapma;
`python eagle-office\\kopru\\esitle.py` ile eşitle (`--denetle` farkı yakalar).

Önizlemeden çıkmadan yön (dikey/yatay), kâğıt, kenar boşlukları ve (uygulama destekliyorsa) ölçekleme değiştirilir;
her değişiklikten sonra `degisti` yayılır, önizleme yeniden çizilir. Uygulama bir "düzen" nesnesi verir:

    secenekler: {"yon": [(metin, anahtar), ...], "kagit": [...], "kenar": [...], "olcek": [...]}
                (olmayan ya da boş liste → o kutu gösterilmez; sıra: yon, kagit, kenar, olcek)
    durum() -> {"yon": anahtar, ...}       listede olmayan değer "Özel" diye gösterilir
    uygula(ad, anahtar) -> bool            değiştiyse True (uygulamanın kendi geri alınabilir yolu)
    pencere_ac() -> bool                   isteğe bağlı: uygulamanın tam Sayfa Yapısı penceresi
    tasma() -> str | None                  isteğe bağlı: "sütunlar 2 sayfaya taşıyor" gibi uyarı
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QWidget

ADLAR = (("yon", "Yön:"), ("kagit", "Kâğıt:"), ("kenar", "Kenar boşlukları:"), ("olcek", "Ölçekleme:"))
OZEL = "__ozel__"


class SayfaDuzeniCubugu(QWidget):
    degisti = Signal()

    def __init__(self, duzen, ust=None):
        super().__init__(ust, objectName="sayfaDuzeniCubugu")
        self.duzen = duzen
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("#sayfaDuzeniCubugu { background: #FAF9F8; border-bottom: 1px solid #D0D0D0; }")
        satir = QHBoxLayout(self)
        satir.setContentsMargins(10, 5, 10, 5)
        baslik = QLabel("Sayfa Yapısı")
        baslik.setStyleSheet("font-weight: 600;")
        satir.addWidget(baslik)
        satir.addSpacing(10)
        self.kutular = {}
        secenekler = getattr(duzen, "secenekler", {}) or {}
        for ad, etiket in ADLAR:
            liste = secenekler.get(ad) or []
            if not liste:
                continue
            kutu = QComboBox()
            kutu.setObjectName(f"duzen_{ad}")
            for metin, anahtar in liste:
                kutu.addItem(metin, anahtar)
            kutu.activated.connect(lambda _i, a=ad: self._secildi(a))
            satir.addWidget(QLabel(etiket))
            satir.addWidget(kutu)
            satir.addSpacing(8)
            self.kutular[ad] = kutu
        if callable(getattr(duzen, "pencere_ac", None)):
            self.pencere_dugmesi = QPushButton("Sayfa Yapısı…")
            self.pencere_dugmesi.setAutoDefault(False)
            self.pencere_dugmesi.setToolTip("Tüm sayfa yapısı ayarları (özel kenar boşlukları, ölçek…)")
            self.pencere_dugmesi.clicked.connect(self._pencere)
            satir.addWidget(self.pencere_dugmesi)
        satir.addStretch()
        self.yenile()

    # ------------------------------------------------------------------
    def yenile(self):
        """Kutuları belgenin o anki ayarına getirir."""
        durum = self.duzen.durum() or {}
        for ad, kutu in self.kutular.items():
            kutu.blockSignals(True)
            i = kutu.findData(OZEL)
            if i >= 0:
                kutu.removeItem(i)
            deger = durum.get(ad)
            i = kutu.findData(deger)
            if i < 0:
                kutu.addItem("Özel", OZEL)
                i = kutu.count() - 1
            kutu.setCurrentIndex(i)
            kutu.blockSignals(False)

    def sec(self, ad, anahtar):
        """Kodla seçim (testler ve kısayollar): kutuyu ayarlar ve uygular."""
        kutu = self.kutular[ad]
        kutu.setCurrentIndex(kutu.findData(anahtar))
        self._secildi(ad)

    def tasma(self):
        islev = getattr(self.duzen, "tasma", None)
        return islev() if callable(islev) else None

    def _secildi(self, ad):
        anahtar = self.kutular[ad].currentData()
        if anahtar == OZEL:
            return
        degisti = self.duzen.uygula(ad, anahtar)
        self.yenile()
        if degisti:
            self.degisti.emit()

    def _pencere(self):
        if self.duzen.pencere_ac():
            self.yenile()
            self.degisti.emit()
