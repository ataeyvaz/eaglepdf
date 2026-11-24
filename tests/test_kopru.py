"""Eagle köprüsü (EaglePDF tarafı): sayfayı resim olarak Tabcel'e / Sözcük'e gönder, komut çubuğu (Ctrl+Shift+P)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from eaglepdf.ui import eagle_kopru as kopru
from eaglepdf.ui import kopru_baglanti as kb
from eaglepdf.ui import theme
from eaglepdf.ui.pencere import AnaPencere
from test_belge import pdf_yap


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    theme.apply(a)
    return a


@pytest.fixture
def pencere(app, tmp_path, monkeypatch):
    monkeypatch.setattr(kopru, "gecici_kok", lambda: tmp_path / "EagleKopru")
    monkeypatch.setattr(kopru, "kurulu_mu", lambda ad: True)
    giden = []
    monkeypatch.setattr(kopru, "ekle_gonder", lambda ad, tur, dosya, kaynak, geri=None, **ek: giden.append(
        (ad, tur, str(dosya), kaynak, ek)))
    p = AnaPencere(str(tmp_path / "ayar.ini"))
    p.show()
    p.giden = giden
    yield p
    p.close()


def test_sayfayi_resim_olarak_gonderir(pencere, tmp_path, app):
    pencere.ac(pdf_yap(tmp_path / "tapu.pdf", 3))
    app.processEvents()
    pencere.e_sonraki_sayfa.trigger()
    assert kb.gonder(pencere, kopru.TABCEL)
    (ad, tur, dosya, kaynak, ek), = pencere.giden
    assert (ad, tur, kaynak) == (kopru.TABCEL, "resim", "EaglePDF") and ek == {"dosya_adi": "tapu - sayfa 2.png"}
    assert kopru.kopru_dosyasi_mi(dosya)
    with Image.open(dosya) as g:                                    # A4 → 150 dpi ≈ 1240 × 1754
        assert abs(g.size[0] - 1240) < 5 and abs(g.size[1] - 1754) < 5


def test_belge_yokken(pencere):
    assert not kb.gonder(pencere, kopru.SOZCUK) and kb.paket_komutlari(pencere) == []
    assert all(not a.isEnabled() for a in pencere.m_kopru.actions())


def test_menu_ve_komut_cubugu(pencere, tmp_path, app):
    pencere.ac(pdf_yap(tmp_path / "a.pdf", 1))
    app.processEvents()
    pencere.m_kopru.aboutToShow.emit()
    assert [a.text() for a in pencere.m_kopru.actions()] == ["Tabcel'e Gönder", "Sözcük'e Gönder"]
    assert pencere.e_komut_cubugu.shortcut().toString() == "Ctrl+Shift+P"
    d = kopru.komut_cubugu_ac(pencere, kb.paket_komutlari(pencere))
    metinler = [d.liste.item(i).text() for i in range(d.liste.count())]
    assert "Eagle Office › Bu Sayfayı Resim Olarak Sözcük'e Gönder" in metinler
    assert any("Farklı Kaydet" in t for t in metinler)
    d.kutu.setText("sözcük")
    d.calistir()
    for _ in range(20):
        app.processEvents()
        if pencere.giden:
            break
    assert pencere.giden and pencere.giden[0][0] == kopru.SOZCUK
