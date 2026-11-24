"""Sayfa düzeni korunarak Word/Excel → PDF (Eagle Office: Sözcük / Tabcel `--pdf-yap`). Microsoft Office/LibreOffice kullanılmaz.
Sahte uygulamayla davranış testleri + makinede Sözcük/Tabcel kaynak klasörü varsa gerçek deneme."""
import sys
from pathlib import Path

import pymupdf
import pytest

from eaglepdf.core import donustur, ofis
from eaglepdf.core.hatalar import BelgeHatasi

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows'a özgü (taskkill, .cmd)")

MASAUSTU = Path(__file__).resolve().parents[2]


def ornek_pdf(yol):
    d = pymupdf.open()
    d.new_page().insert_text((72, 100), "Sahte motor çıktısı", fontname="helv")
    d.save(yol)
    d.close()
    return yol


def sahte_uygulama(klasor, govde: str):
    """Sozcuk.exe/Tabcel.exe yerine geçen .cmd: `--pdf-yap <kaynak> <hedef>` alır; gövde %2 (kaynak) ve %3 (hedef) kullanabilir."""
    yol = klasor / "sahte uygulama.cmd"
    yol.write_text('@echo off\r\nif not "%~1"=="--pdf-yap" exit /b 2\r\n' + govde, encoding="utf-8")
    return [str(yol)]


def docx_yap(yol, metin="Merhaba dünya"):
    import docx
    d = docx.Document()
    d.add_heading("Başlık ışık şğ", 1)
    d.add_paragraph(metin)
    d.save(yol)
    return yol


def yalniz(monkeypatch, sozcuk=None, tabcel=None):
    monkeypatch.setattr(ofis, "durum", lambda: ofis.OfisDurumu(sozcuk, tabcel))


def test_motor_secimi():
    d = ofis.OfisDurumu(["s.exe"], ["t.exe"])
    assert d.motorlar("word") == ["Sözcük"] and d.motorlar("excel") == ["Tabcel"]
    assert d.komut("Sözcük") == ["s.exe"] and d.komut("Tabcel") == ["t.exe"]
    assert ofis.OfisDurumu(None, None).motorlar("word") == []
    assert ofis.OfisDurumu(["s.exe"], None).motorlar("excel") == []


def test_microsoft_office_ve_libreoffice_kullanilmaz():
    kod = Path(ofis.__file__).read_text(encoding="utf-8").split('"""', 2)[2]   # belge dizesi dışındaki kod
    for yasak in ("ComObject", "Word.Application", "Excel.Application", "WINWORD", "soffice", "powershell"):
        assert yasak not in kod, yasak


def test_bulma_ortam_degiskeni(monkeypatch, tmp_path):
    exe = tmp_path / "Sozcuk.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("EAGLE_SOZCUK", str(exe))
    assert ofis.uygulama_komutu("Sözcük") == [str(exe)]
    monkeypatch.setenv("EAGLE_TABCEL", '"C:\\Program Files\\Py\\python.exe" "C:\\a b\\main.py"')
    assert ofis.uygulama_komutu("Tabcel") == ["C:\\Program Files\\Py\\python.exe", "C:\\a b\\main.py"]


def test_bulma_paket_duzeni(monkeypatch, tmp_path):
    for d, exe in (("EaglePDF", "EaglePDF.exe"), ("Sözcük", "Sozcuk.exe"), ("Tabcel", "Tabcel.exe")):
        (tmp_path / d).mkdir()
        (tmp_path / d / exe).write_bytes(b"")
    monkeypatch.delenv("EAGLE_SOZCUK", raising=False)
    monkeypatch.delenv("EAGLE_TABCEL", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "EaglePDF" / "EaglePDF.exe"))
    assert ofis.uygulama_komutu("Sözcük") == [str(tmp_path / "Sözcük" / "Sozcuk.exe")]
    assert ofis.uygulama_komutu("Tabcel") == [str(tmp_path / "Tabcel" / "Tabcel.exe")]


def test_uygulama_yoksa_yerlesik_donusturucuye_duser(tmp_path, monkeypatch):
    yalniz(monkeypatch)
    docx_yap(tmp_path / "a.docx")
    pdf, ileti = donustur.ofisle_pdf("word", tmp_path / "a.docx", tmp_path / "o")
    assert "Sözcük bulunamadı" in ileti and "Merhaba dünya" in pymupdf.open(pdf)[0].get_text()
    with pytest.raises(ofis.OfisYok):
        ofis.pdf_yap("word", tmp_path / "a.docx", tmp_path / "x.pdf")


def test_secenek_kapaliysa_hic_denenmez(tmp_path, monkeypatch):
    monkeypatch.setattr(ofis, "durum", lambda: pytest.fail("durum sorgulanmamalı"))
    docx_yap(tmp_path / "a.docx")
    pdf, ileti = donustur.ofisle_pdf("word", tmp_path / "a.docx", tmp_path / "o", ofis=False)
    assert ileti == "" and pdf.exists()


def test_sozcuk_ile_donusturur_turkce_ve_bosluklu_adla(tmp_path, monkeypatch):
    ornek = ornek_pdf(tmp_path / "hazir.pdf")
    monkeypatch.setenv("HAZIR_PDF", str(ornek))
    yalniz(monkeypatch, sozcuk=sahte_uygulama(tmp_path, 'if not exist "%~2" exit /b 3\r\ncopy /Y "%HAZIR_PDF%" "%~3" >nul\r\n'))
    kaynak = docx_yap(tmp_path / "Türkçe ad ışık.docx")
    pdf, ileti = donustur.ofisle_pdf("word", kaynak, tmp_path / "o")
    assert pdf.name == "Türkçe ad ışık.pdf" and "Sözcük ile dönüştürüldü" in ileti
    assert "Sahte motor" in pymupdf.open(pdf)[0].get_text()
    assert kaynak.exists()                                          # kaynak dosya değişmedi


def test_basarisizsa_yerlesige_duser_ve_nedenini_soyler(tmp_path, monkeypatch):
    yalniz(monkeypatch, sozcuk=sahte_uygulama(tmp_path, "exit /b 4\r\n"))
    kaynak = docx_yap(tmp_path / "a.docx")
    pdf, ileti = donustur.ofisle_pdf("word", kaynak, tmp_path / "o")
    assert "Dönüştürülemedi" in ileti and "Sözcük" in ileti and "Çıkış kodu 4" in ileti and "parola" in ileti
    assert "Merhaba dünya" in pymupdf.open(pdf)[0].get_text()      # yerleşik çıktı üretildi
    assert [p.name for p in (tmp_path / "o").iterdir()] == ["a.pdf"]  # yarım çıktı kalmadı


def test_zaman_asimi_sureci_oldurur(tmp_path, monkeypatch):
    yalniz(monkeypatch, sozcuk=sahte_uygulama(tmp_path, "ping -n 60 127.0.0.1 >nul\r\n"))
    kaynak = docx_yap(tmp_path / "a.docx")
    with pytest.raises(BelgeHatasi) as h:
        ofis.pdf_yap("word", kaynak, tmp_path / "x.pdf", zaman_asimi=1.5)
    assert "Sözcük" in str(h.value) and "bitmedi" in str(h.value)


def test_iptal_edilince_donusum_durur(tmp_path, monkeypatch):
    yalniz(monkeypatch, sozcuk=sahte_uygulama(tmp_path, "ping -n 60 127.0.0.1 >nul\r\n"))
    kaynak = docx_yap(tmp_path / "a.docx")
    cagri = []

    def ilerleme(n, t):
        cagri.append(1)
        return len(cagri) > 3        # biraz bekledikten sonra iptal
    with pytest.raises(donustur.Iptal):
        donustur.ofisle_pdf("word", kaynak, tmp_path / "o", ilerleme)
    assert not list((tmp_path / "o").glob("*.pdf"))


def test_excel_tabcel_ile(tmp_path, monkeypatch):
    import openpyxl
    ornek = ornek_pdf(tmp_path / "hazir.pdf")
    monkeypatch.setenv("HAZIR_PDF", str(ornek))
    yalniz(monkeypatch, tabcel=sahte_uygulama(tmp_path, 'copy /Y "%HAZIR_PDF%" "%~3" >nul\r\n'))
    wb = openpyxl.Workbook()
    wb.active.append([1, 2])
    wb.save(tmp_path / "t.xlsx")
    pdf, ileti = donustur.ofisle_pdf("excel", tmp_path / "t.xlsx", tmp_path / "o")
    assert "Tabcel ile dönüştürüldü" in ileti and pdf.exists()


# --- gerçek Sözcük / Tabcel (geliştirme makinesinde kaynak klasörleri varsa; paketli exe ile aynı kod yolu) ---
def _gercek(ad: str):
    kok = MASAUSTU / ad
    py = kok / ".venv" / "Scripts" / "python.exe"
    return [str(py), str(kok / "main.py")] if py.is_file() and (kok / "main.py").is_file() else None


@pytest.mark.skipif(_gercek("sozcuk") is None, reason="Sözcük kaynak klasörü yok")
def test_gercek_sozcuk(tmp_path, monkeypatch):
    yalniz(monkeypatch, sozcuk=_gercek("sozcuk"))
    kaynak = docx_yap(tmp_path / "gerçek ad.docx")
    pdf, ileti = donustur.ofisle_pdf("word", kaynak, tmp_path / "o")
    assert "Sözcük ile dönüştürüldü" in ileti, ileti
    import unicodedata
    # Qt'nin PDF'inde "ü" metin katmanında u + U+0308 olarak çıkabiliyor (Sözcük'ün kendi dışa aktarımında da aynı; görünüm doğru)
    metin = unicodedata.normalize("NFC", pymupdf.open(pdf)[0].get_text())
    assert "Merhaba dünya" in metin and "ışık" in metin


@pytest.mark.skipif(_gercek("tabcel") is None, reason="Tabcel kaynak klasörü yok")
def test_gercek_tabcel_formulu_degeriyle_yazar(tmp_path, monkeypatch):
    import openpyxl
    yalniz(monkeypatch, tabcel=_gercek("tabcel"))
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Rapor"
    for i in range(1, 4):
        ws.append([i, i * 10, f"Kalem {i}"])
    ws["D1"] = "=SUM(B1:B3)"
    wb.save(tmp_path / "t.xlsx")
    pdf, ileti = donustur.ofisle_pdf("excel", tmp_path / "t.xlsx", tmp_path / "o")
    assert "Tabcel ile dönüştürüldü" in ileti, ileti
    metin = pymupdf.open(pdf)[0].get_text()
    assert "Kalem 3" in metin and "60" in metin
