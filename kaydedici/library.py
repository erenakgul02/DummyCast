"""Kayıt arşivi ve önbellek yöneticisi."""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from . import config
from .ffmpeg_tools import kucuk_resim_olustur, medya_bilgisi

_SON_TARIH_RE = re.compile(r"^(.+?)_(\d{4}-\d{2}-\d{2})_(\d{2}-\d{2}-\d{2})(?:_\d+)?$")


@dataclass
class KayitOgesi:
    dosya_adi: str
    yol: Path
    baslik: str
    sure: float
    boyut: int
    tarih: float
    kodek: str
    kucuk_resim: Path


def _varsayilan_baslik(dosya: Path) -> str:
    ad = dosya.stem
    if ad.startswith("Kayit_"):
        parcalar = ad.split("_")
        # Kayit_2026-08-15_20-50-17...
        if len(parcalar) >= 3:
            tarih = parcalar[1]
            saat = parcalar[2].replace("-", ":")
            ek = f" ({' '.join(parcalar[3:])})" if len(parcalar) > 3 else ""
            return f"Kayıt {tarih} {saat}{ek}"
    m = _SON_TARIH_RE.match(ad)
    if m:
        isim = m.group(1).replace("_", " ").strip()
        saat = m.group(3)[:5].replace("-", ":")
        return f"{isim} ({m.group(2)} {saat})"
    return ad.replace("_", " ")


class Kutuphane:
    """Kayıt klasöründeki videoları listeler, meta verileri önbellekler, yönetir."""

    def __init__(self, dizin: Path | None = None,
                 onbellek_yolu: Path | None = None,
                 kucuk_resim_dizini: Path | None = None) -> None:
        kok = dizin or config.KAYIT_DIZINI
        _, _, kucuk, kutup = config.dizin_yollari(kok)
        self.dizin = kok
        self.onbellek_yolu = onbellek_yolu or kutup
        self.kucuk_resim_dizini = kucuk_resim_dizini or kucuk
        self._onbellek: dict[str, dict] = self._onbellek_yukle()

    def dizin_ayarla(self, yeni_dizin: Path) -> None:
        kok, _, kucuk, kutup = config.dizin_yollari(yeni_dizin)
        if kok.resolve() == self.dizin.resolve():
            return
        self.dizin = kok
        self.kucuk_resim_dizini = kucuk
        self.onbellek_yolu = kutup
        self._onbellek = self._onbellek_yukle()

    def baslik_kaydet(self, dosya_yolu: Path, baslik: str) -> None:
        """Yeni oluşturulan bir kaydın okunaklı film başlığını doğrudan önbelleğe işler."""
        temiz = (baslik or "").strip()
        if not temiz or not dosya_yolu.exists():
            return
        if dosya_yolu.parent.resolve() != self.dizin.resolve():
            self.dizin_ayarla(dosya_yolu.parent)
        bilgi = medya_bilgisi(dosya_yolu)
        st = dosya_yolu.stat()
        self._onbellek[dosya_yolu.name] = {
            "baslik": temiz,
            "sure": bilgi["sure"],
            "boyut": st.st_size,
            "tarih": st.st_mtime,
            "kodek": bilgi["kodek"],
        }
        self._onbellek_kaydet()

    def _onbellek_yukle(self) -> dict[str, dict]:
        if not self.onbellek_yolu.exists():
            return {}
        try:
            veri = json.loads(self.onbellek_yolu.read_text(encoding="utf-8"))
            if isinstance(veri, dict):
                return veri
        except Exception as e:
            logging.warning("Kütüphane önbelleği okunamadı: %s", e)
        return {}

    def _onbellek_kaydet(self) -> None:
        try:
            self.onbellek_yolu.parent.mkdir(parents=True, exist_ok=True)
            self.onbellek_yolu.write_text(
                json.dumps(self._onbellek, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as e:
            logging.warning("Kütüphane önbelleği kaydedilemedi: %s", e)

    def listele(self) -> list[KayitOgesi]:
        if not self.dizin.exists():
            return []

        mevcut_dosyalar: set[str] = set()
        ogeler: list[KayitOgesi] = []
        degisti = False

        for yol in self.dizin.iterdir():
            if not yol.is_file():
                continue
            if yol.name.endswith(".tmp.mp4"):
                continue
            if yol.suffix.lower() not in (".mp4", ".mkv"):
                continue

            mevcut_dosyalar.add(yol.name)
            try:
                st = yol.stat()
            except OSError:
                continue

            boyut = st.st_size
            tarih = st.st_mtime
            kayit = self._onbellek.get(yol.name)

            if (kayit is None
                    or kayit.get("boyut") != boyut
                    or kayit.get("tarih") != tarih):
                bilgi = medya_bilgisi(yol)
                baslik = (kayit.get("baslik") if kayit else None) or _varsayilan_baslik(yol)
                kayit = {
                    "baslik": baslik,
                    "sure": bilgi["sure"],
                    "boyut": boyut,
                    "tarih": tarih,
                    "kodek": bilgi["kodek"],
                }
                self._onbellek[yol.name] = kayit
                degisti = True

            kucuk_resim = self.kucuk_resim_dizini / f"{yol.stem}.jpg"
            if not kucuk_resim.exists() and kayit["sure"] > 0:
                kucuk_resim_olustur(yol, kucuk_resim, sure=kayit["sure"])

            ogeler.append(KayitOgesi(
                dosya_adi=yol.name,
                yol=yol,
                baslik=kayit.get("baslik") or _varsayilan_baslik(yol),
                sure=float(kayit.get("sure", 0.0)),
                boyut=boyut,
                tarih=tarih,
                kodek=kayit.get("kodek") or "",
                kucuk_resim=kucuk_resim,
            ))

        silinecekler = [ad for ad in self._onbellek if ad not in mevcut_dosyalar]
        for ad in silinecekler:
            del self._onbellek[ad]
            degisti = True

        if degisti:
            self._onbellek_kaydet()

        ogeler.sort(key=lambda o: o.tarih, reverse=True)
        return ogeler

    def yeniden_adlandir(self, dosya_adi: str, yeni_baslik: str) -> bool:
        temiz = yeni_baslik.strip()
        if not temiz:
            return False
        yol = self.dizin / dosya_adi
        if not yol.exists():
            return False
        if dosya_adi not in self._onbellek:
            self.listele()
        kayit = self._onbellek.get(dosya_adi)
        if kayit is None:
            return False
        kayit["baslik"] = temiz
        self._onbellek_kaydet()
        return True

    def sil(self, dosya_adi: str) -> bool:
        yol = self.dizin / dosya_adi
        try:
            if yol.exists():
                yol.unlink()
        except Exception as e:
            logging.error("Kayıt silinemedi (%s): %s", dosya_adi, e)
            return False

        kucuk = self.kucuk_resim_dizini / f"{yol.stem}.jpg"
        try:
            kucuk.unlink(missing_ok=True)
        except Exception as e:
            logging.warning("Küçük resim silinemedi (%s): %s", kucuk, e)

        if dosya_adi in self._onbellek:
            del self._onbellek[dosya_adi]
            self._onbellek_kaydet()
        return True
