"""EaglePDF'in Eagle köprüsü bağlantıları (ortak modül: `eagle_kopru.py`, tek kaynağı eagle-office/kopru).

- "Bu Sayfayı Resim Olarak Tabcel'e / Sözcük'e Gönder": gösterilen sayfa 150 dpi PNG olarak köprünün geçici klasörüne yazılır ve
  açık Tabcel kitabının etkin hücresine / Sözcük belgesinin imleç konumuna eklenir (taranmış tapu, belge görüntüsü; ekran alıntısı
  gerekmez). Uygulama kapalıysa açılır.
- Komut çubuğu (Ctrl+Shift+P): pencerenin bütün komutları + bu gönderme komutları.
(EaglePDF'e gelen "PDF'i EaglePDF'te aç" istekleri komut satırından ve var olan tek pencere düzeninden geçer.)
"""
from __future__ import annotations

import weakref

from . import eagle_kopru as kopru

HEDEFLER = (kopru.TABCEL, kopru.SOZCUK)
DPI = 150


def sayfa_resmi(pencere):
    """Gösterilen sayfanın PNG kopyası (köprü geçici klasörü) ya da None (belge yok)."""
    belge = pencere.belge
    if belge is None:
        return None
    indeks = pencere.goruntuleyici.gecerli_sayfa
    ad = (belge.yol.stem if belge.yol else "Belge") + f" - sayfa {indeks + 1}.png"
    yol = kopru.gecici_dosya(ad)
    pix = belge._doc[indeks].get_pixmap(dpi=DPI, alpha=False)
    pix.save(str(yol))
    return yol


def gonder(pencere, ad: str) -> bool:
    from .. import APP_NAME
    if pencere.belge is None:
        return False
    if not kopru.kurulu_mu(ad):
        pencere.statusBar().showMessage(f"{ad} bu bilgisayarda bulunamadı.", 6000)
        return False
    try:
        yol = sayfa_resmi(pencere)
    except Exception as hata:  # noqa: BLE001 — bozuk sayfa: ileti göster
        pencere.statusBar().showMessage(f"Sayfa resme çevrilemedi: {hata}", 8000)
        return False
    pencere.statusBar().showMessage(f"Sayfa {ad}'e gönderiliyor…", 8000)

    def bitti(sonuc, pr=weakref.ref(pencere)):
        p = pr()
        if p is not None:
            p.statusBar().showMessage(sonuc["ileti"] or ("Gönderildi." if sonuc["tamam"] else "Gönderilemedi."), 8000)
    kopru.ekle_gonder(ad, "resim", yol, APP_NAME, bitti, dosya_adi=yol.name)
    return True


def paket_komutlari(pencere) -> list:
    if pencere.belge is None:
        return []
    return [(f"Bu Sayfayı Resim Olarak {ad}'e Gönder", lambda a=ad: gonder(pencere, a))
            for ad in HEDEFLER if kopru.kurulu_mu(ad)]


def kur(pencere, menu) -> None:
    """Sayfa menüsüne "Resim Olarak Gönder" alt menüsü ve pencereye Ctrl+Shift+P."""
    alt = menu.addMenu("Sayfayı Resim Olarak Gönder")

    def hazirla():
        alt.clear()
        for ad in HEDEFLER:
            e = alt.addAction(f"{ad}'e Gönder", lambda a=ad: gonder(pencere, a))
            e.setEnabled(pencere.belge is not None and kopru.kurulu_mu(ad))
    alt.aboutToShow.connect(hazirla)
    hazirla()
    pencere.e_komut_cubugu = kopru.komut_cubugu_kisayolu(pencere, lambda: paket_komutlari(pencere))
    return alt
