"""Sayfa düzeni korunarak Word/Excel → PDF: Eagle Office paketindeki **Sözcük** (Word belgesi) ve **Tabcel** (Excel kitabı) ile.

Kullanıcı kararı (2026-11-24): Microsoft Office ve LibreOffice kullanılmaz; dönüştürme yalnızca paketin kendi uygulamalarıyla yapılır.
Sözcük/Tabcel pencere açmadan çağrılır (`Sozcuk.exe --pdf-yap <kaynak> <hedef>`, `Tabcel.exe --pdf-yap …`); çıktı, o uygulamada
"PDF Olarak Dışa Aktar" ile alınanla aynıdır. Kurulu değilse çağıran taraf yerleşik dönüştürücüye düşer.

Her şey bu bilgisayarda yapılır, ağa çıkılmaz. Uygulama ayrı bir süreçte çalışır: donarsa zaman aşımında ya da iptalde süreç
sonlandırılır. Kaynak dosya değişmez (yalnızca okunur).

Uygulamanın bulunması (sırayla):
1. Ortam değişkeni `EAGLE_SOZCUK` / `EAGLE_TABCEL` (exe yolu ya da komut; geliştirme ve testler için, ör. `python C:\\...\\main.py`),
2. paket düzeni: `<Eagle Office>\\EaglePDF\\EaglePDF.exe` yanında `<Eagle Office>\\Sözcük\\Sozcuk.exe`, `<Eagle Office>\\Tabcel\\Tabcel.exe`,
3. kurulumun yazdığı "Birlikte aç" kaydı: `Software\\Classes\\Applications\\Sozcuk.exe\\shell\\open\\command` (HKCU, sonra HKLM).
"""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .hatalar import BelgeHatasi

ZAMAN_ASIMI = 180.0   # saniye (büyük belge/yavaş makine için cömert)
_GIZLI = getattr(subprocess, "CREATE_NO_WINDOW", 0)

SOZCUK, TABCEL = "Sözcük", "Tabcel"
# (ortam değişkeni, paket alt klasörü, exe adı)
_UYGULAMALAR = {
    SOZCUK: ("EAGLE_SOZCUK", "Sözcük", "Sozcuk.exe"),
    TABCEL: ("EAGLE_TABCEL", "Tabcel", "Tabcel.exe"),
}
# Sözcük/Tabcel `--pdf-yap` çıkış kodları
_CIKIS_KODLARI = {
    2: "kullanım hatası",
    3: "belge açılamadı (bozuk ya da desteklenmeyen dosya olabilir)",
    4: "belge parolayla korunuyor",
    5: "yazdırılacak içerik yok (sayfalar boş)",
    6: "PDF yazılamadı (hedef klasöre yazma izni yok ya da disk dolu olabilir)",
}


class OfisYok(BelgeHatasi):
    """Bu tür için kullanılabilir Sözcük/Tabcel yok."""


@dataclass
class OfisDurumu:
    sozcuk: list[str] | None   # çalıştırma komutu (exe ya da [python, main.py])
    tabcel: list[str] | None

    def motorlar(self, tur: str) -> list[str]:
        """Bu tür ('word' | 'excel') için kullanılacak uygulama (en çok bir)."""
        if tur == "word" and self.sozcuk:
            return [SOZCUK]
        if tur == "excel" and self.tabcel:
            return [TABCEL]
        return []

    def komut(self, motor: str) -> list[str] | None:
        return self.sozcuk if motor == SOZCUK else self.tabcel if motor == TABCEL else None


def _kayit_defterinden(exe: str) -> str | None:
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


def uygulama_komutu(motor: str) -> list[str] | None:
    """Sözcük/Tabcel'i çalıştıracak komut ya da None (kurulu değil)."""
    degisken, klasor, exe = _UYGULAMALAR[motor]
    ortam = os.environ.get(degisken, "").strip()
    if ortam:
        return [ortam] if os.path.isfile(ortam) else [p.strip('"') for p in shlex.split(ortam, posix=False)]
    if getattr(sys, "frozen", False):   # paket düzeni: kardeş klasör
        aday = Path(sys.executable).resolve().parent.parent / klasor / exe
        if aday.is_file():
            return [str(aday)]
    yol = _kayit_defterinden(exe)
    return [yol] if yol else None


def durum() -> OfisDurumu:
    return OfisDurumu(uygulama_komutu(SOZCUK), uygulama_komutu(TABCEL))


def _agaci_sonlandir(surec: subprocess.Popen):
    try:
        subprocess.run(["taskkill", "/PID", str(surec.pid), "/T", "/F"], capture_output=True, timeout=15, creationflags=_GIZLI)
    except Exception:  # noqa: BLE001
        surec.kill()


def _calistir(komut: list[str], hedef: Path, zaman_asimi: float, iptal):
    """Komutu çalıştırır; `hedef` PDF oluşmazsa hata verir. Zaman aşımı/iptalde süreç (ve alt süreçleri) sonlandırılır."""
    # QT_QPA_PLATFORM=offscreen (testler/öz sınama) çocuğa geçmesin: o kipte Qt PDF'e yazı basmıyor (2026-11-24 ölçüldü).
    # Pencere zaten gösterilmez; yerel Windows eklentisi gerekli.
    ortam = {k: v for k, v in os.environ.items() if k.upper() != "QT_QPA_PLATFORM"}
    surec = subprocess.Popen(komut, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True,
                             creationflags=_GIZLI, encoding="utf-8", errors="replace", env=ortam)
    baslangic = time.monotonic()
    iptal_edildi = zaman_doldu = False
    try:
        while surec.poll() is None:
            if iptal and iptal():
                iptal_edildi = True
                break
            if time.monotonic() - baslangic > zaman_asimi:
                zaman_doldu = True
                break
            time.sleep(0.2)
        if iptal_edildi or zaman_doldu:
            _agaci_sonlandir(surec)
            from .donustur import Iptal
            if iptal_edildi:
                raise Iptal("İşlem iptal edildi.")
            raise BelgeHatasi(f"Dönüştürme {int(zaman_asimi)} sn içinde bitmedi.")
        cikti, hata = surec.communicate(timeout=10)
    finally:
        if surec.poll() is None:
            _agaci_sonlandir(surec)
    if surec.returncode != 0 or not hedef.exists() or hedef.stat().st_size == 0:
        ayrinti = _CIKIS_KODLARI.get(surec.returncode) or " ".join((hata or cikti or "").split())[:300]
        raise BelgeHatasi(f"Çıkış kodu {surec.returncode}" + (f": {ayrinti}" if ayrinti else ""))


def pdf_yap(tur: str, kaynak, hedef, iptal=None, zaman_asimi: float = ZAMAN_ASIMI) -> str:
    """`kaynak` Word/Excel dosyasını `hedef` PDF'e çevirir; kullanılan uygulamanın adını döndürür ('Sözcük' | 'Tabcel').
    Uygulama yoksa `OfisYok`, başarısızsa `BelgeHatasi` verir. `tur`: 'word' | 'excel'. `iptal`: True dönerse işlem iptal edilir
    (`donustur.Iptal`)."""
    kaynak, hedef = Path(kaynak).resolve(), Path(hedef).resolve()
    d = durum()
    motorlar = d.motorlar(tur)
    if not motorlar:
        raise OfisYok(f"Bu bilgisayarda {SOZCUK if tur == 'word' else TABCEL} bulunamadı.")
    motor = motorlar[0]
    if hedef.exists():
        hedef.unlink()
    try:
        _calistir([*d.komut(motor), "--pdf-yap", str(kaynak), str(hedef)], hedef, zaman_asimi, iptal)
    except BelgeHatasi as h:
        from .donustur import Iptal
        if isinstance(h, Iptal):
            raise
        raise BelgeHatasi(f"{motor}: {h}") from None
    except OSError as h:
        raise BelgeHatasi(f"{motor}: {h}") from None
    return motor
