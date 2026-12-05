"""Ekranları (monitörleri) DXGI üzerinden listeler.

ffmpeg'in ddagrab yakalayıcısı ekranı 'output_idx' ile seçer; bu numara DXGI çıkış
sırasıdır. Bu yüzden ekranları doğrudan DXGI'dan okuyup hem koordinatı hem
numarayı biliyoruz.
"""
from __future__ import annotations

import ctypes
import logging
import os
import time
from ctypes import POINTER, byref, c_void_p, wintypes
from dataclasses import dataclass

HRESULT = ctypes.c_long
DXGI_ERROR_NOT_FOUND = 0x887A0002 - (1 << 32)
_DPI_AWARENESS_PER_MONITOR_V2 = ctypes.c_void_p(-4)


def _dpi_farkindalik_ac() -> None:
    u32 = ctypes.windll.user32
    try:
        u32.SetProcessDpiAwarenessContext.argtypes = [c_void_p]
        u32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        u32.SetProcessDpiAwarenessContext(_DPI_AWARENESS_PER_MONITOR_V2)
    except Exception:
        pass
    try:
        u32.SetThreadDpiAwarenessContext.argtypes = [c_void_p]
        u32.SetThreadDpiAwarenessContext.restype = c_void_p
        u32.SetThreadDpiAwarenessContext(_DPI_AWARENESS_PER_MONITOR_V2)
    except Exception:
        pass


@dataclass
class Ekran:
    cihaz_adi: str        # \\.\DISPLAY2
    ad: str               # Monitör adı (örn. "Generic PnP Monitor")
    adaptor_idx: int
    cikis_idx: int        # ddagrab output_idx
    adaptor_adi: str
    x: int
    y: int
    genislik: int
    yukseklik: int
    birincil: bool

    @property
    def etiket(self) -> str:
        tur = "Ana ekran" if self.birincil else "Ek ekran"
        no = self.cihaz_adi.replace("\\\\.\\", "")
        return f"{tur} - {self.ad} ({self.genislik}x{self.yukseklik}) [{no}]"


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]


IID_IDXGIFactory1 = GUID(0x770AAE78, 0xF26F, 0x4DBA,
                         (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87))


class DXGI_OUTPUT_DESC(ctypes.Structure):
    _fields_ = [("DeviceName", wintypes.WCHAR * 32), ("DesktopCoordinates", wintypes.RECT),
                ("AttachedToDesktop", wintypes.BOOL), ("Rotation", ctypes.c_int),
                ("Monitor", wintypes.HMONITOR)]


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class DXGI_ADAPTER_DESC1(ctypes.Structure):
    _fields_ = [("Description", wintypes.WCHAR * 128), ("VendorId", ctypes.c_uint),
                ("DeviceId", ctypes.c_uint), ("SubSysId", ctypes.c_uint), ("Revision", ctypes.c_uint),
                ("DedicatedVideoMemory", ctypes.c_size_t), ("DedicatedSystemMemory", ctypes.c_size_t),
                ("SharedSystemMemory", ctypes.c_size_t), ("AdapterLuid", LUID), ("Flags", ctypes.c_uint)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32)]


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                ("DeviceString", wintypes.WCHAR * 128), ("StateFlags", wintypes.DWORD),
                ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]


def _com(obj: c_void_p, index: int, *argtypes):
    vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(HRESULT, c_void_p, *argtypes)
    return lambda *args: proto(vtbl[index])(obj, *args)


def _release(obj: c_void_p) -> None:
    if obj:
        vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vtbl[2])(obj)


def _monitor_adi(cihaz_adi: str) -> str:
    dd = DISPLAY_DEVICEW()
    dd.cb = ctypes.sizeof(dd)
    if ctypes.windll.user32.EnumDisplayDevicesW(cihaz_adi, 0, byref(dd), 0):
        return dd.DeviceString or "Monitör"
    return "Monitör"


def ekranlari_listele() -> list[Ekran]:
    _dpi_farkindalik_ac()
    sonuc: list[Ekran] = []
    factory = c_void_p()
    try:
        hr = ctypes.windll.dxgi.CreateDXGIFactory1(byref(IID_IDXGIFactory1), byref(factory))
        if hr != 0:
            raise OSError(f"CreateDXGIFactory1 hata {hr:#x}")
        a = 0
        while True:
            adapter = c_void_p()
            hr = _com(factory, 12, ctypes.c_uint, POINTER(c_void_p))(a, byref(adapter))  # EnumAdapters1
            if hr == DXGI_ERROR_NOT_FOUND or hr != 0:
                break
            adesc = DXGI_ADAPTER_DESC1()
            _com(adapter, 10, POINTER(DXGI_ADAPTER_DESC1))(byref(adesc))  # GetDesc1
            o = 0
            while True:
                output = c_void_p()
                hr = _com(adapter, 7, ctypes.c_uint, POINTER(c_void_p))(o, byref(output))  # EnumOutputs
                if hr != 0:
                    break
                d = DXGI_OUTPUT_DESC()
                _com(output, 7, POINTER(DXGI_OUTPUT_DESC))(byref(d))  # GetDesc
                if d.AttachedToDesktop:
                    mi = MONITORINFO()
                    mi.cbSize = ctypes.sizeof(mi)
                    ctypes.windll.user32.GetMonitorInfoW(d.Monitor, byref(mi))
                    r = d.DesktopCoordinates
                    sonuc.append(Ekran(
                        cihaz_adi=d.DeviceName, ad=_monitor_adi(d.DeviceName),
                        adaptor_idx=a, cikis_idx=o, adaptor_adi=adesc.Description,
                        x=r.left, y=r.top, genislik=r.right - r.left, yukseklik=r.bottom - r.top,
                        birincil=bool(mi.dwFlags & 1)))
                _release(output)
                o += 1
            _release(adapter)
            a += 1
    except Exception as e:
        logging.error("Ekranlar listelenemedi: %s", e)
    finally:
        _release(factory)
    # Aynı ekran birden fazla adaptörde görünebilir (hibrit grafik); ilkini tut
    tekil: dict[str, Ekran] = {}
    for e in sonuc:
        tekil.setdefault(e.cihaz_adi, e)
    return sorted(tekil.values(), key=lambda e: (not e.birincil, e.x, e.y))


def dummy_ekrani_bul(ekranlar: list[Ekran], tercih: str = "") -> Ekran | None:
    """Kayıtlı tercih varsa onu, yoksa ana ekran olmayan ilk ekranı döndürür."""
    if tercih:
        for e in ekranlar:
            if e.cihaz_adi == tercih:
                return e
    for e in ekranlar:
        if not e.birincil:
            return e
    return None


@dataclass
class AcikPencere:
    hwnd: int
    pid: int
    exe: str
    baslik: str
    ekran_cihaz_adi: str

    @property
    def etiket(self) -> str:
        ekran = self.ekran_cihaz_adi.replace("\\\\.\\", "") or "?"
        baslik = self.baslik if len(self.baslik) <= 48 else self.baslik[:45] + "..."
        return f"[{ekran}] {self.exe} - {baslik}"


_MEDYA_EXELER = {
    "chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe", "firefox.exe",
    "vlc.exe", "mpv.exe", "mpc-hc64.exe", "mpc-hc.exe", "potplayermini64.exe",
    "kmplayer.exe", "wmplayer.exe",
}
_YOKSAYILAN_SINIFLAR = {"Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"}


def _pid_exe_adi(pid: int) -> str:
    if not pid:
        return ""
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        sz = wintypes.DWORD(512)
        if ctypes.windll.kernel32.QueryFullProcessImageNameW(h, 0, buf, byref(sz)):
            return os.path.basename(buf.value)
    finally:
        ctypes.windll.kernel32.CloseHandle(h)
    return ""


def _cloaked_mi(hwnd: int) -> bool:
    cloaked = ctypes.c_int(0)
    try:
        hr = ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, byref(cloaked), ctypes.sizeof(cloaked))
        return hr == 0 and cloaked.value != 0
    except Exception:
        return False


def acik_pencereleri_listele(ekranlar: list[Ekran] | None = None) -> list[AcikPencere]:
    """Kullanıcının taşıyabileceği görünür uygulama pencerelerini listeler."""
    _dpi_farkindalik_ac()
    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    kendi_pid = os.getpid()
    sonuc: list[AcikPencere] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _topla(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd) or _cloaked_mi(hwnd):
            return True
        # Araç pencerelerini (GWL_EXSTYLE & WS_EX_TOOLWINDOW) atla
        exstyle = user32.GetWindowLongW(hwnd, -20)
        if exstyle & 0x00000080:
            return True
        uzunluk = user32.GetWindowTextLengthW(hwnd)
        if uzunluk <= 0:
            return True
        sinif_buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, sinif_buf, 128)
        if sinif_buf.value in _YOKSAYILAN_SINIFLAR:
            return True

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, byref(pid))
        if pid.value == kendi_pid:
            return True

        rc = wintypes.RECT()
        user32.GetWindowRect(hwnd, byref(rc))
        if not user32.IsIconic(hwnd) and ((rc.right - rc.left) < 120 or (rc.bottom - rc.top) < 80):
            return True

        buf = ctypes.create_unicode_buffer(uzunluk + 1)
        user32.GetWindowTextW(hwnd, buf, uzunluk + 1)
        baslik = buf.value.strip()
        if not baslik:
            return True

        cihaz = ""
        if ekranlar and not user32.IsIconic(hwnd):
            cx = (rc.left + rc.right) // 2
            cy = (rc.top + rc.bottom) // 2
            for e in ekranlar:
                if e.x <= cx < e.x + e.genislik and e.y <= cy < e.y + e.yukseklik:
                    cihaz = e.cihaz_adi
                    break
        if not cihaz:
            hmon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
            mi = MONITORINFOEXW()
            mi.cbSize = ctypes.sizeof(mi)
            if hmon and user32.GetMonitorInfoW(hmon, byref(mi)):
                cihaz = mi.szDevice

        exe = _pid_exe_adi(pid.value) or f"pid:{pid.value}"
        sonuc.append(AcikPencere(hwnd=int(hwnd), pid=int(pid.value), exe=exe,
                                 baslik=baslik, ekran_cihaz_adi=cihaz))
        return True

    user32.EnumWindows(WNDENUMPROC(_topla), 0)
    # Tarayıcı ve medya oynatıcıları üstte göster
    sonuc.sort(key=lambda p: (p.exe.lower() not in _MEDYA_EXELER, p.exe.lower(), p.baslik.lower()))
    return sonuc


def pencereyi_ekrana_tasi(hwnd: int, ekran: Ekran, tam_ekran: bool = True) -> bool:
    """Seçili pencereyi hedef ekrana taşır; tam_ekran True ise F11 / tam ekran moduna alır."""
    _dpi_farkindalik_ac()
    user32 = ctypes.windll.user32
    if not user32.IsWindow(hwnd):
        return False
    SW_RESTORE = 9
    SW_MAXIMIZE = 3
    SWP_NOZORDER = 0x0004
    SWP_SHOWWINDOW = 0x0040

    try:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, byref(pid))
        exe = (_pid_exe_adi(pid.value) or "").lower()

        # Ana ekrana geri alırken önce varsa F11 tam ekrandan çıkar
        if not tam_ekran and tam_ekran_mi(hwnd):
            tus_gonder(hwnd, VK_F11)
            time.sleep(0.08)

        if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
            time.sleep(0.04)

        w = max(640, min(1280, ekran.genislik - 80))
        h = max(480, min(760, ekran.yukseklik - 80))
        x = ekran.x + max(0, (ekran.genislik - w) // 2)
        y = ekran.y + max(0, (ekran.yukseklik - h) // 2)
        ok = bool(user32.SetWindowPos(hwnd, 0, x, y, w, h, SWP_NOZORDER | SWP_SHOWWINDOW))

        if tam_ekran:
            user32.ShowWindow(hwnd, SW_MAXIMIZE)
            pencereyi_one_getir(hwnd)
            time.sleep(0.08)
            # Tarayıcı ve medya oynatıcılarda gerçek kenarsız tam ekran (F11) uygula
            if exe in _MEDYA_EXELER and not tam_ekran_mi(hwnd, ekran):
                tus_gonder(hwnd, VK_F11)
        else:
            pencereyi_one_getir(hwnd)
        return ok
    except Exception as e:
        logging.warning("Pencere taşınamadı (hwnd=%s): %s", hwnd, e)
        return False


# ================================================================== Win32 SendInput (Tam Ekran & Önizleme Fare Kontrolü)
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_RETURN = 0x0D
VK_BACK = 0x08
VK_TAB = 0x09
VK_DELETE = 0x2E
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_HOME = 0x24
VK_END = 0x23
VK_PRIOR = 0x21
VK_NEXT = 0x22
VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_MENU = 0x12
VK_F = 0x46
VK_F5 = 0x74
VK_F11 = 0x7A

_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004

_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_VIRTUALDESK = 0x4000
_MOUSEEVENTF_ABSOLUTE = 0x8000


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


def tam_ekran_mi(hwnd: int, ekran: Ekran | None = None) -> bool:
    """Pencerenin görev çubuğunu da gizleyen gerçek kenarsız tam ekranda (F11) olup olmadığını kontrol eder."""
    user32 = ctypes.windll.user32
    if not user32.IsWindow(hwnd) or user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):
        return False
    rc = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, byref(rc)):
        return False
    if ekran is not None:
        return (
            abs(rc.left - ekran.x) <= 2
            and abs(rc.top - ekran.y) <= 2
            and abs((rc.right - rc.left) - ekran.genislik) <= 4
            and abs((rc.bottom - rc.top) - ekran.yukseklik) <= 4
        )
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    hmon = user32.MonitorFromWindow(hwnd, 2)
    mi = MONITORINFOEXW()
    mi.cbSize = ctypes.sizeof(mi)
    if hmon and user32.GetMonitorInfoW(hmon, byref(mi)):
        mr = mi.rcMonitor
        return (
            abs(rc.left - mr.left) <= 2
            and abs(rc.top - mr.top) <= 2
            and abs(rc.right - mr.right) <= 4
            and abs(rc.bottom - mr.bottom) <= 4
        )
    return False


def pencereyi_one_getir(hwnd: int) -> bool:
    """Hedef pencereyi ön plana (Foreground) taşır ki tuş vuruşlarını alabilsin."""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    if not user32.IsWindow(hwnd):
        return False
    try:
        fg = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        hedef_tid = user32.GetWindowThreadProcessId(hwnd, None)
        baglandi_fg = False
        baglandi_hedef = False
        if fg_tid and fg_tid != cur_tid:
            baglandi_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        if hedef_tid and hedef_tid != cur_tid and hedef_tid != fg_tid:
            baglandi_hedef = bool(user32.AttachThreadInput(cur_tid, hedef_tid, True))
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.SetFocus(hwnd)
        finally:
            if baglandi_hedef:
                user32.AttachThreadInput(cur_tid, hedef_tid, False)
            if baglandi_fg:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        return True
    except Exception as e:
        logging.debug("Pencere öne getirilemedi: %s", e)
        return False


def tus_gonder(hwnd: int | None, vk_code: int) -> bool:
    """İstenen sanal tuşu (ör. F11, F, Space, Esc, Ok tuşları) hedef pencereye gönderir."""
    user32 = ctypes.windll.user32
    if hwnd and user32.IsWindow(hwnd):
        if user32.GetForegroundWindow() != hwnd:
            pencereyi_one_getir(hwnd)
            time.sleep(0.02)
    girisler = (_INPUT * 2)()
    girisler[0].type = _INPUT_KEYBOARD
    girisler[0].u.ki = _KEYBDINPUT(wVk=vk_code, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
    girisler[1].type = _INPUT_KEYBOARD
    girisler[1].u.ki = _KEYBDINPUT(wVk=vk_code, wScan=0, dwFlags=_KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
    gonderilen = user32.SendInput(2, byref(girisler), ctypes.sizeof(_INPUT))
    return gonderilen == 2


def kisayol_tus_gonder(hwnd: int | None, mod_vkler: list[int], ana_vk: int) -> bool:
    """Ctrl+V, Ctrl+A, Ctrl+L gibi kısayol tuş kombinasyonlarını hedef pencereye gönderir."""
    user32 = ctypes.windll.user32
    if hwnd and user32.IsWindow(hwnd):
        if user32.GetForegroundWindow() != hwnd:
            pencereyi_one_getir(hwnd)
            time.sleep(0.02)
    toplam = len(mod_vkler) * 2 + 2
    girisler = (_INPUT * toplam)()
    idx = 0
    for m in mod_vkler:
        girisler[idx].type = _INPUT_KEYBOARD
        girisler[idx].u.ki = _KEYBDINPUT(wVk=m, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
        idx += 1
    girisler[idx].type = _INPUT_KEYBOARD
    girisler[idx].u.ki = _KEYBDINPUT(wVk=ana_vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
    idx += 1
    girisler[idx].type = _INPUT_KEYBOARD
    girisler[idx].u.ki = _KEYBDINPUT(wVk=ana_vk, wScan=0, dwFlags=_KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
    idx += 1
    for m in reversed(mod_vkler):
        girisler[idx].type = _INPUT_KEYBOARD
        girisler[idx].u.ki = _KEYBDINPUT(wVk=m, wScan=0, dwFlags=_KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
        idx += 1
    return user32.SendInput(toplam, byref(girisler), ctypes.sizeof(_INPUT)) == toplam


def metin_gonder(hwnd: int | None, metin: str) -> bool:
    """Türkçe karakterler ve semboller dahil Unicode metni doğrudan hedef pencereye yazar."""
    if not metin:
        return False
    user32 = ctypes.windll.user32
    if hwnd and user32.IsWindow(hwnd):
        if user32.GetForegroundWindow() != hwnd:
            pencereyi_one_getir(hwnd)
            time.sleep(0.02)
    kodlar = [ord(c) for c in metin if ord(c) >= 32 and ord(c) <= 0xFFFF]
    if not kodlar:
        return False
    toplam = len(kodlar) * 2
    girisler = (_INPUT * toplam)()
    for i, kod in enumerate(kodlar):
        girisler[2 * i].type = _INPUT_KEYBOARD
        girisler[2 * i].u.ki = _KEYBDINPUT(wVk=0, wScan=kod, dwFlags=_KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
        girisler[2 * i + 1].type = _INPUT_KEYBOARD
        girisler[2 * i + 1].u.ki = _KEYBDINPUT(
            wVk=0, wScan=kod, dwFlags=_KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP, time=0, dwExtraInfo=0
        )
    return user32.SendInput(toplam, byref(girisler), ctypes.sizeof(_INPUT)) == toplam


def ekrandaki_pencere_basligi(ekran: Ekran) -> str:
    """Belirtilen ekrandaki en üst görünür uygulama penceresinin başlığını döndürür."""
    hwnd = ekrandaki_ust_pencereyi_bul(ekran)
    if not hwnd:
        return ""
    user32 = ctypes.windll.user32
    uzunluk = user32.GetWindowTextLengthW(hwnd)
    if uzunluk <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(uzunluk + 1)
    user32.GetWindowTextW(hwnd, buf, uzunluk + 1)
    return buf.value.strip()


def ekrandaki_ust_pencereyi_bul(ekran: Ekran) -> int | None:
    """Belirtilen ekranda Z-sırasına göre en üstteki görünür uygulama penceresinin HWND'sini döndürür."""
    _dpi_farkindalik_ac()
    user32 = ctypes.windll.user32
    kendi_pid = os.getpid()
    sonuc: list[int] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _ara(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd) or _cloaked_mi(hwnd):
            return True
        if user32.GetWindowLongW(hwnd, -20) & 0x00000080:
            return True
        if user32.GetWindowTextLengthW(hwnd) <= 0:
            return True
        sinif_buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, sinif_buf, 128)
        if sinif_buf.value in _YOKSAYILAN_SINIFLAR:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, byref(pid))
        if pid.value == kendi_pid:
            return True
        rc = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, byref(rc)):
            return True
        cx = (rc.left + rc.right) // 2
        cy = (rc.top + rc.bottom) // 2
        if ekran.x <= cx < ekran.x + ekran.genislik and ekran.y <= cy < ekran.y + ekran.yukseklik:
            sonuc.append(int(hwnd))
            return False  # Z-order en üstteki bulundu
        return True

    user32.EnumWindows(WNDENUMPROC(_ara), 0)
    return sonuc[0] if sonuc else None


def _fare_olayi_gonder(bayrak: int, veri: int = 0, dx: int = 0, dy: int = 0) -> None:
    inp = _INPUT()
    inp.type = _INPUT_MOUSE
    inp.u.mi = _MOUSEINPUT(
        dx=int(dx),
        dy=int(dy),
        mouseData=wintypes.DWORD(veri & 0xFFFFFFFF),
        dwFlags=bayrak,
        time=0,
        dwExtraInfo=0,
    )
    ctypes.windll.user32.SendInput(1, byref(inp), ctypes.sizeof(_INPUT))


def _mutlak_fare_tasi(x: int, y: int) -> None:
    """Hem SetCursorPos hem donanımsal SendInput(VIRTUALDESK) ile imleci taşır;
    tarayıcı içindeki iframe video oynatıcılarının (Rapidrame, YouTube vb.) hover/hit-test yapmasını sağlar."""
    user32 = ctypes.windll.user32
    vx = user32.GetSystemMetrics(76)
    vy = user32.GetSystemMetrics(77)
    vw = max(2, user32.GetSystemMetrics(78))
    vh = max(2, user32.GetSystemMetrics(79))
    nx = int(round((int(x) - vx) * 65535 / (vw - 1)))
    ny = int(round((int(y) - vy) * 65535 / (vh - 1)))
    user32.SetCursorPos(int(x), int(y))
    _fare_olayi_gonder(_MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE | _MOUSEEVENTF_VIRTUALDESK, 0, nx, ny)


def _noktadaki_pencereyi_odakla(x: int, y: int) -> None:
    """(x, y) noktasındaki üst düzey uygulama penceresini ön plana getirir."""
    user32 = ctypes.windll.user32
    try:
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        alt_hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
        if not alt_hwnd:
            return
        ust_hwnd = user32.GetAncestor(alt_hwnd, 2) or alt_hwnd
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(ust_hwnd, byref(pid))
        if pid.value and pid.value != os.getpid():
            if user32.GetForegroundWindow() != ust_hwnd:
                pencereyi_one_getir(int(ust_hwnd))
                time.sleep(0.025)
    except Exception as e:
        logging.debug("Noktadaki pencere odaklanamadı: %s", e)


def uzak_fare_tikla(x: int, y: int, buton: str = "sol", cift: bool = False) -> None:
    """İmleci Dummy ekrandaki (x, y) noktasına götürür, video oynatıcı çubuğunu uyandırıp tıklar ve geri döner."""
    _dpi_farkindalik_ac()
    user32 = ctypes.windll.user32
    eski = wintypes.POINT()
    user32.GetCursorPos(byref(eski))
    if buton == "sag":
        bas, birak = _MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP
    elif buton == "orta":
        bas, birak = _MOUSEEVENTF_MIDDLEDOWN, _MOUSEEVENTF_MIDDLEUP
    else:
        bas, birak = _MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP
    try:
        _noktadaki_pencereyi_odakla(x, y)
        # Küçük ön-hareket ile hem iframe hit-test'ini hem oynatıcı alt çubuğunu uyandır
        _mutlak_fare_tasi(int(x) - 2, int(y))
        time.sleep(0.018)
        _mutlak_fare_tasi(int(x), int(y))
        time.sleep(0.032)
        tekrar = 2 if cift else 1
        for i in range(tekrar):
            _fare_olayi_gonder(bas)
            time.sleep(0.035)
            _fare_olayi_gonder(birak)
            if i + 1 < tekrar:
                time.sleep(0.055)
        # Tarayıcı iframe'inin click olayını tamamlaması için kısa bekleme
        time.sleep(0.085)
    finally:
        user32.SetCursorPos(eski.x, eski.y)


def uzak_fare_surukle(x1: int, y1: int, x2: int, y2: int) -> None:
    """Dummy ekranda (x1, y1) noktasından (x2, y2) noktasına sürükle-bırak (film sarma / kaydırma çubuğu) yapar."""
    _dpi_farkindalik_ac()
    user32 = ctypes.windll.user32
    eski = wintypes.POINT()
    user32.GetCursorPos(byref(eski))
    try:
        _noktadaki_pencereyi_odakla(x1, y1)
        _mutlak_fare_tasi(int(x1), int(y1))
        time.sleep(0.030)
        _fare_olayi_gonder(_MOUSEEVENTF_LEFTDOWN)
        adim = 6
        for i in range(1, adim + 1):
            ix = int(round(x1 + (x2 - x1) * i / adim))
            iy = int(round(y1 + (y2 - y1) * i / adim))
            _mutlak_fare_tasi(ix, iy)
            time.sleep(0.015)
        _fare_olayi_gonder(_MOUSEEVENTF_LEFTUP)
        time.sleep(0.075)
    finally:
        user32.SetCursorPos(eski.x, eski.y)


def uzak_fare_tekerlek(x: int, y: int, delta: int) -> None:
    """Dummy ekrandaki (x, y) noktasında fare tekerleği kaydırması yapar ve imleci eski yerine döndürür."""
    _dpi_farkindalik_ac()
    user32 = ctypes.windll.user32
    eski = wintypes.POINT()
    user32.GetCursorPos(byref(eski))
    try:
        _noktadaki_pencereyi_odakla(x, y)
        _mutlak_fare_tasi(int(x), int(y))
        time.sleep(0.020)
        _fare_olayi_gonder(_MOUSEEVENTF_WHEEL, int(delta))
        time.sleep(0.035)
    finally:
        user32.SetCursorPos(eski.x, eski.y)


def uzak_fare_uyandir(x: int, y: int) -> None:
    """Video oynatıcı alt çubuğunu görünür yapmak için imleci anlık olarak (x, y) üzerinde gezdirip geri alır."""
    _dpi_farkindalik_ac()
    user32 = ctypes.windll.user32
    eski = wintypes.POINT()
    user32.GetCursorPos(byref(eski))
    try:
        _noktadaki_pencereyi_odakla(x, y)
        _mutlak_fare_tasi(int(x) - 12, int(y))
        time.sleep(0.025)
        _mutlak_fare_tasi(int(x) + 12, int(y) + 4)
        time.sleep(0.045)
    finally:
        user32.SetCursorPos(eski.x, eski.y)


