# DummyCast

DummyCast, Windows üzerinde HDMI Dummy Plug (sanal ekran aparatı) veya ikinci bir ekran kullanarak arka planda oynayan video, film ve canlı yayınları ana bilgisayar kullanımını etkilemeden kaydetmek için geliştirilmiş bir masaüstü uygulamasıdır.

Windows'ta sanal ekran üzerindeki bir videoyu sesiyle birlikte kaydetmeye çalıştığınızda genellikle sistemin varsayılan ses çıkışını HDMI aparatına vermeniz gerekir. Bu durumda ya ana bilgisayardan hiç ses alamazsınız ya da masaüstünde kullandığınız diğer uygulamaların sesleri kayda karışır. DummyCast, görüntüyü doğrudan ikinci ekrandan yakalarken yalnızca hedef tarayıcı veya medya oynatıcının ses çıkışını sanal ekrana yönlendirir. Böylece kayıt arka planda sessizce devam ederken ana ekranınızda oyun oynayabilir, müzik dinleyebilir veya başka videolar izleyebilirsiniz.

## İndirme ve Kurulumsuz Kullanım (Önerilen)

Bilgisayarınıza Python veya ek bir kütüphane kurmanıza gerek yoktur. Doğrudan en güncel hazır paketi indirmek için aşağıdaki bağlantıya tıklayın:

- **[DummyCast Son Sürümü İndir (Windows 64-bit ZIP)](https://github.com/erenakgul02/DummyCast/releases/latest/download/DummyCast-Windows-x64.zip)**

İndirdikten sonra:

1. **DummyCast-Windows-x64.zip** arşivini istediğiniz bir klasöre çıkartın.
2. Klasör içindeki **DummyCast.exe** dosyasına çift tıklayarak uygulamayı doğrudan çalıştırın.

## Temel Özellikler

- **İzole Ses Yönlendirme ve Ana Hoparlör Koruması:** WASAPI loopback üzerinden yalnızca sanal ekranın ses çıkışını kaydeder. HDMI aparatı takıldığında Windows varsayılan ses cihazını değiştirse bile sistem sesini otomatik olarak gerçek hoparlörünüze geri alır. Film veya yayın bağlantısını ana ekranda kullandığınız tarayıcıdan farklı bir tarayıcı profilinde açarak sekme seslerinin birbirine karışmasını önler.
- **Donanım Hızlandırmalı 60 FPS Kayıt:** Görüntüyü DXGI Desktop Duplication (`ddagrab`) ile doğrudan ekran kartı belleğinden yakalar ve Intel Quick Sync Video (`hevc_qsv` / `h264_qsv`) üzerinden düşük işlemci kullanımıyla kodlar. Donanım kodlayıcının kullanılamadığı durumlarda otomatik olarak GDI ve işlemci tabanlı yedek kayıt moduna geçer.
- **Güvenli Kayıt Akışı:** Kayıt devam ederken veriler olası bir elektrik kesintisi veya kapanma durumunda bozulmaması için geçici olarak MKV biçiminde diske yazılır. Kayıt tamamlandığında görüntü yeniden kodlanmadan birkaç saniye içinde MP4 biçimine aktarılır; yarım kalan kayıtlar bir sonraki açılışta otomatik kurtarılır.
- **Canlı Önizleme Üzerinden Fare ve Klavye Kontrolü:** Fiziksel monitör bağlı olmayan sanal ekrandaki pencereyi uygulama içindeki canlı önizleme alanından yönetebilirsiniz. Tek tıklama, çift tıklama, süre çubuğu sürükleme, fare tekerleği kaydırma ve Türkçe karakter destekli tam klavye girişi doğrudan sanal ekrandaki pencereye iletilir.
- **Kayıt Sayacı ve Sessizlikte Otomatik Durdurma:** Saat, dakika ve saniye bazında kayıt süresi tanımlayabilirsiniz. Sayaç kurmasanız bile video başladıktan sonra belirlediğiniz süre boyunca (varsayılan 90 saniye) ses kesildiğinde videonun bittiğini algılayarak kaydı kendi kendine tamamlar.
- **Zamanlı Kayıt Planlayıcısı:** Belirlediğiniz bir saatte otomatik olarak bağlantı açıp yayını başlatacak ve istediğiniz süre boyunca kaydedecek şekilde ileri tarihli kayıt planlayabilirsiniz. Plan aktifken bilgisayarın uyku moduna geçmesi engellenir.
- **Otomatik Dosya Adlandırma, Klasör Seçimi ve Arşiv:** Sanal ekrandaki sekme başlığından video adını ayıklayarak dosyayı anlamlı bir isimle kaydeder. Kayıtların yazılacağı klasörü harici bir diske veya farklı bir sürücüye yönlendirebilir, kaydedilen videoları uygulama içindeki arşiv sekmesinden izleyebilirsiniz.

## Kullanım Adımları

1. HDMI Dummy Plug aparatını bilgisayara takın ve `Win + P` menüsünden görüntü modunu **Uzat (Genişlet)** olarak seçin.
2. Uygulamayı açtığınızda ikinci ekran ve HDMI ses çıkışı otomatik olarak seçilir.
3. Kaydetmek istediğiniz sayfanın bağlantısını sol üstteki bağlantı kutusuna yapıştırıp **Dummy'de Aç** düğmesine basın. Uygulama, ana ekranda açık olan tarayıcınızdan bağımsız bir tarayıcıyı sanal ekranda tam ekran açar ve yalnızca onun sesini kayda yönlendirir.
4. Sağ taraftaki canlı önizleme alanına tıklayarak videoyu başlatabilir, tam ekran yapabilir veya arama kutularına doğrudan klavyeden yazı yazabilirsiniz.
5. İsteğe bağlı olarak kayıt sayacını, sessizlikte durdurma süresini veya kayıt klasörünü ayarladıktan sonra **Kaydı Başlat** düğmesine basın.

## Kaynak Koddan Çalıştırma ve Derleme (Geliştiriciler İçin)

Gereksinimler: Windows 10 veya Windows 11 (64-bit) ve Python 3.10+. FFmpeg ikili dosyası `imageio-ffmpeg` paketiyle birlikte gelir.

Kaynak koddan doğrudan çalıştırmak için:

```powershell
pip install -r requirements.txt
python main.py
```

Konsol penceresi olmadan başlatmak için `baslat.bat` dosyasına, kendi taşınabilir `DummyCast.exe` paketinizi üretmek için ise `paketle.bat` dosyasına çift tıklayabilirsiniz. Depoya yeni bir değişiklik gönderildiğinde GitHub Actions iş akışı da Windows EXE paketini otomatik olarak derleyip Releases bölümünü günceller.

## Proje Yapısı

```text
.
├── main.py                         # Uygulama giriş noktası, günlükleme ve yarım kalan kayıt kurtarma
├── baslat.bat                      # Kaynak koddan konsolsuz (pythonw) başlatıcı
├── paketle.bat                     # PyInstaller ile taşınabilir DummyCast.exe üretici
├── requirements.txt                # Python bağımlılık listesi
├── assets/
│   └── dummycast.ico               # Uygulama ve pencere simgesi
├── .github/workflows/
│   └── release.yml                 # Otomatik Windows EXE derleme ve GitHub Releases yayın akışı
└── kaydedici/
    ├── audio.py                    # WASAPI loopback ses yakalama, hoparlör koruması ve yönlendirme
    ├── config.py                   # Yapılandırma, klasör yönetimi, süre ve başlık yardımcıları
    ├── displays.py                 # DXGI ekran tespiti, pencere taşıma ve uzak fare/klavye iletimi
    ├── ffmpeg_tools.py             # MKV -> MP4 kayıpsız aktarım, süre okuma ve küçük resim üretimi
    ├── library.py                  # Kayıt arşivi ve meta veri önbellek yönetimi
    ├── recorder.py                 # FFmpeg + QSV kayıt motoru, TCP ses aktarımı ve sessizlik takibi
    ├── ui.py                       # PySide6 masaüstü arayüzü, canlı önizleme, planlayıcı ve oynatıcı
    └── winutil.py                  # Uyku engelleme ve alt süreç yaşam döngüsü (Job Object) yönetimi
```
