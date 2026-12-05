"""Kayıt motoru: ffmpeg'i yönetir (görüntü yakalama + Intel QSV kodlama + ses), kaydı güvenle bitirir."""
from __future__ import annotations

import collections
import logging
import queue
import shutil
import socket
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import config
from .audio import SesYakalayici
from .config import Ayarlar, aktif_kayit_dizini, dizin_yollari, film_basligi_temizle
from .displays import Ekran, ekrandaki_pencere_basligi
from .ffmpeg_tools import ffmpeg_yolu, kucuk_resim_olustur, medya_bilgisi, mkv_den_mp4
from .winutil import CREATE_NO_WINDOW, sureci_bagla

# Denenecek yakalama yöntemleri (en iyiden en uyumluya)
YONTEMLER = {
    "ddagrab_qsv": "GPU yakalama (Desktop Duplication) + Intel QSV",
    "gdigrab_qsv": "GDI yakalama + Intel QSV",
    "gdigrab_cpu": "GDI yakalama + işlemci ile kodlama (yedek)",
}


def bos_alan_gb(yol: Path | None = None) -> float:
    hedef = yol or config.KAYIT_DIZINI
    try:
        hedef.mkdir(parents=True, exist_ok=True)
        return shutil.disk_usage(hedef).free / 1024 ** 3
    except Exception:
        return 999.0


class _SesGonderici:
    """TCP sunucusu açar; ffmpeg bağlandığı anda canlı sesi akıtmaya başlar."""

    def __init__(self, ses: SesYakalayici) -> None:
        self._ses = ses
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(1)
        self._srv.settimeout(12.0)
        self.port = self._srv.getsockname()[1]
        self._sock: socket.socket | None = None
        self.baglandi = threading.Event()
        self._kapandi = False
        self.kuyruk: queue.Queue[bytes | None] = queue.Queue(maxsize=3000)  # ~30 sn tampon
        self.dusen = 0
        self.t = threading.Thread(target=self._calis, daemon=True, name="ses-gonderici")
        self.t.start()

    def koy(self, veri: bytes) -> None:
        if self._kapandi:
            return
        try:
            self.kuyruk.put_nowait(veri)
        except queue.Full:
            self.dusen += 1

    def _calis(self) -> None:
        try:
            conn, _ = self._srv.accept()
        except OSError:
            return
        finally:
            try:
                self._srv.close()
            except OSError:
                pass
        if self._kapandi:
            conn.close()
            return
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._sock = conn
        self._ses.hedef_ayarla(self.koy)
        self.baglandi.set()

        while not self._kapandi:
            veri = self.kuyruk.get()
            if veri is None:
                break
            try:
                conn.sendall(veri)
            except OSError:
                break

    def kapat(self) -> None:
        self._kapandi = True
        self._ses.hedef_ayarla(None)
        try:
            self._srv.close()
        except OSError:
            pass
        try:
            self.kuyruk.put_nowait(None)
        except queue.Full:
            pass
        self.t.join(timeout=3)
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None


class Kaydedici(QObject):
    durum_degisti = Signal(str, str)     # (durum, mesaj)  durum: hazir/basliyor/kayitta/bitiriliyor
    istatistik = Signal(dict)
    kayit_bitti = Signal(str, str)       # (dosya yolu veya "", mesaj)

    def __init__(self, ses: SesYakalayici) -> None:
        super().__init__()
        self.ses = ses
        self.durum = "hazir"
        self._proc: subprocess.Popen | None = None
        self._gonderici: _SesGonderici | None = None
        self._stderr: collections.deque[str] = collections.deque(maxlen=60)
        self._mkv: Path | None = None
        self._kayit_dizini: Path = config.KAYIT_DIZINI
        self._ekran: Ekran | None = None
        self._ozel_baslik = ""
        self._algilanan_baslik = ""
        self._zaman_damgasi = ""
        self._baslangic = 0.0
        self._hedef_sn = 0.0
        self._sessizlik_limit_sn = 0.0
        self._sessizlik_suresi = 0.0
        self._durduruluyor = False
        self._kilit = threading.Lock()
        self._son_ilerleme: dict = {}
        self.son_film_basligi = ""
        self.yontem = ""
        self.test_modu = False  # Geliştirici testi: ekran yerine test görüntüsü

    # ================================================================== dış arayüz
    @property
    def gecen_sure(self) -> float:
        return time.time() - self._baslangic if self.durum == "kayitta" else 0.0

    @property
    def hedef_saniye(self) -> float:
        return self._hedef_sn

    @property
    def sessizlik_suresi(self) -> float:
        return self._sessizlik_suresi

    @property
    def sessizlik_limiti(self) -> float:
        return self._sessizlik_limit_sn

    def baslat(self, ekran: Ekran, ayar: Ayarlar, ozel_baslik: str = "") -> None:
        if self.durum != "hazir":
            return
        self._durum("basliyor", "Kayıt başlatılıyor...")
        threading.Thread(
            target=self._baslat_is, args=(ekran, ayar, ozel_baslik), daemon=True, name="kayit-baslat"
        ).start()

    def durdur(self, sebep: str = "") -> None:
        with self._kilit:
            if self.durum != "kayitta" or self._durduruluyor:
                return
            self._durduruluyor = True
        self._durum("bitiriliyor", sebep or "Kayıt durduruluyor ve dosya hazırlanıyor...")
        threading.Thread(target=self._bitir_is, args=(sebep, False), daemon=True, name="kayit-bitir").start()

    # ================================================================== başlatma
    def _baslat_is(self, ekran: Ekran, ayar: Ayarlar, ozel_baslik: str = "") -> None:
        hedef_kok = config.dizinleri_hazirla(aktif_kayit_dizini(ayar))
        if bos_alan_gb(hedef_kok) < config.MIN_BOS_ALAN_GB:
            self._durum("hazir", "")
            self.kayit_bitti.emit("", f"Seçili diskte yeterli boş alan yok (en az {config.MIN_BOS_ALAN_GB:.0f} GB gerekli).")
            return
        if not self.ses.calisiyor or self.ses.cihaz is None:
            self._durum("hazir", "")
            self.kayit_bitti.emit("", "Ses cihazı açık değil. Kayıt sekmesinden dummy plug ses çıkışını seçin.")
            return

        self._kayit_dizini = hedef_kok
        self._ekran = ekran
        self._ozel_baslik = (ozel_baslik or "").strip()
        self._algilanan_baslik = ""
        self.son_film_basligi = ""
        self._zaman_damgasi = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

        if self._ozel_baslik:
            okunakli, dosya_eki = film_basligi_temizle(self._ozel_baslik)
            self._algilanan_baslik = okunakli or self._ozel_baslik
        elif ayar.otomatik_film_adi and not self.test_modu:
            ham = ekrandaki_pencere_basligi(ekran)
            okunakli, dosya_eki = film_basligi_temizle(ham)
            self._algilanan_baslik = okunakli
        else:
            dosya_eki = ""

        _, gecici_dizin, _, _ = dizin_yollari(hedef_kok)
        on_ad = dosya_eki if dosya_eki else "Kayit"
        self._mkv = gecici_dizin / f"{on_ad}_{self._zaman_damgasi}.mkv"
        if ayar.hedef_saniye > 0:
            self._hedef_sn = float(ayar.hedef_saniye)
        else:
            self._hedef_sn = float(ayar.hedef_dakika * 60.0)
        self._sessizlik_limit_sn = float(max(0, int(ayar.sessizlik_oto_durdur_sn or 0)))
        self._sessizlik_suresi = 0.0
        self._otomatik_film_adi_aktif = bool(ayar.otomatik_film_adi)

        sira = ["test"] if self.test_modu else self._yontem_sirasi(ekran, ayar)
        son_hata = ""
        for yontem in sira:
            logging.info("Yakalama yöntemi deneniyor: %s", yontem)
            if self._dene(yontem, ekran, ayar):
                self.yontem = yontem
                if not self.test_modu:
                    ayar.son_yontem = yontem
                    ayar.kaydet()
                self._baslangic = time.time()
                self._durduruluyor = False
                self._durum("kayitta", f"Kayıt sürüyor - {YONTEMLER.get(yontem, yontem)}")
                threading.Thread(target=self._izle, daemon=True, name="kayit-izle").start()
                return
            son_hata = "\n".join(list(self._stderr)[-6:])
            logging.warning("Yöntem başarısız (%s): %s", yontem, son_hata)
        self._durum("hazir", "")
        self.kayit_bitti.emit("", "Kayıt başlatılamadı. Dummy plug takılı ve ekran genişletilmiş mi?\n\n"
                                  f"Ayrıntı:\n{son_hata[-800:]}")

    def _yontem_sirasi(self, ekran: Ekran, ayar: Ayarlar) -> list[str]:
        sira = list(YONTEMLER)
        if ekran.adaptor_idx != 0:          # ddagrab yalnızca varsayılan ekran kartında çalışır
            sira.remove("ddagrab_qsv")
        if ayar.son_yontem in sira:         # Son çalışan yöntemi öne al
            sira.remove(ayar.son_yontem)
            sira.insert(0, ayar.son_yontem)
        return sira

    def _komut(self, yontem: str, ekran: Ekran, ayar: Ayarlar, port: int) -> list[str]:
        fps = int(ayar.fps)
        fare = "1" if ayar.fareyi_kaydet else "0"
        cihaz = self.ses.cihaz
        assert cihaz is not None and self._mkv is not None

        k = [ffmpeg_yolu(), "-hide_banner", "-nostats", "-loglevel", "warning", "-progress", "pipe:1", "-y"]
        zero_copy = yontem in ("ddagrab_qsv", "test")

        if zero_copy:
            k += ["-init_hw_device", "d3d11va=d3d", "-init_hw_device", "qsv=qsv@d3d", "-filter_hw_device", "d3d"]

        # --- Ses girişi (Python sunucusundan sıfır tamponlamalı TCP PCM)
        k += ["-thread_queue_size", "4096", "-avioflags", "direct",
              "-itsoffset", f"{ayar.ses_ofset_ms / 1000:.3f}",
              "-f", "s16le", "-ar", str(cihaz.hiz), "-ac", str(cihaz.kanal),
              "-probesize", "32", "-analyzeduration", "0",
              "-i", f"tcp://127.0.0.1:{port}"]

        if zero_copy:
            if yontem == "ddagrab_qsv":
                kaynak_g, kaynak_y = ekran.genislik, ekran.yukseklik
                on_hat = f"ddagrab=output_idx={ekran.cikis_idx}:framerate={fps}:draw_mouse={fare},hwmap=derive_device=qsv"
            else:
                kaynak_g, kaynak_y = 1920, 1080
                on_hat = f"testsrc2=size=1920x1080:rate={fps},realtime,format=bgra,hwupload,hwmap=derive_device=qsv"

            if ayar.cozunurluk and kaynak_y > ayar.cozunurluk:
                hedef_g = max(2, int(round(kaynak_g * ayar.cozunurluk / kaynak_y)) // 2 * 2)
                vpp = f"vpp_qsv=w={hedef_g}:h={int(ayar.cozunurluk)}:format=nv12:out_color_matrix=bt709:out_color_primaries=bt709:out_color_transfer=bt709"
            else:
                vpp = "vpp_qsv=format=nv12:out_color_matrix=bt709:out_color_primaries=bt709:out_color_transfer=bt709"

            k += ["-filter_complex", f"{on_hat},{vpp}[v]", "-map", "[v]", "-map", "0:a:0"]
        else:
            # Yedek GDI yakalama yolu
            k += ["-thread_queue_size", "1024", "-f", "gdigrab",
                  "-framerate", str(fps), "-draw_mouse", fare,
                  "-offset_x", str(ekran.x), "-offset_y", str(ekran.y),
                  "-video_size", f"{ekran.genislik}x{ekran.yukseklik}", "-i", "desktop"]
            k += ["-map", "1:v:0", "-map", "0:a:0"]
            if ayar.cozunurluk and ekran.yukseklik > ayar.cozunurluk:
                olcek = f"scale=-2:{ayar.cozunurluk}:flags=lanczos:out_color_matrix=bt709:out_range=tv"
            else:
                olcek = "scale=out_color_matrix=bt709:out_range=tv"
            k += ["-vf", f"{olcek},format=nv12"]

        # --- Görüntü kodlama
        if yontem == "gdigrab_cpu":
            crf = ayar.kalite - 1 if ayar.kodek == "hevc" else ayar.kalite
            k += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf)]
        else:
            enc = "hevc_qsv" if ayar.kodek == "hevc" else "h264_qsv"
            k += ["-c:v", enc, "-preset", "veryfast", "-global_quality", str(ayar.kalite),
                  "-profile:v", "main" if enc == "hevc_qsv" else "high"]

        k += ["-g", str(fps * 2)]
        if not zero_copy:
            k += ["-fps_mode", "cfr", "-r", str(fps)]
        k += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]

        # --- Ses kodlama
        if ayar.stereo and cihaz.kanal > 2:
            k += ["-ac", "2"]
        k += ["-c:a", "aac", "-b:a", f"{int(ayar.ses_bitrate)}k"]
        # --- Çıkış: MKV (yarıda kesilse bile açılabilir)
        k += ["-f", "matroska", str(self._mkv)]
        return k

    def _dene(self, yontem: str, ekran: Ekran, ayar: Ayarlar) -> bool:
        self._gonderici = _SesGonderici(self.ses)
        komut = self._komut(yontem, ekran, ayar, self._gonderici.port)
        logging.info("ffmpeg: %s", " ".join(komut[1:]))
        self._stderr.clear()
        self._son_ilerleme = {}
        try:
            self._proc = subprocess.Popen(komut, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, creationflags=CREATE_NO_WINDOW)
        except Exception as e:
            self._stderr.append(str(e))
            self._gonderici.kapat()
            self._gonderici = None
            return False
        sureci_bagla(self._proc)
        proc = self._proc
        threading.Thread(target=self._stderr_oku, args=(proc,), daemon=True).start()
        threading.Thread(target=self._ilerleme_oku, args=(proc,), daemon=True).start()

        # ffmpeg ses TCP soketine bağlanana kadar bekle
        bitis = time.time() + 12
        while time.time() < bitis and proc.poll() is None:
            if self._gonderici.baglandi.wait(timeout=0.1):
                break
        if not self._gonderici.baglandi.is_set():
            self._gonderici.kapat()
            self._gonderici = None
            self._sureci_oldur(proc)
            return False

        # İlk karelerin gerçekten kodlandığını doğrula
        bitis = time.time() + 8
        while time.time() < bitis and proc.poll() is None:
            if int(self._son_ilerleme.get("frame", "0") or 0) > 0:
                return True
            time.sleep(0.1)
        self._gonderici.kapat()
        self._gonderici = None
        self._sureci_oldur(proc)
        return False

    def _sureci_oldur(self, proc: subprocess.Popen) -> None:
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        if self._mkv is not None:
            self._mkv.unlink(missing_ok=True)

    # ================================================================== çıktı okuma
    def _stderr_oku(self, proc: subprocess.Popen) -> None:
        assert proc.stderr is not None
        for satir in iter(proc.stderr.readline, b""):
            metin = satir.decode("utf-8", "replace").rstrip()
            if metin:
                self._stderr.append(metin)
                logging.debug("ffmpeg: %s", metin)

    def _ilerleme_oku(self, proc: subprocess.Popen) -> None:
        assert proc.stdout is not None
        blok: dict = {}
        for satir in iter(proc.stdout.readline, b""):
            metin = satir.decode("utf-8", "replace").strip()
            if "=" not in metin:
                continue
            anahtar, deger = metin.split("=", 1)
            blok[anahtar] = deger
            if anahtar == "progress":
                self._son_ilerleme = blok
                if self.durum == "kayitta":
                    self.istatistik.emit(self._istatistik_hazirla(blok))
                blok = {}

    def _istatistik_hazirla(self, blok: dict) -> dict:
        gecen = self.gecen_sure
        try:
            boyut = int(blok.get("total_size", "0"))
        except ValueError:
            boyut = 0
        if boyut <= 0 and self._mkv and self._mkv.exists():
            boyut = self._mkv.stat().st_size
        return {
            "sure": gecen,
            "boyut": boyut,
            "saatlik_gb": (boyut / gecen * 3600 / 1024 ** 3) if gecen > 5 else 0.0,
            "fps": blok.get("fps", "0"),
            "atlanan": blok.get("drop_frames", "0"),
            "hiz": blok.get("speed", ""),
            "kalan": max(0.0, self._hedef_sn - gecen) if self._hedef_sn else None,
            "ses_dusen": self._gonderici.dusen if self._gonderici else 0,
        }

    # ================================================================== izleme
    def _izle(self) -> None:
        """Süre dolumu, film bitiş sessizliği, sekme başlığı, disk alanı ve ffmpeg durumunu takip eder."""
        proc = self._proc
        son_disk = 0.0
        son_baslik_kontrol = 0.0
        ses_duyuldu = False
        while self.durum == "kayitta" and not self._durduruluyor:
            if proc is None or proc.poll() is not None:
                with self._kilit:
                    if self._durduruluyor:
                        return
                    self._durduruluyor = True
                hata = "\n".join(list(self._stderr)[-4:])
                logging.error("ffmpeg beklenmedik şekilde kapandı: %s", hata)
                self._durum("bitiriliyor", "Kayıt beklenmedik şekilde durdu, kaydedilen kısım kurtarılıyor...")
                self._bitir_is("Kayıt beklenmedik şekilde durdu (ekran bağlantısı kesilmiş olabilir). "
                               "Kaydedilen kısım korundu.", True)
                return
            if self._hedef_sn and self.gecen_sure >= self._hedef_sn:
                self.durdur("Hedef süre doldu, kayıt bitiriliyor...")
                return

            simdi = time.time()
            # Kayıt başladıktan sonra sayfa sonradan yüklendiyse film adını otomatik yakala
            if (
                not self._algilanan_baslik
                and not self._ozel_baslik
                and getattr(self, "_otomatik_film_adi_aktif", False)
                and not self.test_modu
                and self._ekran is not None
                and (simdi - son_baslik_kontrol) > 4.0
            ):
                son_baslik_kontrol = simdi
                ham = ekrandaki_pencere_basligi(self._ekran)
                okunakli, _ = film_basligi_temizle(ham)
                if okunakli:
                    self._algilanan_baslik = okunakli
                    logging.info("Film adı otomatik algılandı: %s", okunakli)

            # Film sesi en az bir kez başladıktan sonra kesintisiz sessizlik olursa otomatik bitir
            if self._sessizlik_limit_sn > 0:
                if self.ses.son_dummy_ses >= self._baslangic:
                    ses_duyuldu = True
                if ses_duyuldu:
                    self._sessizlik_suresi = max(0.0, simdi - self.ses.son_dummy_ses)
                    if self._sessizlik_suresi >= self._sessizlik_limit_sn:
                        logging.info(
                            "Film bitişi algılandı (%.0f sn sessizlik), kayıt otomatik durduruluyor.",
                            self._sessizlik_suresi,
                        )
                        self.durdur(
                            f"Film bitti ({int(self._sessizlik_limit_sn)} sn boyunca ses kesildi), kayıt tamamlanıyor..."
                        )
                        return
                else:
                    self._sessizlik_suresi = 0.0

            if simdi - son_disk > 10:
                son_disk = simdi
                if bos_alan_gb(self._kayit_dizini) < config.MIN_BOS_ALAN_GB:
                    self.durdur("Disk dolmak üzere! Kayıt güvenle durduruluyor...")
                    return
            time.sleep(0.5)

    # ================================================================== bitirme
    def _bitir_is(self, sebep: str, beklenmedik: bool) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                assert proc.stdin is not None
                proc.stdin.write(b"q")      # ffmpeg'i düzgün kapat (dosyayı sonlandırır)
                proc.stdin.flush()
            except Exception:
                pass
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                logging.warning("ffmpeg kapanmadı, zorla sonlandırılıyor.")
                proc.kill()
                proc.wait(timeout=5)
        self.ses.hedef_ayarla(None)
        if self._gonderici is not None:
            if self._gonderici.dusen:
                logging.warning("Kayıt sırasında %d ses paketi düştü.", self._gonderici.dusen)
            self._gonderici.kapat()
            self._gonderici = None
        self._proc = None

        mkv = self._mkv
        sonuc_yol, mesaj = "", sebep
        if mkv is not None and mkv.exists():
            # Kayıt başında başlık henüz yüklenmemiş ama sonradan algılanmışsa dosya adını güncelle
            hedef_stem = mkv.stem
            if self._algilanan_baslik and hedef_stem.startswith("Kayit_"):
                _, son_ek = film_basligi_temizle(self._algilanan_baslik)
                if son_ek and self._zaman_damgasi:
                    hedef_stem = f"{son_ek}_{self._zaman_damgasi}"

            self.son_film_basligi = self._algilanan_baslik
            self._durum("bitiriliyor", "Video MP4'e aktarılıyor (yeniden kodlama yok, birkaç saniye)...")
            yol = bitmis_kaydi_isle(mkv, kayit_dizini=self._kayit_dizini, hedef_ad=hedef_stem)
            if yol:
                sonuc_yol = str(yol)
                if not beklenmedik:
                    mesaj = sebep if "Film bitti" in (sebep or "") or "Hedef süre" in (sebep or "") else "Kayıt tamamlandı."
            else:
                mesaj = (sebep + "\n" if sebep else "") + \
                        f"MP4'e aktarılamadı; ham kayıt korunuyor:\n{mkv}"
        else:
            mesaj = "Kayıt dosyası oluşmadı."
        self._sessizlik_suresi = 0.0
        self._durduruluyor = False
        self._durum("hazir", "")
        self.kayit_bitti.emit(sonuc_yol, mesaj)

    def _durum(self, durum: str, mesaj: str) -> None:
        self.durum = durum
        self.durum_degisti.emit(durum, mesaj)


def bitmis_kaydi_isle(mkv: Path, kayit_dizini: Path | None = None, hedef_ad: str = "") -> Path | None:
    """MKV'yi kayıt klasörüne MP4 olarak taşır, küçük resmini üretir. Başarılıysa MKV silinir."""
    kok, _, kucuk_dizin, _ = dizin_yollari(kayit_dizini or mkv.parent.parent)
    kok.mkdir(parents=True, exist_ok=True)
    temel_ad = hedef_ad or mkv.stem
    hedef = kok / f"{temel_ad}.mp4"
    n = 2
    while hedef.exists():
        hedef = kok / f"{temel_ad}_{n}.mp4"
        n += 1
    if mkv_den_mp4(mkv, hedef):
        mkv.unlink(missing_ok=True)
        kucuk_resim_olustur(hedef, kucuk_dizin / f"{hedef.stem}.jpg")
        logging.info("Kayıt hazır: %s", hedef)
        return hedef
    # Son çare: MKV'yi kütüphaneye taşı ki kullanıcı yine de izleyebilsin
    if medya_bilgisi(mkv)["sure"] > 1:
        yedek = kok / f"{temel_ad}{mkv.suffix}"
        try:
            mkv.replace(yedek)
            kucuk_resim_olustur(yedek, kucuk_dizin / f"{yedek.stem}.jpg")
            return yedek
        except Exception as e:
            logging.error("MKV taşınamadı: %s", e)
    return None


def yarim_kalanlari_kurtar(kayit_dizini: Path | None = None) -> list[Path]:
    """Program çöktüğünde/kapatıldığında yarım kalan kayıtları MP4'e çevirir."""
    kurtarilan: list[Path] = []
    kontrol_edilecek = [config.GECICI_DIZIN]
    if kayit_dizini is not None:
        _, ozel_gecici, _, _ = dizin_yollari(kayit_dizini)
        if ozel_gecici not in kontrol_edilecek:
            kontrol_edilecek.append(ozel_gecici)

    for gecici in kontrol_edilecek:
        if not gecici.exists():
            continue
        for mkv in sorted(gecici.glob("*.mkv")):
            try:
                with open(mkv, "ab"):
                    pass  # Başka bir süreç yazıyorsa açılamaz
            except OSError:
                continue
            if mkv.stat().st_size < 1024:
                mkv.unlink(missing_ok=True)
                continue
            logging.info("Yarım kalan kayıt kurtarılıyor: %s", mkv)
            yol = bitmis_kaydi_isle(mkv, kayit_dizini=gecici.parent)
            if yol:
                kurtarilan.append(yol)
    return kurtarilan
