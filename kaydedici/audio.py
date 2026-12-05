"""Dummy plug'ın ses çıkışını (WASAPI loopback) yakalar ve ses yönlendirmeyi yönetir.

Özellikler:
- Seçili dummy plug (HDMI/Display Audio) çıkışının Windows ses seviyesini %100 yapar.
- Dummy ekranda çalışan film/tarayıcı uygulamasının sesini otomatik olarak dummy ses
  cihazına yönlendirebilir (Windows.Media.Internal.AudioPolicyConfig); böylece ana
  bilgisayar hoparlörünüze dokunulmaz.
- Yedek loopback koruması: Dummy cihaz sessizken ana hoparlörde ses çalıyorsa (henüz
  yönlendirilmemiş uygulama gibi durumlarda) otomatik olarak ana hoparlörü yakalar,
  böylece kayıt asla sessiz kalmaz.
"""
from __future__ import annotations

import collections
import ctypes
import logging
import os
import sys
import threading
import time
import uuid
import winreg
from ctypes import POINTER, byref, c_void_p, wintypes
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pyaudiowpatch as pyaudio

# Dummy plug / HDMI ses çıkışlarını tanımak için ipuçları
_DUMMY_IPUCLARI = ("display audio", "hdmi", "displayport", "nvidia high definition",
                   "amd high definition", "dummy", "generic pnp", "monitor", "hdp-")
_HOPARLOR_IPUCLARI = ("hoparlör", "speaker", "realtek", "headphone", "kulaklık")
_KENDI_EXELER = {
    "python.exe", "pythonw.exe", "dummycast.exe",
    os.path.basename(sys.executable or "").lower(),
} - {""}
_YASAKLI_YONLENDIRME_EXELER = _KENDI_EXELER | {
    "explorer.exe", "audiodg.exe",
    "svchost.exe", "systemsettings.exe", "shellexperiencehost.exe", "searchhost.exe",
}
_DEFAULT_ENDPOINT_REG_YOLU = r"Software\Microsoft\Multimedia\Audio\DefaultEndpoint"


def cihaz_hoparlor_mu(ad: str) -> bool:
    k = (ad or "").lower()
    return any(i in k for i in _HOPARLOR_IPUCLARI)


def cihaz_dummy_mi(ad: str) -> bool:
    k = (ad or "").lower()
    return any(i in k for i in _DUMMY_IPUCLARI) and not cihaz_hoparlor_mu(ad)


# Windows AudioPolicyConfig, PolicyConfig & WASAPI COM kimlikleri
_IID_AUDIO_POLICY_FACTORY = "{ab3d4648-e242-459f-b02f-541c70306324}"
_DEVINTERFACE_AUDIO_RENDER = "{e6327cad-dcec-4949-ae8a-991e976a79d2}"
_CLSID_MMDeviceEnumerator = "{bcde0395-e52f-467c-8e3d-c4579291692e}"
_IID_IMMDeviceEnumerator = "{a95664d2-9614-4f35-a746-de8db63617e6}"
_CLSID_PolicyConfigClient = "{870af99c-171d-4f9e-af0d-e63df40c2bc9}"
_IID_IPolicyConfig = "{f8679f50-850a-41cf-9c72-430f290290c8}"
_IID_IAudioSessionManager2 = "{77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f}"
_IID_IAudioSessionControl2 = "{bfb7ff88-7239-4fc9-8fa2-07c950be9c6d}"
_IID_IAudioEndpointVolume = "{5cdf2c82-841e-4546-9722-0cf74078229a}"
_IID_ISimpleAudioVolume = "{87ce5498-68d6-44e5-9215-6da47ef883d8}"
_PKEY_FRIENDLY_NAME_FMTID = "{a45c254e-df1c-4efd-8020-67d146a850e0}"


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def from_str(cls, s: str) -> "_GUID":
        return cls.from_buffer_copy(uuid.UUID(s).bytes_le)


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", wintypes.DWORD)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort),
                ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("val", ctypes.c_wchar_p), ("p2", ctypes.c_void_p)]


def _com_call(obj: c_void_p, index: int, *argtypes):
    vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, *argtypes)(vtbl[index])


def _com_release(obj: c_void_p | None) -> None:
    if obj:
        try:
            vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vtbl[2])(obj)
        except Exception:
            pass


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


def _endpoint_listele() -> list[tuple[str, str, c_void_p]]:
    """Aktif ses çıkış (render) cihazlarının (ad, id, IMMDevice*) listesini döndürür.
    Çağıran IMMDevice* işaretçilerini _com_release ile serbest bırakmalıdır."""
    ole32 = ctypes.windll.ole32
    ole32.CoInitialize(None)
    enum = c_void_p()
    coll = c_void_p()
    sonuc: list[tuple[str, str, c_void_p]] = []
    try:
        clsid = _GUID.from_str(_CLSID_MMDeviceEnumerator)
        iid = _GUID.from_str(_IID_IMMDeviceEnumerator)
        hr = ole32.CoCreateInstance(byref(clsid), None, 1, byref(iid), byref(enum))
        if hr != 0 or not enum:
            return []
        hr = _com_call(enum, 3, ctypes.c_int, wintypes.DWORD, POINTER(c_void_p))(enum, 0, 1, byref(coll))
        if hr != 0 or not coll:
            return []
        cnt = ctypes.c_uint()
        _com_call(coll, 3, POINTER(ctypes.c_uint))(coll, byref(cnt))
        pkey = _PROPERTYKEY(_GUID.from_str(_PKEY_FRIENDLY_NAME_FMTID), 14)
        for i in range(cnt.value):
            dev = c_void_p()
            if _com_call(coll, 4, ctypes.c_uint, POINTER(c_void_p))(coll, i, byref(dev)) != 0 or not dev:
                continue
            dev_id = ctypes.c_wchar_p()
            _com_call(dev, 5, POINTER(ctypes.c_wchar_p))(dev, byref(dev_id))
            store = c_void_p()
            ad = ""
            if _com_call(dev, 4, wintypes.DWORD, POINTER(c_void_p))(dev, 0, byref(store)) == 0 and store:
                pv = _PROPVARIANT()
                if _com_call(store, 5, POINTER(_PROPERTYKEY), POINTER(_PROPVARIANT))(store, byref(pkey), byref(pv)) == 0:
                    ad = pv.val or ""
                _com_release(store)
            id_str = dev_id.value or ""
            if dev_id:
                ole32.CoTaskMemFree(dev_id)
            sonuc.append((ad, id_str, dev))
    except Exception as e:
        logging.debug("Endpoint listeleme hatası: %s", e)
    finally:
        _com_release(coll)
        _com_release(enum)
    return sonuc


def _exe_pidleri_bul(exeler: set[str]) -> list[tuple[int, str]]:
    """Çalışan süreçler arasından adı `exeler` kümesinde olanların (pid, exe) listesini verir."""
    hedef = {e.lower() for e in exeler if e}
    if not hedef:
        return []

    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
    if snap == ctypes.c_void_p(-1).value or not snap:
        return []
    sonuc: list[tuple[int, str]] = []
    try:
        pe = _PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if k32.Process32FirstW(snap, byref(pe)):
            while True:
                ad = pe.szExeFile
                if ad and ad.lower() in hedef and pe.th32ProcessID > 0:
                    sonuc.append((int(pe.th32ProcessID), ad))
                if not k32.Process32NextW(snap, byref(pe)):
                    break
    finally:
        k32.CloseHandle(snap)
    return sonuc


def _kayit_defteri_yonlendirme_temizle(exeler: set[str]) -> None:
    """HKCU DefaultEndpoint altındaki kalıcı uygulama ses yönlendirme değerlerini temizler."""
    hedef = {e.lower() for e in exeler if e}
    if not hedef:
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _DEFAULT_ENDPOINT_REG_YOLU, 0, winreg.KEY_READ) as ana:
            alt_adlar: list[str] = []
            i = 0
            while True:
                try:
                    alt_adlar.append(winreg.EnumKey(ana, i))
                    i += 1
                except OSError:
                    break
        for alt in alt_adlar:
            tam_yol = f"{_DEFAULT_ENDPOINT_REG_YOLU}\\{alt}"
            try:
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, tam_yol, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE
                ) as k:
                    try:
                        varsayilan_deger, _ = winreg.QueryValueEx(k, "")
                    except OSError:
                        continue
                    exe_adi = os.path.basename(str(varsayilan_deger)).lower()
                    if exe_adi not in hedef:
                        continue
                    silinecekler: list[str] = []
                    j = 0
                    while True:
                        try:
                            val_adi, _, _ = winreg.EnumValue(k, j)
                            if val_adi:
                                silinecekler.append(val_adi)
                            j += 1
                        except OSError:
                            break
                    for val_adi in silinecekler:
                        try:
                            winreg.DeleteValue(k, val_adi)
                        except OSError:
                            pass
            except OSError:
                pass
    except OSError:
        pass


def ana_hoparloru_varsayilan_yap(zorla: bool = False, ses_kontrol: bool = False) -> str | None:
    """Windows Dummy Plug'ı sistemin varsayılan hoparlörü yaptıysa tüm rolleri (oyun/medya/iletişim)
    gerçek ana hoparlöre (ör. Realtek / Kulaklık) geri döndürür."""
    ole32 = ctypes.windll.ole32
    ole32.CoInitialize(None)
    ep_list = _endpoint_listele()
    if not ep_list:
        return None

    ana_hoparlor: tuple[str, str, c_void_p] | None = None
    id_haritasi: dict[str, str] = {}
    try:
        for ad, dev_id, dev in ep_list:
            id_haritasi[dev_id] = ad
            if ana_hoparlor is None and cihaz_hoparlor_mu(ad) and not cihaz_dummy_mi(ad):
                ana_hoparlor = (ad, dev_id, dev)
        if ana_hoparlor is None:
            for ad, dev_id, dev in ep_list:
                if not cihaz_dummy_mi(ad):
                    ana_hoparlor = (ad, dev_id, dev)
                    break
        if ana_hoparlor is None:
            return None

        hedef_ad, hedef_id, hedef_dev = ana_hoparlor
        degismeli = zorla

        if not degismeli:
            enum = c_void_p()
            try:
                clsid = _GUID.from_str(_CLSID_MMDeviceEnumerator)
                iid = _GUID.from_str(_IID_IMMDeviceEnumerator)
                if ole32.CoCreateInstance(byref(clsid), None, 1, byref(iid), byref(enum)) == 0 and enum:
                    for role in (0, 1, 2):
                        d = c_void_p()
                        if _com_call(enum, 4, ctypes.c_int, ctypes.c_int, POINTER(c_void_p))(
                            enum, 0, role, byref(d)
                        ) == 0 and d:
                            did = ctypes.c_wchar_p()
                            _com_call(d, 5, POINTER(ctypes.c_wchar_p))(d, byref(did))
                            mevcut_id = did.value or ""
                            if did:
                                ole32.CoTaskMemFree(did)
                            _com_release(d)
                            mevcut_ad = id_haritasi.get(mevcut_id, "")
                            if mevcut_id != hedef_id and cihaz_dummy_mi(mevcut_ad):
                                degismeli = True
                                break
            finally:
                _com_release(enum)

        degisti = False
        if degismeli:
            pc = c_void_p()
            try:
                clsid_pc = _GUID.from_str(_CLSID_PolicyConfigClient)
                iid_pc = _GUID.from_str(_IID_IPolicyConfig)
                if ole32.CoCreateInstance(byref(clsid_pc), None, 1, byref(iid_pc), byref(pc)) == 0 and pc:
                    set_def = _com_call(pc, 13, wintypes.LPCWSTR, ctypes.c_int)
                    for role in (0, 1, 2):
                        if set_def(pc, hedef_id, role) == 0:
                            degisti = True
                    if degisti:
                        logging.info("Varsayılan sistem hoparlörü korundu/onarıldı: %s", hedef_ad)
            finally:
                _com_release(pc)

        if ses_kontrol:
            iid_vol = _GUID.from_str(_IID_IAudioEndpointVolume)
            epv = c_void_p()
            if _com_call(hedef_dev, 3, POINTER(_GUID), wintypes.DWORD, c_void_p, POINTER(c_void_p))(
                hedef_dev, byref(iid_vol), 1, None, byref(epv)
            ) == 0 and epv:
                try:
                    mute = wintypes.BOOL()
                    _com_call(epv, 15, POINTER(wintypes.BOOL))(epv, byref(mute))
                    if mute.value:
                        _com_call(epv, 14, wintypes.BOOL, c_void_p)(epv, wintypes.BOOL(False), None)
                    vol = ctypes.c_float()
                    _com_call(epv, 9, POINTER(ctypes.c_float))(epv, byref(vol))
                    if vol.value < 0.05:
                        _com_call(epv, 7, ctypes.c_float, c_void_p)(epv, ctypes.c_float(0.5), None)
                finally:
                    _com_release(epv)

        return hedef_ad if (degisti or zorla) else None
    except Exception as e:
        logging.debug("Varsayılan hoparlör ayarlanamadı: %s", e)
        return None
    finally:
        for _ad, _id, dev in ep_list:
            _com_release(dev)


def cihaz_sesini_fulle(cihaz_adi: str) -> bool:
    """Dummy/HDMI ses çıkışının Windows ses düzeyini %100 yapar ve sessizden çıkarır."""
    if not cihaz_adi or cihaz_hoparlor_mu(cihaz_adi):
        return False
    ep_list = _endpoint_listele()
    basarili = False
    try:
        iid_vol = _GUID.from_str(_IID_IAudioEndpointVolume)
        for ad, _dev_id, dev in ep_list:
            if ad == cihaz_adi:
                epv = c_void_p()
                if _com_call(dev, 3, POINTER(_GUID), wintypes.DWORD, c_void_p, POINTER(c_void_p))(
                    dev, byref(iid_vol), 1, None, byref(epv)
                ) == 0 and epv:
                    try:
                        vol = ctypes.c_float()
                        _com_call(epv, 9, POINTER(ctypes.c_float))(epv, byref(vol))
                        mute = wintypes.BOOL()
                        _com_call(epv, 15, POINTER(wintypes.BOOL))(epv, byref(mute))
                        if vol.value < 0.99:
                            _com_call(epv, 7, ctypes.c_float, c_void_p)(epv, ctypes.c_float(1.0), None)
                        if mute.value:
                            _com_call(epv, 14, wintypes.BOOL, c_void_p)(epv, wintypes.BOOL(False), None)
                        logging.info("Dummy ses seviyesi %%100 olarak ayarlandı: %s", cihaz_adi)
                        basarili = True
                    finally:
                        _com_release(epv)
                break
    except Exception as e:
        logging.debug("Ses seviyesi ayarlanamadı (%s): %s", cihaz_adi, e)
    finally:
        for _ad, _id, dev in ep_list:
            _com_release(dev)
    return basarili


def _aktif_ses_oturumlari() -> list[tuple[int, str, str, bool]]:
    """Tüm ses çıkışlarındaki oturumların (pid, exe_adi, cihaz_adi, aktif_mi) listesini verir."""
    ep_list = _endpoint_listele()
    oturumlar: list[tuple[int, str, str, bool]] = []
    gorulen: set[tuple[int, str]] = set()
    kendi_pid = os.getpid()
    try:
        iid_mgr = _GUID.from_str(_IID_IAudioSessionManager2)
        iid_ctrl2 = _GUID.from_str(_IID_IAudioSessionControl2)
        for cihaz_adi, _id, dev in ep_list:
            mgr = c_void_p()
            if _com_call(dev, 3, POINTER(_GUID), wintypes.DWORD, c_void_p, POINTER(c_void_p))(
                dev, byref(iid_mgr), 1, None, byref(mgr)
            ) != 0 or not mgr:
                continue
            senum = c_void_p()
            if _com_call(mgr, 5, POINTER(c_void_p))(mgr, byref(senum)) == 0 and senum:
                scnt = ctypes.c_int()
                _com_call(senum, 3, POINTER(ctypes.c_int))(senum, byref(scnt))
                for j in range(scnt.value):
                    ctrl = c_void_p()
                    if _com_call(senum, 4, ctypes.c_int, POINTER(c_void_p))(senum, j, byref(ctrl)) != 0 or not ctrl:
                        continue
                    ctrl2 = c_void_p()
                    if _com_call(ctrl, 0, POINTER(_GUID), POINTER(c_void_p))(ctrl, byref(iid_ctrl2), byref(ctrl2)) == 0 and ctrl2:
                        pid = wintypes.DWORD()
                        _com_call(ctrl2, 14, POINTER(wintypes.DWORD))(ctrl2, byref(pid))
                        p = int(pid.value)
                        if p > 0 and p != kendi_pid and (p, cihaz_adi) not in gorulen:
                            exe = _pid_exe_adi(p)
                            if exe:
                                state = ctypes.c_int()
                                _com_call(ctrl, 3, POINTER(ctypes.c_int))(ctrl, byref(state))
                                gorulen.add((p, cihaz_adi))
                                oturumlar.append((p, exe, cihaz_adi, state.value == 1))
                        _com_release(ctrl2)
                    _com_release(ctrl)
                _com_release(senum)
            _com_release(mgr)
    except Exception as e:
        logging.debug("Ses oturumları okunamadı: %s", e)
    finally:
        for _ad, _id, dev in ep_list:
            _com_release(dev)
    return oturumlar


def _oturum_sessiz_ayarla(pidler: set[int], dummy_cihaz_adi: str, sessiz: bool,
                          yalnizca_diger_cihazlar: bool = True) -> None:
    """Hedef PID'lerin ses oturumlarında ISimpleAudioVolume::SetMute uygular."""
    if not pidler:
        return
    ep_list = _endpoint_listele()
    try:
        iid_mgr = _GUID.from_str(_IID_IAudioSessionManager2)
        iid_ctrl2 = _GUID.from_str(_IID_IAudioSessionControl2)
        iid_vol = _GUID.from_str(_IID_ISimpleAudioVolume)
        for cihaz_adi, _id, dev in ep_list:
            if yalnizca_diger_cihazlar and cihaz_adi == dummy_cihaz_adi:
                continue
            mgr = c_void_p()
            if _com_call(dev, 3, POINTER(_GUID), wintypes.DWORD, c_void_p, POINTER(c_void_p))(
                dev, byref(iid_mgr), 1, None, byref(mgr)
            ) != 0 or not mgr:
                continue
            senum = c_void_p()
            if _com_call(mgr, 5, POINTER(c_void_p))(mgr, byref(senum)) == 0 and senum:
                scnt = ctypes.c_int()
                _com_call(senum, 3, POINTER(ctypes.c_int))(senum, byref(scnt))
                for j in range(scnt.value):
                    ctrl = c_void_p()
                    if _com_call(senum, 4, ctypes.c_int, POINTER(c_void_p))(senum, j, byref(ctrl)) != 0 or not ctrl:
                        continue
                    ctrl2 = c_void_p()
                    if _com_call(ctrl, 0, POINTER(_GUID), POINTER(c_void_p))(ctrl, byref(iid_ctrl2), byref(ctrl2)) == 0 and ctrl2:
                        pid = wintypes.DWORD()
                        _com_call(ctrl2, 14, POINTER(wintypes.DWORD))(ctrl2, byref(pid))
                        if int(pid.value) in pidler:
                            sv = c_void_p()
                            if _com_call(ctrl, 0, POINTER(_GUID), POINTER(c_void_p))(ctrl, byref(iid_vol), byref(sv)) == 0 and sv:
                                _com_call(sv, 5, wintypes.BOOL, c_void_p)(sv, wintypes.BOOL(sessiz), None)
                                _com_release(sv)
                        _com_release(ctrl2)
                    _com_release(ctrl)
                _com_release(senum)
            _com_release(mgr)
    except Exception as e:
        logging.debug("Oturum sessize alma hatası: %s", e)
    finally:
        for _ad, _id, dev in ep_list:
            _com_release(dev)


class OtomatikSesYonlendirici:
    """Belirli uygulamaların (ör. dummy ekrandaki tarayıcı/oynatıcı) Windows ses çıkışını
    programatik olarak dummy ses cihazına yönlendirir ve çıkarken geri alır."""

    def __init__(self) -> None:
        self._yonlendirilenler: dict[int, str] = {}   # pid -> exe_adi
        self._yonlendirilen_exeler: set[str] = set()  # kucuk harf exe_adi
        self._sessiz_alinanlar: set[int] = set()
        self._son_zorlama: dict[int, float] = {}
        self._hedef_cihaz_adi = ""

    # --- Çökme güvenliği: yönlendirilen uygulamaları diske yaz, açılışta geri al
    @staticmethod
    def _durum_dosyasi():
        from . import config
        return config.KAYIT_DIZINI / ".yonlendirme.json"

    def _durumu_kaydet(self) -> None:
        try:
            import json
            d = self._durum_dosyasi()
            d.parent.mkdir(parents=True, exist_ok=True)
            exeler = sorted(self._yonlendirilen_exeler | {e.lower() for e in self._yonlendirilenler.values()})
            if exeler:
                d.write_text(json.dumps(exeler), encoding="utf-8")
            else:
                d.unlink(missing_ok=True)
        except Exception as e:
            logging.debug("Yönlendirme durumu yazılamadı: %s", e)

    @staticmethod
    def _ana_hoparlor_swd_bul() -> str:
        ep_list = _endpoint_listele()
        try:
            for ad, dev_id, _dev in ep_list:
                if cihaz_hoparlor_mu(ad) and not cihaz_dummy_mi(ad) and dev_id:
                    return f"\\\\?\\SWD#MMDEVAPI#{dev_id}#{_DEVINTERFACE_AUDIO_RENDER}"
            for ad, dev_id, _dev in ep_list:
                if not cihaz_dummy_mi(ad) and dev_id:
                    return f"\\\\?\\SWD#MMDEVAPI#{dev_id}#{_DEVINTERFACE_AUDIO_RENDER}"
        finally:
            for _ad, _id, dev in ep_list:
                _com_release(dev)
        return ""

    def _exeleri_varsayilana_dondur(self, exeler: set[str], ekstra_pidler: set[int] | None = None) -> None:
        """Verilen exe adlarının hem canlı Audiosrv önbelleğini hem kayıt defteri kaydını sıfırlar."""
        temiz_exeler = {e.lower() for e in exeler if e} | _KENDI_EXELER
        hedef_pidler: dict[int, str] = {}
        for pid, exe in _exe_pidleri_bul(temiz_exeler):
            hedef_pidler[pid] = exe
        for pid, exe, _c, _a in _aktif_ses_oturumlari():
            if exe.lower() in temiz_exeler:
                hedef_pidler[pid] = exe
        if ekstra_pidler:
            for pid in ekstra_pidler:
                hedef_pidler.setdefault(pid, "")

        combase, factory = self._factory_al()
        if combase and factory:
            ana_swd = self._ana_hoparlor_swd_bul()
            ana_hstr = wintypes.HANDLE()
            if ana_swd:
                combase.WindowsCreateString(ana_swd, len(ana_swd), byref(ana_hstr))
            try:
                vtbl = ctypes.cast(factory, POINTER(POINTER(c_void_p))).contents
                set_fn = ctypes.WINFUNCTYPE(
                    ctypes.c_long, c_void_p, wintypes.DWORD, ctypes.c_int, ctypes.c_int, wintypes.HANDLE
                )(vtbl[25])
                for pid, exe in hedef_pidler.items():
                    for role in (0, 1, 2):
                        try:
                            if ana_hstr:
                                set_fn(factory, pid, 0, role, ana_hstr)
                            set_fn(factory, pid, 0, role, wintypes.HANDLE(0))
                        except Exception:
                            pass
                    if exe and exe.lower() not in _KENDI_EXELER:
                        logging.info("Ses ana hoparlöre geri alındı: %s (PID %d)", exe, pid)
            except Exception as e:
                logging.debug("Ses geri alma hatası: %s", e)
            finally:
                if ana_hstr:
                    combase.WindowsDeleteString(ana_hstr)
                _com_release(factory)

        _kayit_defteri_yonlendirme_temizle(temiz_exeler)

    def acilista_temizle(self) -> None:
        """Önceki oturum çökmüşse yönlendirilmiş kalan uygulamaları ana hoparlöre geri döndürür."""
        exeler: set[str] = set(_KENDI_EXELER)
        try:
            import json
            d = self._durum_dosyasi()
            if d.exists():
                exeler.update(e.lower() for e in json.loads(d.read_text(encoding="utf-8")))
                d.unlink(missing_ok=True)
        except Exception:
            pass
        self._exeleri_varsayilana_dondur(exeler, {os.getpid()})

    @staticmethod
    def _factory_al() -> tuple[ctypes.WinDLL, c_void_p] | tuple[None, None]:
        try:
            combase = ctypes.WinDLL("combase.dll")
            combase.RoInitialize.argtypes = [ctypes.c_int]
            combase.WindowsCreateString.argtypes = [wintypes.LPCWSTR, wintypes.UINT, POINTER(wintypes.HANDLE)]
            combase.WindowsCreateString.restype = ctypes.c_long
            combase.WindowsDeleteString.argtypes = [wintypes.HANDLE]
            combase.WindowsDeleteString.restype = ctypes.c_long
            combase.RoGetActivationFactory.argtypes = [
                wintypes.HANDLE, POINTER(ctypes.c_byte * 16), POINTER(c_void_p)
            ]
            combase.RoGetActivationFactory.restype = ctypes.c_long

            combase.RoInitialize(1)
            s = "Windows.Media.Internal.AudioPolicyConfig"
            hstr = wintypes.HANDLE()
            combase.WindowsCreateString(s, len(s), byref(hstr))
            guid_bytes = (ctypes.c_byte * 16)(*uuid.UUID(_IID_AUDIO_POLICY_FACTORY).bytes_le)
            factory = c_void_p()
            hr = combase.RoGetActivationFactory(hstr, byref(guid_bytes), byref(factory))
            combase.WindowsDeleteString(hstr)
            if hr != 0 or not factory:
                return None, None
            return combase, factory
        except Exception as e:
            logging.debug("AudioPolicyConfig alınamadı: %s", e)
            return None, None

    @staticmethod
    def _swd_kimligi_bul(cihaz_adi: str) -> str:
        ep_list = _endpoint_listele()
        try:
            for ad, dev_id, _dev in ep_list:
                if ad == cihaz_adi and dev_id:
                    return f"\\\\?\\SWD#MMDEVAPI#{dev_id}#{_DEVINTERFACE_AUDIO_RENDER}"
        finally:
            for _ad, _id, dev in ep_list:
                _com_release(dev)
        return ""

    def yonlendir(self, hedef_exeler: set[str], dummy_cihaz_adi: str) -> list[str]:
        """Hedef exe adlarına sahip ses oturumlarını dummy ses cihazına yönlendirir.
        Artık listede olmayan uygulamaları derhal ana hoparlöre geri döndürür."""
        hedef_kucuk = {
            e.lower() for e in (hedef_exeler or set())
            if e and e.lower() not in _YASAKLI_YONLENDIRME_EXELER
        }

        if not hedef_kucuk or not dummy_cihaz_adi:
            if self._yonlendirilenler or self._yonlendirilen_exeler or self._sessiz_alinanlar:
                self.geri_al()
            return []

        if self._hedef_cihaz_adi and self._hedef_cihaz_adi != dummy_cihaz_adi:
            self.geri_al()

        # Artık hedef listede olmayan (ör. ana ekrana geri alınan) uygulamaları hemen kurtar
        cikarilan_exeler = self._yonlendirilen_exeler - hedef_kucuk
        if cikarilan_exeler:
            cikarilan_pidler = {
                pid for pid, exe in list(self._yonlendirilenler.items())
                if exe.lower() in cikarilan_exeler
            }
            if cikarilan_pidler & self._sessiz_alinanlar:
                _oturum_sessiz_ayarla(
                    cikarilan_pidler & self._sessiz_alinanlar,
                    self._hedef_cihaz_adi,
                    False,
                    yalnizca_diger_cihazlar=False,
                )
                self._sessiz_alinanlar -= cikarilan_pidler
            self._exeleri_varsayilana_dondur(cikarilan_exeler, cikarilan_pidler)
            for pid in cikarilan_pidler:
                self._yonlendirilenler.pop(pid, None)
                self._son_zorlama.pop(pid, None)
            self._yonlendirilen_exeler -= cikarilan_exeler
            self._durumu_kaydet()

        swd = self._swd_kimligi_bul(dummy_cihaz_adi)
        if not swd:
            return []

        oturumlar = _aktif_ses_oturumlari()
        uygun_oturumlar = [o for o in oturumlar if o[1].lower() in hedef_kucuk]
        if not uygun_oturumlar:
            # Henüz aktif ses oturumu açmamış ama çalışan hedef tarayıcı varsa PID bazlı yönlendir
            calisanlar = [(pid, exe, "", False) for pid, exe in _exe_pidleri_bul(hedef_kucuk)[:4]]
            if not calisanlar:
                return sorted(self._yonlendirilen_exeler)
            uygun_oturumlar = calisanlar

        dummy_aktif_exeler = {
            exe.lower() for _pid, exe, cihaz, aktif in uygun_oturumlar
            if cihaz == dummy_cihaz_adi and aktif
        }

        combase, factory = self._factory_al()
        if not combase or not factory:
            return []
        try:
            vtbl = ctypes.cast(factory, POINTER(POINTER(c_void_p))).contents
            set_fn = ctypes.WINFUNCTYPE(
                ctypes.c_long, c_void_p, wintypes.DWORD, ctypes.c_int, ctypes.c_int, wintypes.HANDLE
            )(vtbl[25])
            dev_hstr = wintypes.HANDLE()
            combase.WindowsCreateString(swd, len(swd), byref(dev_hstr))
            try:
                self._hedef_cihaz_adi = dummy_cihaz_adi
                aktif_exeler: list[str] = []
                simdi = time.time()
                sessize_alinacak_pidler: set[int] = set()

                for pid, exe, cihaz, aktif in uygun_oturumlar:
                    diger_aktif = aktif and cihaz != dummy_cihaz_adi
                    yeni_pid = pid not in self._yonlendirilenler
                    zorla = diger_aktif and (simdi - self._son_zorlama.get(pid, 0.0) > 5.0)

                    if yeni_pid or zorla:
                        self._son_zorlama[pid] = simdi
                        basarili = False
                        for role in (0, 1, 2):
                            try:
                                set_fn(factory, pid, 0, role, wintypes.HANDLE(0))
                            except Exception:
                                pass
                            hr = set_fn(factory, pid, 0, role, dev_hstr)
                            if hr == 0:
                                basarili = True
                        if basarili:
                            self._yonlendirilenler[pid] = exe
                            self._yonlendirilen_exeler.add(exe.lower())
                            logging.info("Ses otomatik yönlendirildi: %s (PID %d) -> %s",
                                         exe, pid, dummy_cihaz_adi)

                    if diger_aktif and exe.lower() in dummy_aktif_exeler and pid not in self._sessiz_alinanlar:
                        sessize_alinacak_pidler.add(pid)

                    if pid in self._yonlendirilenler and exe not in aktif_exeler:
                        aktif_exeler.append(exe)

                if sessize_alinacak_pidler:
                    _oturum_sessiz_ayarla(sessize_alinacak_pidler, dummy_cihaz_adi, True, yalnizca_diger_cihazlar=True)
                    self._sessiz_alinanlar.update(sessize_alinacak_pidler)

                self._durumu_kaydet()
                return aktif_exeler
            finally:
                combase.WindowsDeleteString(dev_hstr)
        except Exception as e:
            logging.debug("Otomatik ses yönlendirme hatası: %s", e)
            return []
        finally:
            _com_release(factory)

    def geri_al(self, ek_exeler: set[str] | None = None) -> None:
        """Daha önce yönlendirilen tüm süreçlerin ses çıkışını ana hoparlöre döndürür."""
        if self._sessiz_alinanlar:
            _oturum_sessiz_ayarla(self._sessiz_alinanlar, self._hedef_cihaz_adi, False, yalnizca_diger_cihazlar=False)
            self._sessiz_alinanlar.clear()

        tum_exeler = (
            set(self._yonlendirilen_exeler)
            | {e.lower() for e in self._yonlendirilenler.values()}
            | {e.lower() for e in (ek_exeler or set()) if e}
        )
        tum_pidler = set(self._yonlendirilenler.keys())

        if not tum_exeler and not tum_pidler:
            self._son_zorlama.clear()
            return

        try:
            self._exeleri_varsayilana_dondur(tum_exeler, tum_pidler)
        finally:
            self._yonlendirilenler.clear()
            self._yonlendirilen_exeler.clear()
            self._son_zorlama.clear()
            self._hedef_cihaz_adi = ""
            self._durumu_kaydet()


@dataclass
class SesCihazi:
    ad: str
    cikis_idx: int        # Normal çıkış cihazı (sessizlik çalmak için)
    loopback_idx: int     # Loopback (yakalama) cihazı
    kanal: int
    hiz: int
    varsayilan: bool

    @property
    def etiket(self) -> str:
        if cihaz_dummy_mi(self.ad):
            return f"{self.ad}  (Dummy Plug / HDMI)"
        if self.varsayilan or cihaz_hoparlor_mu(self.ad):
            return f"{self.ad}  (ana hoparlör - önerilmez)"
        return self.ad


def ses_cihazlarini_listele() -> list[SesCihazi]:
    p = pyaudio.PyAudio()
    try:
        wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
        varsayilan_idx = wasapi["defaultOutputDevice"]
        cikislar, loopbacklar = {}, {}
        for i in range(p.get_device_count()):
            d = p.get_device_info_by_index(i)
            if d["hostApi"] != wasapi["index"]:
                continue
            if d.get("isLoopbackDevice"):
                loopbacklar[d["name"].replace(" [Loopback]", "")] = d
            elif d["maxOutputChannels"] > 0:
                cikislar[d["name"]] = d
        sonuc = []
        for ad, d in cikislar.items():
            lb = loopbacklar.get(ad)
            if not lb:
                continue
            sonuc.append(SesCihazi(ad=ad, cikis_idx=d["index"], loopback_idx=lb["index"],
                                   kanal=int(lb["maxInputChannels"]), hiz=int(lb["defaultSampleRate"]),
                                   varsayilan=(d["index"] == varsayilan_idx)))
        return sorted(sonuc, key=lambda c: (not cihaz_dummy_mi(c.ad), cihaz_hoparlor_mu(c.ad), c.varsayilan))
    finally:
        p.terminate()


def dummy_ses_cihazini_bul(cihazlar: list[SesCihazi], tercih: str = "",
                           ekran_adi: str = "") -> SesCihazi | None:
    if tercih:
        for c in cihazlar:
            if c.ad == tercih and cihaz_dummy_mi(c.ad):
                return c
    ipuclari = _DUMMY_IPUCLARI + ((ekran_adi.lower(),) if ekran_adi else ())
    for c in cihazlar:
        if not cihaz_hoparlor_mu(c.ad) and any(i in c.ad.lower() for i in ipuclari):
            return c
    if tercih:
        for c in cihazlar:
            if c.ad == tercih and not cihaz_hoparlor_mu(c.ad):
                return c
    for c in cihazlar:
        if not c.varsayilan and not cihaz_hoparlor_mu(c.ad):
            return c
    for c in cihazlar:
        if not c.varsayilan:
            return c
    return None


class SesYakalayici:
    """Seçili Dummy ses çıkışını (WASAPI loopback) saf olarak yakalar; ana hoparlör sesini asla karıştırmaz."""

    def __init__(self) -> None:
        self._p: pyaudio.PyAudio | None = None
        self._yakala = None
        self._canli_tut = None
        self._dinle_akis = None
        self._dinle_kuyruk: collections.deque[bytes] = collections.deque(maxlen=50)
        self._kilit = threading.Lock()
        self._hedef: Callable[[bytes], None] | None = None
        self.cihaz: SesCihazi | None = None
        self.seviye = 0.0           # 0..1 arası anlık tepe seviyesi
        self.son_ses_zamani = 0.0   # Sessiz olmayan son verinin zamanı
        self.son_dummy_ses = 0.0
        self.aktif_kaynak = "sessiz"  # "dummy" | "sessiz"
        self.izole_mod = True
        self.hata = ""

    # ------------------------------------------------------------------ yaşam döngüsü
    def baslat(self, cihaz: SesCihazi, dinle: bool = False, izole_mod: bool = True) -> bool:
        self.durdur()
        self.hata = ""
        self.cihaz = cihaz
        self.izole_mod = izole_mod
        if cihaz_dummy_mi(cihaz.ad) or (not cihaz.varsayilan and not cihaz_hoparlor_mu(cihaz.ad)):
            cihaz_sesini_fulle(cihaz.ad)
        try:
            self._p = pyaudio.PyAudio()
            # 1) Cihaza sürekli sessizlik çal: Windows loopback hiç ses yokken veri vermez,
            #    bu da kayıtta boşluk/kayma yapar. Sessizlik akışı veriyi kesintisiz tutar.
            cikis = self._p.get_device_info_by_index(cihaz.cikis_idx)
            ck = int(cikis["maxOutputChannels"])
            hiz = int(cikis["defaultSampleRate"])

            def sessizlik(_in, frame_count, _ti, _st):
                return (b"\x00" * frame_count * ck * 2, pyaudio.paContinue)

            self._canli_tut = self._p.open(format=pyaudio.paInt16, channels=ck, rate=hiz, output=True,
                                           output_device_index=cihaz.cikis_idx, stream_callback=sessizlik)
            # 2) Yalnızca seçili cihazın loopback akışını yakala (ana hoparlör asla karıştırılmaz)
            self._yakala = self._p.open(format=pyaudio.paInt16, channels=cihaz.kanal, rate=cihaz.hiz,
                                        input=True, input_device_index=cihaz.loopback_idx,
                                        frames_per_buffer=int(cihaz.hiz * 0.01),  # 10 ms
                                        stream_callback=self._geri_cagir)

            self._canli_tut.start_stream()
            self._yakala.start_stream()
            self.dinle_ayarla(dinle)
            logging.info("Ses yakalanıyor (saf izole): %s (%d kanal, %d Hz)", cihaz.ad, cihaz.kanal, cihaz.hiz)
            return True
        except Exception as e:
            self.hata = str(e)
            logging.error("Ses cihazı açılamadı (%s): %s", cihaz.ad, e)
            self.durdur()
            return False

    def durdur(self) -> None:
        for akis_adi in ("_yakala", "_canli_tut", "_dinle_akis"):
            akis = getattr(self, akis_adi)
            if akis is not None:
                try:
                    akis.stop_stream()
                    akis.close()
                except Exception:
                    pass
                setattr(self, akis_adi, None)
        if self._p is not None:
            try:
                self._p.terminate()
            except Exception:
                pass
            self._p = None
        self.seviye = 0.0
        self.aktif_kaynak = "sessiz"

    @property
    def calisiyor(self) -> bool:
        return self._yakala is not None and self._yakala.is_active()

    # ------------------------------------------------------------------ kayda aktarma
    def hedef_ayarla(self, hedef: Callable[[bytes], None] | None) -> None:
        with self._kilit:
            self._hedef = hedef

    def izole_ayarla(self, izole_mod: bool) -> None:
        self.izole_mod = izole_mod

    # ------------------------------------------------------------------ hoparlörden dinleme
    def dinle_ayarla(self, aktif: bool) -> None:
        if self._dinle_akis is not None:
            try:
                self._dinle_akis.stop_stream()
                self._dinle_akis.close()
            except Exception:
                pass
            self._dinle_akis = None
        if not aktif or self._p is None or self.cihaz is None:
            return
        try:
            wasapi = self._p.get_host_api_info_by_type(pyaudio.paWASAPI)
            hedef_cikis = None
            for i in range(self._p.get_device_count()):
                d = self._p.get_device_info_by_index(i)
                if (d["hostApi"] == wasapi["index"] and not d.get("isLoopbackDevice")
                        and int(d["maxOutputChannels"]) > 0
                        and d["index"] != self.cihaz.cikis_idx
                        and cihaz_hoparlor_mu(d["name"]) and not cihaz_dummy_mi(d["name"])):
                    hedef_cikis = d
                    break
            vars_ = hedef_cikis or self._p.get_device_info_by_index(wasapi["defaultOutputDevice"])
            if vars_["index"] == self.cihaz.cikis_idx:
                return
            ok = min(2, int(vars_["maxOutputChannels"]))
            hiz = int(vars_["defaultSampleRate"])
            if hiz != self.cihaz.hiz:
                logging.warning("Dinleme için örnekleme hızları farklı (%d / %d), dinleme kapalı.",
                                hiz, self.cihaz.hiz)
                return
            ik = self.cihaz.kanal
            self._dinle_kuyruk.clear()
            tampon = bytearray()

            def cal(_in, frame_count, _ti, _st):
                gereken = frame_count * ok * 2
                while len(tampon) < gereken and self._dinle_kuyruk:
                    veri = np.frombuffer(self._dinle_kuyruk.popleft(), dtype=np.int16).reshape(-1, ik)
                    if ik >= ok:
                        veri = veri[:, :ok]
                    else:
                        veri = np.repeat(veri, ok, axis=1)[:, :ok]
                    tampon.extend(veri.tobytes())
                cikti = bytes(tampon[:gereken]).ljust(gereken, b"\x00")
                del tampon[:gereken]
                return (cikti, pyaudio.paContinue)

            self._dinle_akis = self._p.open(format=pyaudio.paInt16, channels=ok, rate=hiz, output=True,
                                            output_device_index=vars_["index"], stream_callback=cal)
            self._dinle_akis.start_stream()
        except Exception as e:
            logging.warning("Dinleme açılamadı: %s", e)

    # ------------------------------------------------------------------ PortAudio geri çağrısı
    def _geri_cagir(self, in_data, _frame_count, _time_info, _status):
        try:
            if in_data:
                simdi = time.time()
                ornek = np.frombuffer(in_data, dtype=np.int16)
                tepe = float(np.abs(ornek).max()) / 32768.0 if ornek.size else 0.0
                if tepe > 0.0005:
                    self.son_dummy_ses = simdi
                    self.son_ses_zamani = simdi

                dummy_aktif = (simdi - self.son_dummy_ses) < 1.2
                self.aktif_kaynak = "dummy" if dummy_aktif else "sessiz"
                self.seviye = max(tepe, self.seviye * 0.85)

                with self._kilit:
                    hedef = self._hedef
                if hedef is not None:
                    hedef(in_data)
                if self._dinle_akis is not None and dummy_aktif:
                    self._dinle_kuyruk.append(in_data)
        except Exception as e:
            logging.debug("Ses geri çağrı hatası: %s", e)
        return (None, pyaudio.paContinue)
