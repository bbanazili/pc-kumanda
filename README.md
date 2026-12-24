# PC Kumanda: telefondan bas-konuş dikte

Geliştiren: [SİSTEK Bilişim ve Güvenlik](https://ereglisistek.com.tr)

Android telefonun fiziksel bir tuşunu **bas-konuş** düğmesine çevirir. Tuşa basınca masaüstü uygulamasının kendi sesli yazma kısayolu açılır, telefonun mikrofonu bilgisayardaki sanal mikrofondan dinlenir. Tuş bırakılınca yazı kutuya düşer ve gönderilir. Bilgisayara yalnız telefondan erişilen durumlar için yazıldı (Windows + Claude Desktop ile denendi).

> **Mikrofon sürekli açıktır.** Uygulama çalıştığı sürece (telefon yeniden başlayınca da kendiliğinden) ses, tuşa basılmasa bile bilgisayara akar; tuş yalnız yazıya dökmeyi başlatır. Bilgisayardaki her uygulama bu sesi sanal mikrofondan alabilir. İstemiyorsanız uygulamayı durdurun ya da kaldırın. Çevrenizdekileri bilgilendirmek size aittir.

## Nasıl çalışır

```
Telefon (PC Kumanda uygulaması)          Windows PC (ajan.py)
  mikrofon 48 kHz PCM  ── Wi-Fi TCP ──▶  ses_isle.Kazanc ──▶ sanal hoparlör ──▶ sanal mikrofon ──▶ masaüstü dikte
  tuş olayları (getevent) ─ adb / Wi-Fi ▶  tuş basılı: Ctrl+F13 basılı tut; bırakınca bırak + Enter
```

- **Ses yolu:** telefon sesi doğrudan Wi-Fi ile gelir (ADB tüneli yedek). Telefon kendini bilgisayara nonce + HMAC-SHA256 ile tanıtır; ses şifrelenmez, telefon da bilgisayarın kimliğini doğrulamaz. Anahtar ağa çıkmaz, telefona yalnız adb üzerinden verilir.
- **Kırpmasız kazanç (`ses_isle.py`):** sabit kazanç yüksek seste konuşmayı kırpıyor, dikte kelimeleri yanlış yazıyordu. `Kazanc` 20 ms'lik çerçevelerde tepe zarfını izler, kazancı en çok 4x tutar, tepeyi tam ölçeğin %75'inin altında bırakır.
- **Gecikme:** kuyruk geride kalınca yalnız sessiz parçalar atılır; konuşmanın kısık heceleri korunur.
- **Panel:** `http://localhost:8790` (telefonda adb reverse ile): oturum düğmeleri, bilgisayar ölçümleri.
- **Odak diktesi (`odak_dikte.py`):** sağ tetik basılıyken (ya da Ctrl+Alt+D, ya da fare sol+sağ aynı anda) konuşun; bırakınca metin hangi pencere odaktaysa oraya yazılır (adres çubuğu, arama kutusu). Enter basmaz; metin "enter" ile biterse basar. Yazıya dökme Gemini API ile yapılır (`GEMINI_API_KEY` ortam değişkeni; ses Google'a gider). Anahtar yoksa ya da Gemini ulaşılamazsa isteğe bağlı yerel `faster-whisper` (base, CPU) kullanılır. Küçük bir ekran göstergesi (`odak_widget.py`, tkinter) kaydı gösterir.
- **Komut düğmeleri (`claude-komut.ps1`):** panelden masaüstü uygulamasına hazır komut yazar (`/compact`, effort, model seçimi). Yazmadan önce önde tek oturum olduğunu ve yazma kutusunun boş olduğunu UI Automation ile denetler, yazılanı geri okuyup doğrulamadan Enter basmaz.
- **Son okumayı çal (Android 2.2):** PC'nin `adb push` ile koyduğu `son-okuma.wav` telefon hoparlöründen çalınır (`com.tc15.kumanda.CAL` / `DUR` yayını, DUMP izinli).
- **Oturum geçişi:** `oturum-gecis.ps1` ve `yeni-oturum.ps1` pencereyi UI Automation ile sürer (fare kullanmaz).

## Kurulum

1. Python 3.11+ ve `pip install -r requirements.txt`; `adb` (Android platform-tools) PATH'te ya da `%LOCALAPPDATA%\platform-tools`.
2. **Sanal mikrofon:** bu depo sürücü içermez. Hoparlöre çalınanı mikrofondan veren bir sanal ses aygıtı gerekir; örneğin [JannesP/AudioMirror](https://github.com/JannesP/AudioMirror) (MIT) kaynaktan derlenip kurulabilir. `sanal_mikrofon.py` aygıtı adında `audiomirror` (ya da `claude sanal`) geçen WASAPI çıkışı olarak arar. Bu aygıtı masaüstü uygulamasında mikrofon olarak seçin.
3. Masaüstü uygulamasında sesli yazma kısayolunu **Ctrl+F13** yapın.
4. Android uygulaması: hazır APK [Sürümler](https://github.com/sistekbilisim/pc-kumanda/releases/latest) sayfasında (`PC-Kumanda-2.2.apk`, Zebra TC15 tuş kodlarıyla; `adb install` ile kurun). Kendiniz derlemek için `android/derle.ps1` (Android SDK build-tools 34, JDK 17). İmza anahtarınızı kendiniz oluşturun (`keytool -genkeypair ... -keystore android/anahtar2.jks`) ve şifreyi `android/anahtar2.sifre` dosyasına yazın; ikisi de `.gitignore` içinde.
   `derle.ps1` imzalı APK'yı depo köküne `PC-Kumanda.apk` olarak yazar (`.gitignore` içinde); `adb install` ile kurun.
5. Telefonda geliştirici seçeneklerinden USB hata ayıklamayı açın, telefonu kabloyla bağlayıp bilgisayara izin verin. Kablosuz kullanım için `adb tcpip 5555`. Telefon yeniden başlayınca uygulamanın kablosuz hata ayıklamayı kendisinin açması isteğe bağlıdır: `adb shell pm grant com.tc15.kumanda android.permission.WRITE_SECURE_SETTINGS`.
6. Telefon adresi: `set PCK_TELEFON=192.168.1.50:5555` (virgülle birden çok adres). Çalıştırma: `py -3 ajan.py`; deneme: `py -3 ajan.py --test` (başka portlar, tuşa ve mikrofona dokunmaz).
   İsteğe bağlı: `PCK_KAPANIS` (kapanış tuşunun yazdığı komut, varsayılan `/kapat`), `PCK_OTURUM` (komut düğmelerinin yazdığı Claude oturumunun adı, varsayılan "PC Kumanda"), `PCK_SUS_KOMUT` ("Sus" düğmesinde çalışacak Python betikleri, `;` ile ayrılır), `GEMINI_API_KEY` (odak diktesi).
7. Portlar: **8790** panel (yalnız 127.0.0.1, telefona `adb reverse`), **8791** ses (ağdan, HMAC doğrulamalı), **8792** telefondaki tuş sunucusu (`nc -L` ile `/dev/input/event2`, toybox `nc` gerekir; kimlik doğrulaması yoktur). Windows Güvenlik Duvarı'nda `python.exe` için 8791'e özel ağ izni verin.

Tuş kodları Zebra TC15 için yazıldı (`BTN_TL2` bas-konuş, ses tuşları oturum geçişi); başka telefonda `getevent -l` ile kendi tuşlarınıza uyarlayın.

Panel isteğe bağlı olarak Claude, Codex ve Antigravity (Gemini) kullanım limitlerini gösterir; bu araçlar kurulu değilse alanlar boş kalır. Oturum geçişi masaüstü uygulamasının ekran metinlerine (`New session`, `Show sidebar`) dayanır; uygulama güncellemesiyle bozulabilir.

## Güvenlik notu

Yalnız kendi cihazlarınızda ve güvendiğiniz ağda kullanın.

- **Ses şifrelenmez.** Aynı ağdaki biri trafiği dinleyebilir. Telefon, kayıtlı adreste yanıt veren bilgisayara ses yollar ve onun kimliğini doğrulamaz: başka bir Wi-Fi'ye geçmeden önce uygulamayı durdurun.
- **Tuş sunucusu (8792) korumasızdır.** Ağdaki biri telefonun o giriş aygıtındaki tuş olaylarını okuyabilir.
- **Telefondaki uygulamalar paneli kullanabilir.** `adb reverse` yüzünden telefondaki her uygulama 8790'a ulaşır; ses anahtarını alabilir, Claude'a metin yazdırabilir, bilgisayarı kapatabilir. Telefona yalnız güvendiğiniz uygulamaları kurun.
- Telefonda kablosuz hata ayıklama (adb, 5555) kalıcı açılır; yalnız güvendiğiniz ağda kullanın.
- Panelde bilgisayarı kapatma düğmesi vardır; panel yalnız 127.0.0.1'e bağlanır, tarayıcıdan gelen yabancı `Origin` reddedilir.
- Ses anahtarı `%LOCALAPPDATA%\PC-Kumanda\anahtar.txt` içinde üretilir ve telefona yalnız adb üzerinden verilir; depoya koymayın.

## Lisans ve yasal not

- Bu depodaki kod **MIT** lisanslıdır (`LICENSE`).
- Depo üçüncü taraf kodu içermez. Kullanılan Python paketleri ayrıca kurulur: numpy (BSD-3-Clause), aiohttp (Apache-2.0), sounddevice (MIT), psutil (BSD-3-Clause), isteğe bağlı faster-whisper (MIT). Gemini API kullanımı Google'ın API koşullarına tabidir.
- Sanal ses sürücüsü bu depoda yoktur; kullanacağınız sürücünün kendi lisansı geçerlidir (AudioMirror: MIT).
- Claude ve Anthropic, Anthropic PBC'nin; Android, Gemini ve Google, Google LLC'nin; Zebra, Zebra Technologies'in; Codex, OpenAI'ın markalarıdır. Bu proje bu şirketlerle bağlantılı değildir ve onlar tarafından desteklenmez. Masaüstü uygulamasına yalnız kullanıcının kendi ayarladığı klavye kısayoluyla dokunur; uygulamanın dosyaları değiştirilmez.
- Yazılım "olduğu gibi" verilir; kendi cihazlarınızda ve kendi sorumluluğunuzda kullanın.
