"""Uygulama ayarları ve klasör yolları."""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

if getattr(sys, "frozen", False):
    PROJE_DIZINI = Path(sys.executable).resolve().parent
    KAYNAK_DIZINI = Path(getattr(sys, "_MEIPASS", str(PROJE_DIZINI)))
else:
    PROJE_DIZINI = Path(__file__).resolve().parent.parent
    KAYNAK_DIZINI = PROJE_DIZINI

IKON_YOLU = KAYNAK_DIZINI / "assets" / "dummycast.ico"
KAYIT_DIZINI = PROJE_DIZINI / "kayitlar"
GECICI_DIZIN = KAYIT_DIZINI / ".gecici"          # Kayıt sürerken MKV burada durur
KUCUK_RESIM_DIZINI = KAYIT_DIZINI / ".kucukresim"
KUTUPHANE_DOSYASI = KAYIT_DIZINI / ".kutuphane.json"
AYAR_DOSYASI = PROJE_DIZINI / "ayarlar.json"
LOG_DOSYASI = PROJE_DIZINI / "dummycast.log"
TARAYICI_PROFIL_DIZINI = (
    Path(os.environ.get("LOCALAPPDATA") or str(PROJE_DIZINI))
    / "DummyCast"
    / "tarayici_profili"
)

# Kalite seçenekleri: (görünen ad, QSV global_quality). Düşük sayı = daha yüksek kalite.
KALITE_SECENEKLERI = [
    ("Maksimum (çok büyük dosya)", 18),
    ("Çok yüksek - film için önerilen", 21),
    ("Yüksek", 24),
    ("Dengeli (küçük dosya)", 27),
]
KODEK_SECENEKLERI = [
    ("H.265 / HEVC - aynı kalitede ~%40 daha küçük (önerilen)", "hevc"),
    ("H.264 - her cihazda oynar", "h264"),
]
FPS_SECENEKLERI = [60, 30, 24]
COZUNURLUK_SECENEKLERI = [
    ("Orijinal (ekran neyse)", 0),
    ("1080p", 1080),
    ("720p", 720),
]
SES_BITRATE_SECENEKLERI = [320, 256, 192, 160]
SESSIZLIK_SECENEKLERI = [
    ("Kapalı (yalnızca sayaçla durur)", 0),
    ("60 sn sessizlikte bitir", 60),
    ("90 sn sessizlikte bitir (önerilen)", 90),
    ("120 sn (2 dk) sessizlikte bitir", 120),
    ("180 sn (3 dk) sessizlikte bitir", 180),
]

MIN_BOS_ALAN_GB = 2.0  # Bunun altına düşerse kayıt güvenle durdurulur

_BIRIM_RE = re.compile(
    r"(?i)(\d+(?:[.,]\d+)?)\s*(saat|sa|h|dakika|dk|m|saniye|sn|s(?![a-zçğıöşü]))"
)
_VARSAYILAN_HOPARLOR_IPUCLARI = ("hoparlör", "speaker", "realtek")
_TARAYICI_SON_EK_RE = re.compile(
    r"(?i)\s*[-–—|]\s*(?:[^-–—|]{1,30}\s*[-–—|]\s*)?"
    r"(?:google\s*chrome|microsoft\s*\u200b?\s*edge|mozilla\s*firefox|brave|opera|vivaldi|"
    r"vlc\s*media\s*player|potplayer|mpc-hc|media\s*player).*$"
)
_GURULTU_SON_EK_RE = re.compile(
    r"(?i)\s*[-–—|:]?\s*(?:full\s*hd\s*film\s*izle|hd\s*film\s*izle|film\s*izle|"
    r"türkçe\s*dublaj\s*(?:ve\s*altyazılı\s*)?izle|altyazılı\s*izle|1080p\s*izle|canlı\s*izle)\b.*$"
)
_GECERSIZ_BASLIKLAR = {
    "", "yeni sekme", "new tab", "google", "bing", "yandex", "duckduckgo",
    "about:blank", "sekme", "başlıksız", "untitled",
}


def film_basligi_temizle(ham_baslik: str) -> tuple[str, str]:
    """Pencere/sekme başlığından (okunaklı_başlık, dosya_adı_güvenli_metin) üretir."""
    t = (ham_baslik or "").replace("\u200b", "").strip()
    if not t:
        return "", ""
    # Sekme başındaki '(1) ' gibi bildirim sayaçlarını kaldır
    t = re.sub(r"^\(\d+\)\s*", "", t)
    t = _TARAYICI_SON_EK_RE.sub("", t).strip()
    t = _GURULTU_SON_EK_RE.sub("", t).strip(" -–—|:.")
    if not t or t.lower() in _GECERSIZ_BASLIKLAR:
        return "", ""
    if t.startswith(("http://", "https://", "www.")):
        return "", ""

    okunakli = re.sub(r"\s+", " ", t)[:80].strip()
    # Windows dosya adı için yasaklı karakterleri temizle
    dosya = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", okunakli)
    dosya = re.sub(r"\s+", "_", dosya).strip("._ ")[:60]
    if dosya.upper() in {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    }:
        dosya = f"Film_{dosya}"
    return okunakli, dosya


def saniyeyi_parcala(toplam_sn: int) -> tuple[int, int, int]:
    """Toplam saniyeyi (saat [0..999], dakika [0..59], saniye [0..59]) olarak döndürür."""
    sn = max(0, int(toplam_sn))
    saat, kalan = divmod(sn, 3600)
    dakika, saniye = divmod(kalan, 60)
    return min(999, saat), dakika, saniye


def sure_aciklama_metni(saat: int, dakika: int, saniye: int) -> str:
    """(1, 12, 5) -> '1 saat 12 dk 5 saniye' gibi okunaklı Türkçe açıklama üretir."""
    toplam = max(0, int(saat) * 3600 + int(dakika) * 60 + int(saniye))
    if toplam <= 0:
        return "Süresiz"
    sa, kalan = divmod(toplam, 3600)
    dk, sn = divmod(kalan, 60)
    parcalar = []
    if sa:
        parcalar.append(f"{sa} saat")
    if dk:
        parcalar.append(f"{dk} dk")
    if sn or not parcalar:
        parcalar.append(f"{sn} saniye")
    return " ".join(parcalar)


def sure_metni_coz(metin: str) -> int:
    """'0011205' (3+2+2 hane), '001:12:05', '25', '25.30', '1.25.50' gibi metinleri saniyeye çevirir."""
    t = (metin or "").strip()
    if not t or t == "0":
        return 0

    # 7 haneli bitişik format: SSSDDSS -> 3 hane saat + 2 hane dk + 2 hane sn (örn: 0011205 -> 1 sa 12 dk 5 sn)
    if len(t) == 7 and t.isdigit():
        sa, dk, sn = int(t[:3]), int(t[3:5]), int(t[5:7])
        return max(0, sa * 3600 + dk * 60 + sn)

    birimler = _BIRIM_RE.findall(t)
    if birimler:
        toplam = 0.0
        for sayi_str, birim in birimler:
            deger = float(sayi_str.replace(",", "."))
            b = birim.lower()
            if b in ("saat", "sa", "h", "s"):
                toplam += deger * 3600
            elif b in ("dakika", "dk", "m"):
                toplam += deger * 60
            else:
                toplam += deger
        return max(0, int(round(toplam)))

    parcalar = re.split(r"[:.\-,\s]+", t)
    if len(parcalar) == 3 and all(p.isdigit() for p in parcalar):
        sa, dk, sn = int(parcalar[0]), int(parcalar[1]), int(parcalar[2])
        return max(0, sa * 3600 + dk * 60 + sn)

    if len(parcalar) == 2 and all(p.isdigit() for p in parcalar):
        p1, p2 = int(parcalar[0]), parcalar[1]
        if ":" not in t and "-" not in t and len(p2) == 1:
            return max(0, int(round(float(f"{p1}.{p2}") * 60)))
        return max(0, p1 * 60 + int(p2))

    if len(parcalar) == 1 and parcalar[0].isdigit():
        if int(parcalar[0]) == 0:
            return 0
        return max(0, int(parcalar[0]) * 60)

    return 0


@dataclass
class Ayarlar:
    ekran_cihaz_adi: str = ""        # Örn: \\.\DISPLAY2  (boşsa otomatik)
    ses_cihaz_adi: str = ""          # Dummy plug'ın ses çıkışı (boşsa otomatik)
    kalite: int = 21
    kodek: str = "hevc"
    fps: int = 60
    cozunurluk: int = 0
    ses_bitrate: int = 256
    stereo: bool = True              # Çok kanallı sesi stereoya indir
    fareyi_kaydet: bool = False
    sesi_dinle: bool = False         # Yakalanan sesi ana hoparlörden de çal
    otomatik_ses_yonlendir: bool = True  # Dummy ekrandaki uygulamanın sesini otomatik yönlendir
    onizleme: bool = True
    ses_ofset_ms: int = -30          # Ses/görüntü senkron ince ayarı
    hedef_dakika: int = 0            # 0 = süresiz (geriye dönük uyumluluk)
    sure_metni: str = ""             # Örn: "25" veya "1.25.50"
    hedef_saniye: int = 0            # 0 = süresiz
    sessizlik_oto_durdur_sn: int = 90  # Film bitip bu süre boyunca ses gelmezse otomatik bitir (0=kapalı)
    otomatik_film_adi: bool = True   # Sekme başlığından otomatik film adı al
    kayit_klasoru: str = ""          # Boşsa varsayılan ./kayitlar klasörü kullanılır
    son_yontem: str = ""             # En son çalışan yakalama yöntemi

    @classmethod
    def yukle(cls) -> "Ayarlar":
        ayar = cls()
        degisti = False
        if AYAR_DOSYASI.exists():
            try:
                veri = json.loads(AYAR_DOSYASI.read_text(encoding="utf-8"))
                gecerli = {f.name for f in fields(cls)}
                for k, v in veri.items():
                    if k in gecerli:
                        setattr(ayar, k, v)
            except Exception as e:  # Bozuk ayar dosyası programı durdurmasın
                logging.warning("Ayar dosyası okunamadı, varsayılanlar kullanılıyor: %s", e)
        if ayar.ses_cihaz_adi and any(i in ayar.ses_cihaz_adi.lower() for i in _VARSAYILAN_HOPARLOR_IPUCLARI):
            ayar.ses_cihaz_adi = ""
            degisti = True
        if ayar.hedef_saniye <= 0 and ayar.hedef_dakika > 0:
            ayar.hedef_saniye = ayar.hedef_dakika * 60
            if not ayar.sure_metni:
                ayar.sure_metni = str(ayar.hedef_dakika)
        if degisti:
            ayar.kaydet()
        return ayar

    def kaydet(self) -> None:
        try:
            AYAR_DOSYASI.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            logging.warning("Ayarlar kaydedilemedi: %s", e)


def aktif_kayit_dizini(ayar: Ayarlar | None = None) -> Path:
    """Kullanıcının seçtiği kayıt klasörünü (erişilemezse varsayılanı) döndürür."""
    ozel = (ayar.kayit_klasoru if ayar is not None else "").strip()
    if ozel:
        aday = Path(ozel)
        try:
            aday.mkdir(parents=True, exist_ok=True)
            return aday
        except Exception as e:
            logging.warning("Seçili kayıt klasörüne erişilemedi (%s), varsayılan kullanılıyor: %s", aday, e)
    return KAYIT_DIZINI


def dizin_yollari(kayit_dizini: Path | None = None) -> tuple[Path, Path, Path, Path]:
    """(kayit_dizini, gecici_dizin, kucuk_resim_dizini, kutuphane_dosyasi) döndürür."""
    kok = kayit_dizini or KAYIT_DIZINI
    return kok, kok / ".gecici", kok / ".kucukresim", kok / ".kutuphane.json"


def dizinleri_hazirla(kayit_dizini: Path | None = None) -> Path:
    kok, gecici, kucuk, _ = dizin_yollari(kayit_dizini)
    try:
        for d in (kok, gecici, kucuk):
            d.mkdir(parents=True, exist_ok=True)
        return kok
    except Exception as e:
        logging.warning("Klasör hazırlanamadı (%s), varsayılana dönülüyor: %s", kok, e)
        for d in (KAYIT_DIZINI, GECICI_DIZIN, KUCUK_RESIM_DIZINI):
            d.mkdir(parents=True, exist_ok=True)
        return KAYIT_DIZINI
