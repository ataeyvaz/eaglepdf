"""Metin penceresinde büyük/küçük harf düzeni ve Türkçe baskı önizleme."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

from eaglepdf.core import harf_kurallari as hk
from eaglepdf.ui import theme
from eaglepdf.ui.dialoglar import MetinPenceresi
from eaglepdf.ui.pencere import AnaPencere
from test_belge import pdf_yap


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    theme.apply(a)
    return a


def test_kurallar_turkce():
    assert hk.to_upper("ığdır iğne") == "IĞDIR İĞNE"
    assert hk.transform("cAPS lOCK", hk.TERS) == "Caps Lock"
    assert hk.fix_sentence_starts("geldi. sonra gitti! vb. 3. sınıf... belki") == \
        ("Geldi. Sonra gitti! Vb. 3. sınıf... belki", 3)


def test_metin_penceresi_secim_ve_tumu(app):
    d = MetinPenceresi(None, "Metin", "bir iki üç")
    c = d.kutu.textCursor()
    c.setPosition(4)
    c.setPosition(7, QTextCursor.KeepAnchor)
    d.kutu.setTextCursor(c)
    d.harf_degistir(hk.BUYUK)
    assert d.metin() == "bir İKİ üç"
    d.kutu.undo()
    assert d.metin() == "bir iki üç"
    d.kutu.moveCursor(QTextCursor.End)                       # seçim yok → tüm metin
    d.harf_degistir(hk.BASLIK)
    assert d.metin() == "Bir İki Üç"
    d.kutu.setPlainText("tamam. sonra bakarız")
    d.cumle_baslarini_duzelt()
    assert d.metin() == "Tamam. Sonra bakarız"
    assert "2 cümle başı" in d.harf_bilgi.text()


def test_baski_onizleme(app, tmp_path):
    from eaglepdf.ui.baski_onizleme import OnizlemePenceresi
    from eaglepdf.ui.yazdir import sayfalari_yazdir
    p = AnaPencere(str(tmp_path / "ayar.ini"))
    p.show()
    p.ac(pdf_yap(tmp_path / "a.pdf", 3))
    app.processEvents()
    assert p.e_onizleme.isEnabled()
    d = OnizlemePenceresi(p, lambda pr: sayfalari_yazdir(p.belge, pr, [0, 1, 2]), yazdir=lambda: None)
    d.show()
    app.processEvents()
    d.onizleme.updatePreview()
    app.processEvents()
    assert d.sayfa_sayisi() == 3 and d.hata is None
    d.sayfaya_git(3)
    app.processEvents()
    assert d.sayfa_kutusu.value() == 3
    d.close()
    p.belge.degisti = False
    p.close()


def test_onizlemeden_yon_ve_kagit(app, tmp_path):
    from PySide6.QtGui import QPageLayout, QPageSize
    from PySide6.QtPrintSupport import QPrinter
    from eaglepdf.ui.baski_onizleme import OnizlemePenceresi
    from eaglepdf.ui.onizleme_duzeni import PdfDuzeni, uygula
    from eaglepdf.ui.yazdir import sayfalari_yazdir
    p = AnaPencere(str(tmp_path / "ayar.ini"))
    p.show()
    p.ac(pdf_yap(tmp_path / "a.pdf", 2))
    app.processEvents()
    yazici = QPrinter(QPrinter.ScreenResolution)
    d = OnizlemePenceresi(p, lambda pr: sayfalari_yazdir(p.belge, pr, [0, 1]), yazdir=lambda: None,
                          yazici=yazici, duzen=PdfDuzeni(p, yazici))
    d.show()
    app.processEvents()
    c = d.duzen_cubugu
    assert set(c.kutular) == {"yon", "kagit"}
    assert c.kutular["yon"].currentData() == "dikey" and c.kutular["kagit"].currentData() == "A4"
    c.sec("yon", "yatay")
    c.sec("kagit", "A3")
    app.processEvents()
    assert yazici.pageLayout().orientation() == QPageLayout.Landscape
    assert yazici.pageLayout().pageSize().id() == QPageSize.A3
    assert d.sayfa_sayisi() == 2 and d.hata is None and "yatay" in d.bilgi.text()
    assert p.belge.baski_duzeni == {"yon": "yatay", "kagit": "A3"}
    # sonraki yazdırma da aynı seçimle açılır
    yeni = QPrinter(QPrinter.HighResolution)
    uygula(yeni, p.belge.baski_duzeni)
    assert yeni.pageLayout().orientation() == QPageLayout.Landscape
    d.close()
    p.belge.degisti = False
    p.close()


def test_onizlemesiz_yazdirmada_yatay_sayfa_yatay_basilir(app, tmp_path, monkeypatch):
    """2026-12-29: önizleme açılmadan Yazdır'da yatay PDF dikey kâğıda küçültülerek basılıyordu (önizleme yataydı)."""
    import pymupdf
    from PySide6.QtGui import QPageLayout
    from eaglepdf.ui import pencere as pencere_mod
    yol = tmp_path / "yatay.pdf"
    d = pymupdf.open()
    d.new_page(width=842, height=595)
    d.save(yol)
    d.close()
    gorulen = []

    class SahtePencere:
        PrintPageRange = PrintCurrentPage = PrintSelection = 0

        def __init__(self, yazici, ust):
            gorulen.append(yazici.pageLayout().orientation())

        def __getattr__(self, ad):
            return lambda *a, **k: None

        def exec(self):
            return 0

    monkeypatch.setattr(pencere_mod, "QPrintDialog", SahtePencere)
    p = AnaPencere(str(tmp_path / "ayar.ini"))
    p.ac(str(yol))
    app.processEvents()
    p.yazdir()
    assert gorulen == [QPageLayout.Landscape]
    p.belge.degisti = False
    p.close()
