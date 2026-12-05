"""Windows'a özgü yardımcılar: uyku engelleme, alt süreçleri programla birlikte kapatma."""
from __future__ import annotations

import ctypes
import logging
import subprocess

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

# Konsol penceresi açmadan alt süreç başlatmak için
CREATE_NO_WINDOW = 0x08000000


def uykuyu_engelle(aktif: bool) -> None:
    """Kayıt sürerken bilgisayarın ve ekranların (dummy dahil) uykuya geçmesini engeller."""
    try:
        if aktif:
            ctypes.windll.kernel32.SetThreadExecutionState(
                ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
        else:
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
    except Exception as e:
        logging.warning("Uyku ayarı değiştirilemedi: %s", e)


class _IsNesnesi:
    """Program kapanırsa (çökse bile) ffmpeg'in de kapanmasını sağlayan Windows Job Object."""

    def __init__(self) -> None:
        self.handle = None
        try:
            import win32job
            self.handle = win32job.CreateJobObject(None, "")
            bilgi = win32job.QueryInformationJobObject(
                self.handle, win32job.JobObjectExtendedLimitInformation)
            bilgi["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(
                self.handle, win32job.JobObjectExtendedLimitInformation, bilgi)
        except Exception as e:
            logging.warning("Job object oluşturulamadı (kritik değil): %s", e)
            self.handle = None

    def ekle(self, proc: subprocess.Popen) -> None:
        if not self.handle:
            return
        try:
            import win32api
            import win32con
            import win32job
            h = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, proc.pid)
            win32job.AssignProcessToJobObject(self.handle, h)
            win32api.CloseHandle(h)
        except Exception as e:
            logging.debug("Süreç job object'e eklenemedi: %s", e)


_is_nesnesi: _IsNesnesi | None = None


def sureci_bagla(proc: subprocess.Popen) -> None:
    global _is_nesnesi
    if _is_nesnesi is None:
        _is_nesnesi = _IsNesnesi()
    _is_nesnesi.ekle(proc)
