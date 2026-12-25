"""Baskı önizlemedeki Sayfa Yapısı çubuğunun EaglePDF bağlantısı (ortak `sayfa_duzeni_cubugu.py`).

PDF sayfaları sabit olduğu için yalnız yön (dikey/yatay) ve kâğıt seçilir; sayfa yine kâğıda sığdırılır. Seçim
belgede saklanır (`belge.baski_duzeni`, her belge sekmesinin kendi seçimi); önizlemeden sonraki Yazdır… da aynı yön
ve kâğıtla açılır. Seçim yapılmamışsa yön ilk sayfanın biçimine göre (enine sayfa → yatay) belirlenir.
"""
from PySide6.QtGui import QPageLayout, QPageSize

KAGITLAR = (("A4", QPageSize.A4, "21 × 29,7 cm"), ("A3", QPageSize.A3, "29,7 × 42 cm"),
            ("A5", QPageSize.A5, "14,8 × 21 cm"), ("Letter", QPageSize.Letter, "21,59 × 27,94 cm"),
            ("Legal", QPageSize.Legal, "21,59 × 35,56 cm"))


def varsayilan_yon(belge):
    try:
        g, y = belge.sayfa_boyutu(0)
    except Exception:
        return "dikey"
    return "yatay" if g > y else "dikey"


def uygula(yazici, duzen):
    """`duzen`: {"yon": "dikey"|"yatay", "kagit": "A4"…} — yazıcıya işler (eksik anahtar dokunulmaz)."""
    if duzen.get("kagit"):
        kimlik = next((k for ad, k, _ in KAGITLAR if ad == duzen["kagit"]), None)
        if kimlik is not None:
            yazici.setPageSize(QPageSize(kimlik))
    if duzen.get("yon"):
        yazici.setPageOrientation(QPageLayout.Landscape if duzen["yon"] == "yatay" else QPageLayout.Portrait)


class PdfDuzeni:
    def __init__(self, pencere, yazici):
        self.pencere, self.yazici = pencere, yazici
        if not getattr(pencere.belge, "baski_duzeni", None):
            pencere.belge.baski_duzeni = {"yon": varsayilan_yon(pencere.belge), "kagit": "A4"}
        uygula(yazici, pencere.belge.baski_duzeni)
        self.secenekler = {"yon": [("Dikey", "dikey"), ("Yatay", "yatay")],
                           "kagit": [(f"{ad}  ({olcu})", ad) for ad, _, olcu in KAGITLAR]}

    def durum(self):
        yer = self.yazici.pageLayout()
        kimlik = yer.pageSize().id()
        kagit = next((ad for ad, k, _ in KAGITLAR if k == kimlik), None)
        return {"yon": "yatay" if yer.orientation() == QPageLayout.Landscape else "dikey", "kagit": kagit}

    def uygula(self, ad, anahtar):
        if self.durum().get(ad) == anahtar:
            return False
        self.pencere.belge.baski_duzeni = dict(self.pencere.belge.baski_duzeni, **{ad: anahtar})
        uygula(self.yazici, self.pencere.belge.baski_duzeni)
        return True
