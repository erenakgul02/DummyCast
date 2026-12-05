"""DummyCast - Ana giriş noktası."""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from kaydedici import config
from kaydedici.recorder import yarim_kalanlari_kurtar
from kaydedici.ui import uygulamayi_calistir


def _log_kur() -> None:
    config.dizinleri_hazirla()
    bicim = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    kok = logging.getLogger()
    kok.setLevel(logging.INFO)

    dosya = RotatingFileHandler(config.LOG_DOSYASI, maxBytes=2 * 1024 * 1024, backupCount=2, encoding="utf-8")
    dosya.setFormatter(bicim)
    kok.addHandler(dosya)

    if sys.stdout is not None:
        konsol = logging.StreamHandler(sys.stdout)
        konsol.setFormatter(bicim)
        kok.addHandler(konsol)


def main() -> int:
    _log_kur()
    logging.info("DummyCast başlatılıyor...")

    ayar = config.Ayarlar.yukle()
    kurtarilan = yarim_kalanlari_kurtar(config.aktif_kayit_dizini(ayar))
    if kurtarilan:
        logging.info("Yarım kalan %d kayıt kurtarıldı: %s", len(kurtarilan), [p.name for p in kurtarilan])

    smoke_test = "--smoke-test" in sys.argv
    return uygulamayi_calistir(smoke_test=smoke_test)


if __name__ == "__main__":
    raise SystemExit(main())
