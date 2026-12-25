"""Eagle Office — son kullanılan belgeler (Sözcük, Tabcel, EaglePDF, EagleViewer).

TEK KAYNAK: eagle-office/kopru/son_belgeler.py. Uygulamalardaki kopyalarda değişiklik yapma;
`python eagle-office\\kopru\\esitle.py` ile eşitle (`--denetle` farkı yakalar).

- `SonBelgeler(depo)`: liste (en yeni önce) + sabitlenenler (her zaman en üstte, listeden düşmez).
  Depo: `AyarDeposu(QSettings)` ya da `JsonDeposu(klasör)`; anahtarlar `son_dosyalar` / `sabit_dosyalar`.
- `menu_kur(menu, son, ac, ust)`: Dosya → Son Kullanılanlar alt menüsü (açılırken doldurulur): numaralı
  (`Alt` + rakam), dosya adı ve klasörü; bulunamayan dosya işaretli; Tümünü Göster… ve Listeyi Temizle.
- `SonBelgelerPenceresi`: arama, sabitle, listeden kaldır, klasörde göster, listeyi temizle.
`ac(yol)` uygulamanın dosya açma işlevidir; listeye ekleme uygulamanın açma/kaydetme yolunda yapılır (`son.ekle`).
"""

import json
import os
import subprocess
import sys
import time

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

LISTE, SABIT = "son_dosyalar", "sabit_dosyalar"
SINIR = 25            # saklanan (sabitlenenler hariç)
MENUDE = 10           # menüde gösterilen (sabitlenenler hariç)


def _ayni(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class AyarDeposu:
    """QSettings içinde liste olarak saklar."""

    def __init__(self, ayarlar):
        self.ayarlar = ayarlar

    def oku(self, ad):
        v = self.ayarlar.value(ad, [])
        if isinstance(v, str):
            v = [v] if v else []
        return [str(y) for y in (v or []) if y]

    def yaz(self, ad, liste):
        self.ayarlar.setValue(ad, list(liste))
        self.ayarlar.sync()


class JsonDeposu:
    """`klasör/<ad>.json` dosyalarında saklar (bozuk ya da yok dosya boş liste)."""

    def __init__(self, klasor):
        self.klasor = str(klasor)

    def _yol(self, ad):
        return os.path.join(self.klasor, ad + ".json")

    def oku(self, ad):
        try:
            with open(self._yol(ad), encoding="utf-8") as f:
                v = json.load(f)
        except (OSError, ValueError):
            return []
        return [y for y in v if isinstance(y, str) and y] if isinstance(v, list) else []

    def yaz(self, ad, liste):
        try:
            os.makedirs(self.klasor, exist_ok=True)
            gecici = self._yol(ad) + ".tmp"
            with open(gecici, "w", encoding="utf-8") as f:
                json.dump(list(liste), f, ensure_ascii=False)
            os.replace(gecici, self._yol(ad))
        except OSError:
            pass                                  # liste önemli değil; yazamamak işi engellemez


class SonBelgeler:
    def __init__(self, depo, sinir=SINIR):
        self.depo, self.sinir = depo, sinir

    def sabitler(self):
        return self.depo.oku(SABIT)

    def sabit_olmayanlar(self):
        sabit = self.sabitler()
        return [y for y in self.depo.oku(LISTE) if not any(_ayni(y, s) for s in sabit)]

    def liste(self):
        """Sabitlenenler önce, sonra en yeniden eskiye."""
        return self.sabitler() + self.sabit_olmayanlar()

    def sabit_mi(self, yol):
        return any(_ayni(yol, s) for s in self.sabitler())

    def ekle(self, yol):
        yol = os.path.abspath(str(yol))
        kalan = [y for y in self.depo.oku(LISTE) if not _ayni(y, yol)]
        self.depo.yaz(LISTE, ([yol] + kalan)[:self.sinir])

    def sil(self, yol):
        for ad in (LISTE, SABIT):
            liste = self.depo.oku(ad)
            yeni = [y for y in liste if not _ayni(y, yol)]
            if len(yeni) != len(liste):
                self.depo.yaz(ad, yeni)

    def sabitle(self, yol, sabit=True):
        yol = os.path.abspath(str(yol))
        liste = [y for y in self.sabitler() if not _ayni(y, yol)]
        self.depo.yaz(SABIT, liste + [yol] if sabit else liste)
        if not sabit:
            self.ekle(yol)                        # sabitten çıkan, listenin başına döner

    def temizle(self, sabitler_de=False):
        self.depo.yaz(LISTE, [])
        if sabitler_de:
            self.depo.yaz(SABIT, [])


# ---------------------------------------------------------------------------------------------- arayüz
def _klasor_metni(yol, en_cok=48):
    k = os.path.dirname(yol)
    ev = os.path.expanduser("~")
    if os.path.normcase(k).startswith(os.path.normcase(ev)):
        k = "~" + k[len(ev):]
    return k if len(k) <= en_cok else "…" + k[-(en_cok - 1):]


def klasorde_goster(yol):
    if sys.platform == "win32" and os.path.exists(yol):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(yol)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(yol)))


def _ac_ya_da_sor(son, ac, yol, ust):
    if os.path.exists(yol):
        ac(yol)
        return True
    if QMessageBox.question(ust, "Dosya bulunamadı",
                            f"“{os.path.basename(yol)}” bulunamadı (taşınmış, silinmiş ya da sürücü takılı değil):\n"
                            f"{yol}\n\nListeden kaldırılsın mı?") == QMessageBox.Yes:
        son.sil(yol)
    return False


def menu_doldur(menu, son, ac, ust=None):
    menu.clear()
    sabit, digerleri = son.sabitler(), son.sabit_olmayanlar()[:MENUDE]
    if not sabit and not digerleri:
        menu.addAction("(henüz yok)").setEnabled(False)
    n = 0

    def ekle(yol, isaret=""):
        nonlocal n
        n += 1
        on = f"&{n % 10}  " if n <= 10 else "    "
        ad = os.path.basename(yol).replace("&", "&&")
        yok = "" if os.path.exists(yol) else "  (bulunamadı)"
        e = menu.addAction(f"{on}{isaret}{ad}{yok}\t{_klasor_metni(yol, 40).replace('&', '&&')}")
        e.setToolTip(yol)
        e.setStatusTip(yol)
        e.triggered.connect(lambda _=False, y=yol: _ac_ya_da_sor(son, ac, y, ust))

    for y in sabit:
        ekle(y, "★ ")
    if sabit and digerleri:
        menu.addSeparator()
    for y in digerleri:
        ekle(y)
    menu.addSeparator()
    menu.addAction("Tümünü Göster ve Düzenle…", lambda: SonBelgelerPenceresi(son, ac, ust).exec())
    temizle = menu.addAction("Listeyi Temizle (sabitlenenler kalır)", lambda: son.temizle())
    temizle.setEnabled(bool(digerleri))


def menu_kur(menu, son, ac, ust=None):
    """Alt menüyü bağlar: her açılışta (aboutToShow) güncel listeyle doldurulur; önceden doldurulmaz (menüdeki
    eylemleri tarayan şerit/katalog araçları geçici öğeleri görmesin)."""
    menu.aboutToShow.connect(lambda: menu_doldur(menu, son, ac, ust))
    return menu


class SonBelgelerPenceresi(QDialog):
    def __init__(self, son, ac, ust=None, baslik="Son Kullanılan Belgeler"):
        super().__init__(ust)
        self.son, self._ac = son, ac
        self.setWindowTitle(baslik)
        self.resize(760, 460)
        self.arama = QLineEdit(placeholderText="Ada ya da klasöre göre ara…")
        self.arama.setClearButtonEnabled(True)
        self.arama.textChanged.connect(self.doldur)
        self.agac = QTreeWidget()
        self.agac.setHeaderLabels(["Ad", "Klasör", "Son değişiklik"])
        self.agac.setRootIsDecorated(False)
        self.agac.setSelectionMode(QAbstractItemView.SingleSelection)
        self.agac.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.agac.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.agac.itemDoubleClicked.connect(lambda *_: self.ac())
        self.agac.currentItemChanged.connect(lambda *_: self._dugmeler())

        self.d_ac = QPushButton("Aç")
        self.d_ac.setDefault(True)
        self.d_sabit = QPushButton("Sabitle")
        self.d_sil = QPushButton("Listeden Kaldır")
        self.d_klasor = QPushButton("Klasörde Göster")
        self.d_temizle = QPushButton("Listeyi Temizle")
        kapat = QPushButton("Kapat")
        for d, f in ((self.d_ac, self.ac), (self.d_sabit, self.sabit_degistir), (self.d_sil, self.kaldir),
                     (self.d_klasor, self.klasor), (self.d_temizle, self.temizle), (kapat, self.reject)):
            d.clicked.connect(f)
            if d is not self.d_ac:
                d.setAutoDefault(False)
        dugmeler = QHBoxLayout()
        for d in (self.d_ac, self.d_sabit, self.d_sil, self.d_klasor):
            dugmeler.addWidget(d)
        dugmeler.addStretch()
        dugmeler.addWidget(self.d_temizle)
        dugmeler.addWidget(kapat)
        self.bilgi = QLabel()
        self.bilgi.setStyleSheet("color: #605E5C;")
        duzen = QVBoxLayout(self)
        duzen.addWidget(self.arama)
        duzen.addWidget(self.agac, 1)
        duzen.addWidget(self.bilgi)
        duzen.addLayout(dugmeler)
        QShortcut(QKeySequence.Delete, self.agac, activated=self.kaldir)
        QShortcut(QKeySequence.Find, self, activated=self.arama.setFocus)
        self.doldur()
        self.arama.setFocus()

    def doldur(self):
        aranan = self.arama.text().strip().casefold()
        secili = self.secili()
        self.agac.clear()
        for yol in self.son.liste():
            if aranan and aranan not in yol.casefold():
                continue
            var = os.path.exists(yol)
            zaman = time.strftime("%d.%m.%Y %H:%M", time.localtime(os.path.getmtime(yol))) if var else "bulunamadı"
            ad = ("★ " if self.son.sabit_mi(yol) else "") + os.path.basename(yol)
            o = QTreeWidgetItem([ad, os.path.dirname(yol), zaman])
            o.setData(0, Qt.UserRole, yol)
            o.setToolTip(0, yol)
            o.setToolTip(1, yol)
            if not var:
                for s in range(3):
                    o.setForeground(s, Qt.gray)
            self.agac.addTopLevelItem(o)
            if secili and _ayni(secili, yol):
                self.agac.setCurrentItem(o)
        if self.agac.currentItem() is None and self.agac.topLevelItemCount():
            self.agac.setCurrentItem(self.agac.topLevelItem(0))
        n = len(self.son.liste())
        self.bilgi.setText(f"{n} belge · ★ sabitlenenler her zaman en üstte kalır, listeden düşmez."
                           if n else "Henüz açılan belge yok.")
        self._dugmeler()

    def secili(self):
        o = self.agac.currentItem()
        return o.data(0, Qt.UserRole) if o is not None else None

    def _dugmeler(self):
        yol = self.secili()
        for d in (self.d_ac, self.d_sabit, self.d_sil, self.d_klasor):
            d.setEnabled(yol is not None)
        self.d_sabit.setText("Sabitlemeyi Kaldır" if yol and self.son.sabit_mi(yol) else "Sabitle")
        self.d_temizle.setEnabled(bool(self.son.sabit_olmayanlar()))

    def ac(self):
        yol = self.secili()
        if yol is None:
            return
        if _ac_ya_da_sor(self.son, self._ac, yol, self):
            self.accept()
        else:
            self.doldur()

    def sabit_degistir(self):
        yol = self.secili()
        if yol:
            self.son.sabitle(yol, not self.son.sabit_mi(yol))
            self.doldur()

    def kaldir(self):
        yol = self.secili()
        if yol:
            self.son.sil(yol)
            self.doldur()

    def klasor(self):
        yol = self.secili()
        if yol:
            klasorde_goster(yol)

    def temizle(self):
        self.son.temizle()
        self.doldur()
