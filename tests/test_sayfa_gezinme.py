"""Araç çubuğundaki sayfa geçiş butonları (İlk / Önceki / Sonraki / Son)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from eaglepdf.ui import theme
from eaglepdf.ui.goruntuleyici import MOD_SUREKLI, MOD_TEK
from eaglepdf.ui.pencere import AnaPencere
from test_belge import pdf_yap


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    theme.apply(a)
    return a


@pytest.fixture
def pencere(app, tmp_path):
    p = AnaPencere(str(tmp_path / "ayar.ini"))
    p.show()
    yield p
    p.close()


def durum(p):
    return tuple(e.isEnabled() for e in (p.e_ilk_sayfa, p.e_onceki_sayfa, p.e_sonraki_sayfa, p.e_son_sayfa))


def test_butonlar_arac_cubugunda_ve_menude(pencere):
    eylemler = pencere.arac.actions()
    for e in (pencere.e_ilk_sayfa, pencere.e_onceki_sayfa, pencere.e_sonraki_sayfa, pencere.e_son_sayfa):
        assert e in eylemler
        assert e in pencere.m_gorunum.actions()
        assert not e.icon().isNull()
    # sıra: ilk, önceki ... sonraki, son
    sira = [eylemler.index(e) for e in (pencere.e_ilk_sayfa, pencere.e_onceki_sayfa,
                                         pencere.e_sonraki_sayfa, pencere.e_son_sayfa)]
    assert sira == sorted(sira)
    assert "Page Down" in pencere.e_sonraki_sayfa.toolTip()


def test_belge_yokken_kapali(pencere):
    assert durum(pencere) == (False, False, False, False)


def test_ileri_geri_gezinme(pencere, tmp_path, app):
    pencere.ac(pdf_yap(tmp_path / "a.pdf", 4))
    app.processEvents()
    g = pencere.goruntuleyici
    assert g.gecerli_sayfa == 0
    assert durum(pencere) == (False, False, True, True)

    pencere.e_sonraki_sayfa.trigger()
    assert g.gecerli_sayfa == 1 and pencere.sayfa_kutu.value() == 2
    assert durum(pencere) == (True, True, True, True)

    pencere.e_son_sayfa.trigger()
    assert g.gecerli_sayfa == 3 and pencere.sayfa_kutu.value() == 4
    assert durum(pencere) == (True, True, False, False)

    pencere.e_sonraki_sayfa.trigger()   # sonda kalır
    assert g.gecerli_sayfa == 3

    pencere.e_onceki_sayfa.trigger()
    assert g.gecerli_sayfa == 2
    pencere.e_ilk_sayfa.trigger()
    assert g.gecerli_sayfa == 0
    assert durum(pencere) == (False, False, True, True)


def test_tek_sayfa_modunda_da_calisir(pencere, tmp_path, app):
    pencere.ac(pdf_yap(tmp_path / "b.pdf", 3))
    pencere.e_tek.setChecked(True)
    pencere._gorunum_uygula()
    app.processEvents()
    g = pencere.goruntuleyici
    assert g.mod == MOD_TEK
    pencere.e_sonraki_sayfa.trigger()
    pencere.e_sonraki_sayfa.trigger()
    assert g.gecerli_sayfa == 2
    assert durum(pencere) == (True, True, False, False)
    pencere.e_surekli.setChecked(True)
    pencere._gorunum_uygula()
    assert g.mod == MOD_SUREKLI


def test_cift_sayfada_ikiser_atlar(pencere, tmp_path, app):
    pencere.ac(pdf_yap(tmp_path / "c.pdf", 5))
    pencere.e_cift.setChecked(True)
    pencere._gorunum_uygula()
    app.processEvents()
    g = pencere.goruntuleyici
    assert g.sutun == 2
    pencere.e_sonraki_sayfa.trigger()
    assert g.gecerli_sayfa == 2
    pencere.e_sonraki_sayfa.trigger()
    assert g.gecerli_sayfa == 4
    assert durum(pencere) == (True, True, False, False)   # 5. sayfa son ikilinin (tek başına) satırı
    pencere.e_onceki_sayfa.trigger()
    assert g.gecerli_sayfa == 2
    pencere.e_cift.setChecked(False)
    pencere._gorunum_uygula()


def test_tek_sayfalik_belgede_hepsi_kapali(pencere, tmp_path, app):
    pencere.ac(pdf_yap(tmp_path / "d.pdf", 1))
    app.processEvents()
    assert durum(pencere) == (False, False, False, False)


def test_sekme_degisince_durum_guncellenir(pencere, tmp_path, app):
    pencere.ac(pdf_yap(tmp_path / "e.pdf", 3))
    app.processEvents()
    pencere.e_son_sayfa.trigger()
    assert durum(pencere) == (True, True, False, False)
    pencere.ac(pdf_yap(tmp_path / "f.pdf", 3))
    app.processEvents()
    assert pencere.goruntuleyici.gecerli_sayfa == 0
    assert durum(pencere) == (False, False, True, True)
    pencere.sekme_gez(-1)
    app.processEvents()
    assert pencere.goruntuleyici.gecerli_sayfa == 2
    assert durum(pencere) == (True, True, False, False)
