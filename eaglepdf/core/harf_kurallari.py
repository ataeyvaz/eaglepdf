"""Eagle Office — büyük/küçük harf düzeni kuralları (ortak, saf Python; Qt yok).

TEK KAYNAK: eagle-office/kopru/harf_kurallari.py. Uygulamalardaki kopyalarda değişiklik yapma;
`python eagle-office\\kopru\\esitle.py` ile eşitle (`--denetle` farkı yakalar).

- Kipler: Cümle düzeni, küçük harf, BÜYÜK HARF, Her Sözcüğün İlk Harfi Büyük, bÜYÜK/kÜÇÜK harf değiştir.
- Türkçe kurallı: i ↔ İ, ı ↔ I. Dönüşüm harf harf yapılır; uzunluk DEĞİŞMEZ (ß → SS gibi uzunluğu değiştirenler
  olduğu gibi kalır). Böylece uygulamalar biçimli metinde (parça parça yazı tipi/renk) konumları koruyabilir.
- Cümle başı: nokta/ünlem/soru işaretinden (ve paragraf başından) sonra gelen ilk harf. Kısaltmalar (vb., Dr., örn.),
  sıra sayıları (3. sınıf, XX. yüzyıl), tek harfli madde imleri (a.), iç noktalı kısaltmalar (m.ö.) cümle başı
  sayılmaz; üç nokta sonrası "belirsiz"dir. iPhone gibi içinde büyük harf olan sözcüklere cümle başı düzeltmesi
  dokunmaz.
"""

import re

CUMLE, KUCUK, BUYUK, BASLIK, TERS = "cumle", "kucuk", "buyuk", "baslik", "ters"
MODES = [
    (CUMLE, "Cümle düzeni."),
    (KUCUK, "küçük harf"),
    (BUYUK, "BÜYÜK HARF"),
    (BASLIK, "Her Sözcüğün İlk Harfi Büyük"),
    (TERS, "bÜYÜK/kÜÇÜK harf değiştir"),
]

_UPPER = {"i": "İ", "ı": "I"}
_LOWER = {"I": "ı", "İ": "i"}
APOSTROPHES = "'’"
# nokta ile biten yaygın kısaltmalar (küçük harfle, sondaki nokta olmadan)
ABBREVIATIONS = {
    "vb", "vs", "vd", "bkz", "bk", "krş", "örn", "ör", "mr", "mrs", "ms", "dr", "prof", "doç", "yrd", "av", "sn",
    "alb", "gen", "org", "yzb", "tğm", "bşk", "md", "müd", "cad", "sok", "mah", "apt", "blv", "no", "nu", "tel",
    "s", "sf", "ss", "c", "yy", "st", "etc", "eg", "ie", "km", "cm", "mm", "kg", "gr", "lt", "dk", "sa", "tl",
    "hz", "ltd", "şti", "inc", "co", "jr", "sr", "ed", "haz", "çev", "yay", "bas", "üniv", "ünv", "fak", "böl",
    "mad", "fık", "bnd", "sy", "ek", "ark", "al", "op", "uzm", "öğr", "gör", "arş", "ins", "müh", "ecz",
}


def upper_char(c):
    if c in _UPPER:
        return _UPPER[c]
    u = c.upper()
    return u if len(u) == 1 else c


def lower_char(c):
    if c in _LOWER:
        return _LOWER[c]
    lo = c.lower()
    return lo if len(lo) == 1 else c


def swap_char(c):
    if c.isupper():
        return lower_char(c)
    if c.islower():
        return upper_char(c)
    return c


def to_upper(text):
    return "".join(upper_char(c) for c in text)


def to_lower(text):
    return "".join(lower_char(c) for c in text)


def word_starts(text):
    """Her sözcüğün ilk harfinin konumu (Ankara'da gibi kesme işaretinden sonrası aynı sözcük sayılır)."""
    starts = []
    for i, c in enumerate(text):
        if not c.isalpha():
            continue
        prev = text[i - 1] if i else ""
        if prev and (prev.isalnum() or (prev in APOSTROPHES and i >= 2 and text[i - 2].isalnum())):
            continue
        starts.append(i)
    return starts


def _token_before(text, end):
    """`end` konumundaki noktalama işaretinden hemen önceki sözcük (m.ö gibi iç noktalılar dahil)."""
    match = re.search(r"[\w.]+$", text[:end])
    return match.group(0).strip(".") if match else ""


def sentence_starts(text):
    """Metindeki cümle başları: [(harf_konumu, tür)] — tür 'paragraf', 'kesin' ya da 'belirsiz'.
    Satır sonları (\\n) paragraf sonu sayılır."""
    result = []
    offset = 0
    for line in text.split("\n"):
        result.extend((offset + p, k) for p, k in _line_sentence_starts(line))
        offset += len(line) + 1
    return result


def _line_sentence_starts(text):
    result = []
    first = re.match(r"[\s\"'“‘«(\[\-–—•*]*", text)
    i = first.end()
    if i < len(text) and text[i].isalpha():
        result.append((i, "paragraf"))
    for m in re.finditer(r"([.!?…]+)[\"'”’»)\]]*\s+[\"'“‘«(\[\-–—]*\s*", text):
        pos = m.end()
        if pos >= len(text) or not text[pos].isalpha():
            continue
        marks = m.group(1)
        kind = "kesin"
        if set(marks) <= {".", "…"} and ("…" in marks or len(marks) >= 2):
            kind = "belirsiz"                                   # üç nokta: cümle sürüyor olabilir
        elif marks == ".":
            token = _token_before(text, m.start(1))
            low = to_lower(token)
            if not token or token.isdigit() or len(token) == 1 or "." in token or low in ABBREVIATIONS:
                continue                                        # 3. sınıf, a. madde, m.ö., vb.
            if re.fullmatch(r"[IVXLCDM]+", token):
                continue                                        # XX. yüzyıl
        result.append((pos, kind))
    return result


def sentence_bounds(text):
    """Cümlelerin (başlangıç, bitiş) aralıkları (tek paragraf metni); bitiş sondaki noktalama ve boşluğu içerir."""
    starts = [0] + [p for p, kind in sentence_starts(text) if kind != "paragraf"]
    return [(s, starts[n + 1] if n + 1 < len(starts) else len(text)) for n, s in enumerate(starts)]


def transform(text, mode):
    """Metni kipe göre dönüştürür (uzunluk aynı kalır)."""
    if mode == BUYUK:
        return to_upper(text)
    if mode == KUCUK:
        return to_lower(text)
    if mode == TERS:
        return "".join(swap_char(c) for c in text)
    chars = list(to_lower(text))
    if mode == BASLIK:
        heads = word_starts(text)
    elif mode == CUMLE:
        heads = [p for p, kind in sentence_starts(text) if kind != "belirsiz"]
    else:
        raise ValueError(mode)
    for p in heads:
        chars[p] = upper_char(chars[p])
    return "".join(chars)


def cycle_mode(text):
    """Döngü: küçük → BÜYÜK → Her Sözcük → küçük (Word'ün Shift+F3'ü gibi)."""
    letters = [c for c in text if c.isalpha()]
    if letters and all(c.islower() for c in letters):
        return BUYUK
    if letters and all(c.isupper() for c in letters):
        return BASLIK if len(word_starts(text)) > 1 else KUCUK
    return KUCUK


def is_mixed_word(word):
    """iPhone, eBay gibi içinde büyük harf olan sözcükler: cümle başında da dokunulmaz."""
    return any(c.isupper() for c in word[1:])


def word_at(text, pos):
    match = re.match(r"[\w'’]+", text[pos:])
    return match.group(0) if match else text[pos:pos + 1]


def lowercase_sentence_starts(text):
    """Cümle başında küçük kalmış harfler: [(konum, tür)] (karışık yazılmış sözcükler hariç)."""
    return [(pos, kind) for pos, kind in sentence_starts(text)
            if text[pos].islower() and not is_mixed_word(word_at(text, pos))]


def fix_sentence_starts(text, only_sure=True):
    """Cümle başında küçük kalan harfleri büyütür (yalnız 'kesin' ve 'paragraf' olanlar; only_sure=False → hepsi).
    (yeni_metin, düzeltilen_sayısı) döndürür. Metnin geri kalanına dokunmaz."""
    chars = list(text)
    count = 0
    for pos, kind in lowercase_sentence_starts(text):
        if only_sure and kind == "belirsiz":
            continue
        chars[pos] = upper_char(chars[pos])
        count += 1
    return "".join(chars), count


def context(text, pos, before=32, after=20):
    """Denetim listesi için bağlam: '…önceki metin [sözcük] sonrası'."""
    word = word_at(text, pos)
    start = max(0, pos - before)
    s = ("…" if start else "") + text[start:pos] + "[" + word + "]" + text[pos + len(word):pos + len(word) + after]
    return s.replace("\n", " ").replace(" ", " ")
