"""Eagle köprüsü: Eagle Office uygulamalarının (Sözcük, Tabcel, EaglePDF, EagleViewer) birbirini çağırması.

!!! TEK KAYNAK: eagle-office/kopru/eagle_kopru.py — uygulamalardaki kopyalar `eagle-office/kopru/esitle.py` ile yazılır,
!!! kopyada değişiklik yapmayın (eşitleme denetimi farkı yakalar).

Neler var:
- **Bulma:** `uygulama_komutu(ad)` → çalıştırma komutu ya da None (kurulu değil). Sırayla: ortam değişkeni `EAGLE_<AD>`
  (geliştirme/test; exe yolu ya da `"python" "main.py"`), paket düzeni (bu exe'nin klasörünün kardeşi:
  `<Eagle Office>\\Tabcel\\Tabcel.exe`), kurulumun yazdığı "Birlikte aç" kaydı (`Software\\Classes\\Applications\\<exe>`).
- **Mesajlaşma:** her uygulama açıkken `KopruSunucu` ile yerel bir kanal dinler (Windows'ta adlandırılmış boru; ağa çıkmaz,
  yalnızca bu kullanıcı erişir). Mesaj tek satır JSON: `{"komut": "ac"|"ekle"|"durum", ...}`; yanıt tek satır JSON
  `{"tamam": bool, "ileti": str}`. `istek_gonder(...)` uygulama kapalıysa onu başlatır ve kanal açılana dek bekler
  (arayüz donmaz; sonuç geri çağırmayla gelir).
- **Geçici dosyalar:** içerik dosyayla taşınır (resim PNG, tablo HTML, belge PDF). `gecici_dosya()` her iş için ayrı bir klasör
  açar (`%TEMP%\\EagleKopru\\<rastgele>\\`); 2 günden eski klasörler `eski_gecicileri_temizle()` ile silinir.
  `kopru_dosyasi_mi(yol)`: dosya köprünün düzenlemeye verdiği bir dosya mı (EagleViewer bunları sormadan yerine kaydeder).
- **Dosya izleme:** `DosyaIzleyici` dosyanın değiştirilme zamanı/boyutu değişince haber verir ("Düzenle ve geri getir").
- **Komut çubuğu:** `KomutCubugu` (Ctrl+Shift+P) — pencerenin bütün komutları + paketteki diğer uygulamalara gönderme komutları.

Kurallar: ağ yok; yalnızca arayüz katmanında kullanılır (çekirdekler Qt'siz kalır); gelen mesajdaki yollar mutlak ve var olan
dosya olmalı, boyut sınırlı; kullanıcı belgesine yapılan ekleme tek geri al adımıdır (uygulamanın işi).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QDir, QLockFile, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtNetwork import QLocalServer, QLocalSocket

KOPRU_SURUMU = "1.0"

SOZCUK, TABCEL, EAGLEPDF, EAGLEVIEWER = "Sözcük", "Tabcel", "EaglePDF", "EagleViewer"
# ad → (ortam değişkeni, paket alt klasörü, exe adı)
UYGULAMALAR = {
    SOZCUK: ("EAGLE_SOZCUK", "Sözcük", "Sozcuk.exe"),
    TABCEL: ("EAGLE_TABCEL", "Tabcel", "Tabcel.exe"),
    EAGLEPDF: ("EAGLE_EAGLEPDF", "EaglePDF", "EaglePDF.exe"),
    EAGLEVIEWER: ("EAGLE_EAGLEVIEWER", "EagleViewer", "EagleViewer.exe"),
}
KOMUTLAR = ("ac", "ekle", "durum")
EN_COK_MESAJ = 64 * 1024                 # bayt
EN_COK_DOSYA = 200 * 1024 * 1024         # ekle/ac ile gelen dosyanın üst sınırı
BASLATMA_BEKLEME = 45.0                  # sn: kapalı uygulamanın açılıp kanalı dinlemesi (soğuk açılış, yavaş disk)
_GIZLI = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# =============================================================================
# Bulma ve başlatma
# =============================================================================

def _kayit_defterinden(exe: str) -> Optional[str]:
    if sys.platform != "win32":
        return None
    import winreg
    for kok in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(kok, rf"Software\Classes\Applications\{exe}\shell\open\command") as k:
                deger = str(winreg.QueryValueEx(k, "")[0]).strip()
        except OSError:
            continue
        yol = deger.split('"')[1] if deger.startswith('"') else deger.split(" ")[0]
        if yol and os.path.isfile(yol):
            return yol
    return None


def uygulama_komutu(ad: str) -> Optional[list]:
    """Uygulamayı çalıştıracak komut (liste) ya da None (kurulu değil)."""
    degisken, klasor, exe = UYGULAMALAR[ad]
    ortam = os.environ.get(degisken, "").strip()
    if ortam:
        return [ortam] if os.path.isfile(ortam) else [p.strip('"') for p in shlex.split(ortam, posix=False)]
    if getattr(sys, "frozen", False):   # paket düzeni: kardeş klasör
        aday = Path(sys.executable).resolve().parent.parent / klasor / exe
        if aday.is_file():
            return [str(aday)]
    yol = _kayit_defterinden(exe)
    return [yol] if yol else None


def kurulu_mu(ad: str) -> bool:
    return uygulama_komutu(ad) is not None


def baslat(ad: str, argumanlar: tuple = ()) -> bool:
    """Uygulamayı ayrı süreç olarak başlatır (bu süreç kapansa da açık kalır). False: kurulu değil/başlatılamadı."""
    komut = uygulama_komutu(ad)
    if not komut:
        return False
    # QT_QPA_PLATFORM=offscreen (testler) yeni uygulamaya geçmesin
    ortam = {k: v for k, v in os.environ.items() if k.upper() != "QT_QPA_PLATFORM"}
    bayrak = 0
    if sys.platform == "win32":
        bayrak = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen([*komut, *[str(a) for a in argumanlar]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=bayrak, close_fds=True, env=ortam)
    except OSError:
        return False
    return True


def ac(ad: str, yol) -> bool:
    """Dosyayı `ad` uygulamasında açar. Uygulamaların hepsi komut satırından dosya alır; açık olan örnek varsa (tek
    örnek/köprü) dosya ona gider. False: uygulama kurulu değil."""
    return baslat(ad, (str(Path(yol).resolve()),))


# =============================================================================
# Geçici dosyalar
# =============================================================================

def gecici_kok() -> Path:
    return Path(tempfile.gettempdir()) / "EagleKopru"


def gecici_dosya(ad: str) -> Path:
    """Bu iş için yeni boş klasörde `ad` adlı dosyanın yolu (dosya oluşturulmaz). Ad, Windows'ta geçersiz karakterlerden arınır."""
    temiz = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", ad).strip(" .") or "dosya"
    klasor = gecici_kok() / uuid.uuid4().hex[:12]
    klasor.mkdir(parents=True, exist_ok=True)
    return klasor / temiz


def kopru_dosyasi_mi(yol) -> bool:
    try:
        Path(yol).resolve().relative_to(gecici_kok().resolve())
        return True
    except (ValueError, OSError):
        return False


def eski_gecicileri_temizle(gun: float = 2.0) -> int:
    """`gun`den eski iş klasörlerini siler (açık bir düzenleme o kadar sürmez). Silinen klasör sayısı."""
    kok = gecici_kok()
    if not kok.is_dir():
        return 0
    sinir = time.time() - gun * 86400
    sayi = 0
    for k in kok.iterdir():
        try:
            if k.is_dir() and k.stat().st_mtime < sinir:
                shutil.rmtree(k, ignore_errors=True)
                sayi += 1
        except OSError:
            continue
    return sayi


# =============================================================================
# Mesajlaşma
# =============================================================================

def sunucu_adi(ad: str) -> str:
    """Uygulamaya ve kullanıcıya özel kanal adı."""
    kullanici = re.sub(r"[^A-Za-z0-9_.-]", "_", os.environ.get("USERNAME") or os.environ.get("USER") or "kullanici")
    uygulama = re.sub(r"[^A-Za-z0-9]", "", ad.replace("ö", "o").replace("ü", "u"))
    return f"EagleKopru-{uygulama}-{kullanici}"


def mesaj_dogrula(veri) -> Optional[dict]:
    """Gelen mesajı süzer: bilinmeyen komut, göreli/var olmayan/çok büyük dosya → None."""
    if not isinstance(veri, dict) or veri.get("komut") not in KOMUTLAR:
        return None
    temiz = {"komut": veri["komut"]}
    for anahtar in ("tur", "kaynak", "dosya_adi"):
        deger = veri.get(anahtar)
        if isinstance(deger, str) and len(deger) <= 200:
            temiz[anahtar] = deger
    if veri["komut"] in ("ac", "ekle"):
        yol = veri.get("dosya")
        if not (isinstance(yol, str) and 0 < len(yol) <= 4096 and os.path.isabs(yol) and os.path.isfile(yol)):
            return None
        if os.path.getsize(yol) > EN_COK_DOSYA:
            return None
        temiz["dosya"] = yol
    return temiz


class KopruSunucu(QObject):
    """Uygulamanın köprü kanalı. `isleyici(mesaj) -> (tamam, ileti)` her geçerli mesaj için ana iş parçacığında çağrılır.
    Aynı uygulamanın ikinci örneği kanalı dinlemez (dosya kilidi); mesajlar ilk örneğe gider."""

    def __init__(self, ad: str, isleyici: Callable[[dict], tuple], parent=None, kanal: Optional[str] = None):
        super().__init__(parent)
        self.ad = ad
        self.kanal = kanal or sunucu_adi(ad)
        self.isleyici = isleyici
        self._sunucu: Optional[QLocalServer] = None
        self._kilit: Optional[QLockFile] = None
        self._tamponlar: dict = {}

    @property
    def calisiyor(self) -> bool:
        return self._sunucu is not None and self._sunucu.isListening()

    def baslat(self) -> bool:
        if self.calisiyor:
            return True
        kilit = QLockFile(os.path.join(QDir.tempPath(), f"{self.kanal}.lock"))
        if not kilit.tryLock(0):
            return False
        sunucu = QLocalServer(self)
        sunucu.setSocketOptions(QLocalServer.UserAccessOption)
        QLocalServer.removeServer(self.kanal)
        if not sunucu.listen(self.kanal):
            sunucu.deleteLater()
            kilit.unlock()
            return False
        self._kilit = kilit
        sunucu.newConnection.connect(self._yeni_baglanti)
        self._sunucu = sunucu
        return True

    def durdur(self):
        if self._sunucu is not None:
            self._sunucu.close()
            self._sunucu.deleteLater()
            self._sunucu = None
        if self._kilit is not None:
            self._kilit.unlock()
            self._kilit = None
        for s in list(self._tamponlar):
            s.abort()
        self._tamponlar.clear()

    def _yeni_baglanti(self):
        while self._sunucu is not None and self._sunucu.hasPendingConnections():
            soket = self._sunucu.nextPendingConnection()
            self._tamponlar[soket] = bytearray()
            soket.readyRead.connect(lambda s=soket: self._oku(s))
            soket.disconnected.connect(lambda s=soket: self._kapandi(s))

    def _oku(self, soket):
        tampon = self._tamponlar.get(soket)
        if tampon is None:
            return
        tampon += bytes(soket.readAll())
        if len(tampon) > EN_COK_MESAJ:
            self._tamponlar.pop(soket, None)
            soket.abort()
            return
        if b"\n" in tampon:
            self._tamponlar.pop(soket, None)
            self._isle(soket, bytes(tampon).split(b"\n", 1)[0])

    def _kapandi(self, soket):
        self._tamponlar.pop(soket, None)
        soket.deleteLater()

    def _isle(self, soket, ham: bytes):
        try:
            mesaj = mesaj_dogrula(json.loads(ham.decode("utf-8")))
        except (ValueError, UnicodeDecodeError):
            mesaj = None
        if mesaj is None:
            yanit = {"tamam": False, "ileti": "Geçersiz istek."}
        elif mesaj["komut"] == "durum":
            yanit = {"tamam": True, "ileti": self.ad, "surum": KOPRU_SURUMU}
        else:
            try:
                tamam, ileti = self.isleyici(mesaj)
            except Exception as hata:  # noqa: BLE001 — uygulama hatası kanalı düşürmesin
                tamam, ileti = False, f"{type(hata).__name__}: {hata}"
            yanit = {"tamam": bool(tamam), "ileti": str(ileti or "")}
        if soket.state() == QLocalSocket.ConnectedState:
            soket.write(json.dumps(yanit, ensure_ascii=False).encode("utf-8") + b"\n")
            soket.flush()


_ACIK_ISTEKLER: set = set()   # sonuç gelene dek istekler çöp toplanmasın


class KopruIstegi(QObject):
    """Tek bir mesajı gönderir; kanal yoksa (ve `baslatsin`) uygulamayı başlatıp açılmasını bekler. Bitince
    `bitti(dict)` yayar: {"tamam": bool, "ileti": str}. Ana iş parçacığında, arayüzü dondurmadan çalışır."""
    bitti = Signal(dict)

    def __init__(self, ad: str, mesaj: dict, baslatsin: bool = True, bekleme: float = BASLATMA_BEKLEME,
                 kanal: Optional[str] = None, parent=None):
        super().__init__(parent)
        self.ad, self.mesaj, self.baslatsin, self.bekleme = ad, mesaj, baslatsin, bekleme
        self.kanal = kanal or sunucu_adi(ad)
        self._soket: Optional[QLocalSocket] = None
        self._tampon = bytearray()
        self._baslatildi = False
        self._son = 0.0
        self._bitti = False
        self._zamanlayici = QTimer(self)
        self._zamanlayici.setSingleShot(True)
        self._zamanlayici.timeout.connect(self._dene)

    def baslat(self):
        _ACIK_ISTEKLER.add(self)
        self._son = time.monotonic() + self.bekleme
        self._dene()

    def _bitir(self, tamam: bool, ileti: str):
        if self._bitti:
            return
        self._bitti = True
        self._zamanlayici.stop()
        if self._soket is not None:
            self._soket.abort()
            self._soket.deleteLater()
            self._soket = None
        self.bitti.emit({"tamam": tamam, "ileti": ileti})
        _ACIK_ISTEKLER.discard(self)
        self.deleteLater()

    def _dene(self):
        if self._bitti:
            return
        soket = QLocalSocket(self)
        soket.connectToServer(self.kanal)
        if soket.waitForConnected(300):
            self._soket = soket
            soket.readyRead.connect(self._oku)
            soket.disconnected.connect(lambda: self._bitir(False, f"{self.ad} isteği yanıtlamadan bağlantıyı kapattı."))
            soket.write(json.dumps(self.mesaj, ensure_ascii=False).encode("utf-8") + b"\n")
            soket.flush()
            self._zamanlayici.timeout.disconnect()
            self._zamanlayici.timeout.connect(lambda: self._bitir(False, f"{self.ad} yanıt vermedi."))
            self._zamanlayici.start(60_000)   # kullanıcı soru penceresi açık tutabilir: cömert
            return
        soket.deleteLater()
        if not self._baslatildi:
            if not self.baslatsin:
                self._bitir(False, f"{self.ad} açık değil.")
                return
            if not baslat(self.ad):
                self._bitir(False, f"{self.ad} bu bilgisayarda bulunamadı.")
                return
            self._baslatildi = True
        if time.monotonic() > self._son:
            self._bitir(False, f"{self.ad} açılamadı ya da yanıt vermedi.")
            return
        self._zamanlayici.start(300)

    def _oku(self):
        if self._soket is None:
            return
        self._tampon += bytes(self._soket.readAll())
        if b"\n" not in self._tampon:
            return
        try:
            yanit = json.loads(bytes(self._tampon).split(b"\n", 1)[0].decode("utf-8"))
            tamam, ileti = bool(yanit.get("tamam")), str(yanit.get("ileti", ""))
        except (ValueError, UnicodeDecodeError, AttributeError):
            tamam, ileti = False, "Yanıt anlaşılamadı."
        self._bitir(tamam, ileti)


def istek_gonder(ad: str, mesaj: dict, geri: Optional[Callable[[dict], None]] = None, baslatsin: bool = True,
                 kanal: Optional[str] = None, bekleme: float = BASLATMA_BEKLEME) -> KopruIstegi:
    """Mesajı `ad` uygulamasına gönderir (gerekirse başlatır); sonuç `geri(sonuc)` ile gelir."""
    istek = KopruIstegi(ad, mesaj, baslatsin, bekleme, kanal)
    if geri is not None:
        istek.bitti.connect(geri)
    istek.baslat()
    return istek


def ekle_gonder(ad: str, tur: str, dosya, kaynak: str, geri=None, **ek) -> KopruIstegi:
    """İçeriği (`tur`: 'resim' | 'html') `ad` uygulamasındaki açık belgeye ekletir."""
    return istek_gonder(ad, {"komut": "ekle", "tur": tur, "dosya": str(Path(dosya).resolve()), "kaynak": kaynak, **ek}, geri)


# =============================================================================
# Dosya izleme ("düzenle ve geri getir")
# =============================================================================

class DosyaIzleyici(QObject):
    """Dosyanın değiştirilme zamanı ve boyutunu yoklar; değişip yazma bitince (iki yoklamada aynı) `degisti(yol)` yayar.
    QFileSystemWatcher yerine yoklama: programlar çoğu zaman geçici dosyaya yazıp yerine koyar, izleyici o an kopar."""
    degisti = Signal(str)

    def __init__(self, yol, aralik_ms: int = 700, parent=None):
        super().__init__(parent)
        self.yol = str(yol)
        self._son = self._damga()
        self._aday = None
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._yokla)
        self._zamanlayici.start(aralik_ms)

    def _damga(self):
        try:
            d = os.stat(self.yol)
            return (d.st_mtime_ns, d.st_size)
        except OSError:
            return None

    def _yokla(self):
        simdi = self._damga()
        if simdi is None or simdi == self._son:
            self._aday = None
            return
        if simdi != self._aday:   # yazma sürüyor olabilir: bir yoklama daha bekle
            self._aday = simdi
            return
        self._son, self._aday = simdi, None
        self.degisti.emit(self.yol)

    def durdur(self):
        self._zamanlayici.stop()


# =============================================================================
# Komut çubuğu (Ctrl+Shift+P)
# =============================================================================

_TR_KUCUK = str.maketrans({"I": "ı", "İ": "i"})


def _sade(metin: str) -> str:
    """Arama için: Türkçe küçük harf, & (kısayol işareti) ve üç nokta atılır."""
    metin = metin.replace("&&", "\0").replace("&", "").replace("\0", "&").replace("…", "").replace("...", "")
    return metin.translate(_TR_KUCUK).lower().strip()


def eslesir(sorgu: str, metin: str) -> bool:
    """Sorgunun her kelimesi metinde (sırasız) geçiyorsa."""
    m = _sade(metin)
    return all(k in m for k in _sade(sorgu).split())


def pencere_komutlari(pencere) -> list:
    """Penceredeki etkin, metinli bütün QAction'lar → [(etiket, eylem)] (menü yolu etiketin başında; aynı metin bir kez)."""
    from PySide6.QtWidgets import QMenu
    sonuc, gorulen = [], set()

    def yol(eylem) -> str:
        parcalar = []
        for w in eylem.associatedObjects() if hasattr(eylem, "associatedObjects") else []:
            if isinstance(w, QMenu) and w.title():
                parcalar.append(w.title().replace("&", ""))
                ust = w.menuAction().associatedObjects() if hasattr(w.menuAction(), "associatedObjects") else []
                for u in ust:
                    if isinstance(u, QMenu) and u.title():
                        parcalar.insert(0, u.title().replace("&", ""))
                        break
                break
        return " › ".join(parcalar)

    for eylem in pencere.findChildren(QAction):
        metin = eylem.text().replace("&&", "\0").replace("&", "").replace("\0", "&").strip()
        if not metin or eylem.isSeparator() or eylem.menu() is not None:
            continue
        on = yol(eylem)
        etiket = f"{on} › {metin}" if on else metin
        if etiket in gorulen:
            continue
        gorulen.add(etiket)
        sonuc.append((etiket, eylem))
    sonuc.sort(key=lambda e: _sade(e[0]))
    return sonuc


def komut_cubugu_ac(pencere, ek_komutlar: Optional[list] = None):
    """Komut çubuğunu açar. `ek_komutlar`: [(etiket, çağrılabilir)] (paketin diğer uygulamalarına gönderme vb.).
    Seçilen komut pencere kapandıktan sonra çalıştırılır. Döner: pencere (testler için)."""
    from PySide6.QtWidgets import QDialog, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

    ogeler = [(etiket, (lambda e=e: e.trigger()), e) for etiket, e in pencere_komutlari(pencere)]
    ogeler = [(f"{PAKET_KOMUT_ONEKI}{etiket}", cagri, None) for etiket, cagri in (ek_komutlar or [])] + ogeler

    d = QDialog(pencere)
    d.setWindowTitle("Komut Çubuğu")
    d.setObjectName("eagleKomutCubugu")
    d.resize(560, 420)
    kutu = QLineEdit(d)
    kutu.setPlaceholderText("Komut yazın… (ör. “pdf”, “resim”, “gönder”)  ·  Enter: çalıştır  ·  Esc: kapat")
    liste = QListWidget(d)
    duzen = QVBoxLayout(d)
    duzen.addWidget(kutu)
    duzen.addWidget(liste)
    d.secilen = None

    def doldur():
        liste.clear()
        for etiket, cagri, eylem in ogeler:
            if eylem is not None and not eylem.isEnabled():
                continue
            if eslesir(kutu.text(), etiket):
                o = QListWidgetItem(etiket)
                if eylem is not None and not eylem.shortcut().isEmpty():
                    o.setText(f"{etiket}    ({eylem.shortcut().toString(QKeySequence.NativeText)})")
                o.setData(Qt.UserRole, cagri)
                liste.addItem(o)
        if liste.count():
            liste.setCurrentRow(0)

    def calistir():
        o = liste.currentItem()
        if o is None:
            return
        d.secilen = o.data(Qt.UserRole)
        d.accept()

    def tus(olay, eski=kutu.keyPressEvent):
        if olay.key() in (Qt.Key_Down, Qt.Key_Up, Qt.Key_PageDown, Qt.Key_PageUp):
            liste.keyPressEvent(olay)
        elif olay.key() in (Qt.Key_Return, Qt.Key_Enter):
            calistir()
        else:
            eski(olay)

    kutu.keyPressEvent = tus
    kutu.textChanged.connect(doldur)
    liste.itemActivated.connect(lambda _o: calistir())
    d.doldur, d.kutu, d.liste, d.calistir = doldur, kutu, liste, calistir
    doldur()
    d.finished.connect(lambda sonuc: QTimer.singleShot(0, d.secilen) if sonuc and d.secilen else None)
    d.open()
    kutu.setFocus()
    return d


PAKET_KOMUT_ONEKI = "Eagle Office › "


def komut_cubugu_kisayolu(pencere, ek_komutlar: Optional[Callable[[], list]] = None) -> QAction:
    """Pencereye Ctrl+Shift+P eylemini ekler. `ek_komutlar`: o anki paket komutlarını veren çağrılabilir."""
    eylem = QAction("Komut Çubuğu…", pencere)
    eylem.setObjectName("eagleKomutCubuguEylemi")
    eylem.setShortcut(QKeySequence("Ctrl+Shift+P"))
    eylem.setShortcutContext(Qt.WindowShortcut)
    eylem.triggered.connect(lambda: komut_cubugu_ac(pencere, ek_komutlar() if ek_komutlar else None))
    pencere.addAction(eylem)
    return eylem
