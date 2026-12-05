"""ffmpeg yardımcıları: süre okuma, küçük resim, MKV -> MP4 dönüştürme."""
from __future__ import annotations

import logging
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from .winutil import CREATE_NO_WINDOW


@lru_cache(maxsize=1)
def ffmpeg_yolu() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def calistir(args: list[str], zaman_asimi: float | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [ffmpeg_yolu(), "-hide_banner", *args],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=CREATE_NO_WINDOW, timeout=zaman_asimi,
    )


_SURE_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def medya_bilgisi(yol: Path) -> dict:
    """Süre (sn) ve video kodeğini döndürür. Okunamazsa sure=0."""
    try:
        r = calistir(["-i", str(yol)], zaman_asimi=30)
    except Exception as e:
        logging.warning("Medya okunamadı %s: %s", yol, e)
        return {"sure": 0.0, "kodek": ""}
    metin = r.stderr.decode("utf-8", "replace")
    sure = 0.0
    m = _SURE_RE.search(metin)
    if m:
        sure = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    kodek = ""
    m2 = re.search(r"Video:\s*(\w+)", metin)
    if m2:
        kodek = m2.group(1)
    return {"sure": sure, "kodek": kodek}


def kucuk_resim_olustur(video: Path, hedef: Path, sure: float | None = None) -> bool:
    if sure is None:
        sure = medya_bilgisi(video)["sure"]
    # Başlangıçtaki siyah ekranı atlamak için videonun ~%10'undan kare al
    an = max(0.0, min(sure * 0.10, 120.0)) if sure else 0.0
    hedef.parent.mkdir(parents=True, exist_ok=True)
    try:
        r = calistir(["-y", "-ss", f"{an:.2f}", "-i", str(video), "-frames:v", "1",
                      "-vf", "scale=480:-2", "-q:v", "3", str(hedef)], zaman_asimi=60)
        return r.returncode == 0 and hedef.exists()
    except Exception as e:
        logging.warning("Küçük resim oluşturulamadı: %s", e)
        return False


def mkv_den_mp4(kaynak: Path, hedef: Path) -> bool:
    """Yeniden kodlamadan (saniyeler içinde) MKV'yi MP4'e taşır. Başarısızsa False döner, kaynak silinmez."""
    bilgi = medya_bilgisi(kaynak)
    if bilgi["sure"] <= 0.5:
        logging.warning("Kaynak dosya boş veya okunamıyor: %s", kaynak)
        return False
    etiket = ["-tag:v", "hvc1"] if bilgi["kodek"] == "hevc" else []
    gecici = hedef.with_suffix(".tmp.mp4")
    try:
        r = calistir(["-y", "-fflags", "+genpts", "-i", str(kaynak), "-map", "0", "-c", "copy", *etiket,
                      "-movflags", "+faststart", str(gecici)], zaman_asimi=3600)
    except Exception as e:
        logging.error("MP4'e dönüştürme hatası: %s", e)
        gecici.unlink(missing_ok=True)
        return False
    if r.returncode != 0 or not gecici.exists():
        logging.error("MP4'e dönüştürme başarısız: %s", r.stderr.decode("utf-8", "replace")[-1500:])
        gecici.unlink(missing_ok=True)
        return False
    yeni = medya_bilgisi(gecici)["sure"]
    if yeni < bilgi["sure"] * 0.95 - 2:
        logging.error("Dönüştürülen dosya eksik görünüyor (%.1f / %.1f sn)", yeni, bilgi["sure"])
        gecici.unlink(missing_ok=True)
        return False
    gecici.replace(hedef)
    return True
