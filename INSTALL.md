# Kurulum ve kaldırma · Install and remove

## Türkçe

**Kurma ve güncelleme:** [Bu sayfadaki](https://kayl34.github.io/kayl-Turkish-autoupdate/guncelle.html) düğmeye basın, Hermes'te **Yükle** deyin. Açılan kurulum penceresinde
**Bu bilgisayara kur** (eski sürüm varsa **Bu bilgisayarda güncelle**), sonra **Hermes'i yeniden aç** deyin.
İlk kurulum ve eski sürümler için aynıdır. Türkçe metinler, ayarlar, hazırlanmış paketler ve yedekler korunur. Alt çubukta **🇹🇷 Türkçeleştir** görünür.

**Sonraki güncellemeler:** 🇹🇷 penceresinde **Eklentiyi güncelle** düğmesi çıkar. Hermes yeni kodu tarar ve "dikkat" notları gösterebilir; dil dosyalarında
`sudo`, `.ssh` gibi sözcükler geçtiği için bu beklenir. Okuyup **Yine de güncelle** diyebilirsiniz.

**Hermes başka bir makineye (ör. VPS) bağlı olsa da** eklenti her zaman bu bilgisayara kurulur; makine değiştirmeniz gerekmez. Küçük kurulum yardımcısı eklentiyi bu
bilgisayardaki Hermes'e kurdurur ve işi bitince kendini siler. Hermes kodu kurmadan önce tarar. "Dikkat" notları (yukarıya bakın) kurulumu durdurmaz,
"tehlikeli" sonucu durdurur.

Düğmeyi sürükleyerek başka yere taşıyabilirsiniz; yeni yeri korunur. Hermes güncellemeleri eklentiyi silmez.

**Kaldırma:** **Hermes Market > Eklentiler > Yüklü** içinde kaldırın (veya `hermes plugins remove kayl-turkish-autoupdate`). Düğme ve pencere gider.
Kurulu Türkçe metinler ve yedekler kalır, Hermes çalışmaya devam eder. Türkçe paketi de geri almak isterseniz kaldırmadan **önce** penceredeki
"… sürümüne dön" düğmesini kullanın. Yedekler ve çalışma dosyaları `<Hermes>/kayl-turkish` klasöründedir; ihtiyacınız kalmadığında silebilirsiniz.

**Kurulum yarıda kesilirse** (ör. elektrik): Hermes'i açın; pencere durumu tanır ve yedeğe dönmeyi önerir. Hermes hiç açılmıyorsa:
`python <Hermes>/kayl-turkish/runner/skill/scripts/kta.py backups` ve `... rollback KLASÖR`.

### Düğme çalışmazsa

**Adresle:** Hermes'te **Hermes Market > Eklentiler** sayfasındaki **+** (Git'ten yükle) düğmesine 
`https://github.com/kayl34/kayl-Turkish-autoupdate#kayl-Turkish-kurulum` adresini yapıştırın; aynı kurulum yardımcısı açılır.

**ZIP ile:**
1. [kayl-Turkish-autoupdate-1.2.2.zip](https://github.com/kayl34/kayl-Turkish-autoupdate/releases/download/v1.2.2/kayl-Turkish-autoupdate-1.2.2.zip) dosyasını indirip açın. İçindeki `kayl-turkish-autoupdate` klasörünü Hermes'in eklenti klasörüne kopyalayın:
   Windows `%LOCALAPPDATA%\hermes\plugins\`, Linux/macOS `~/.hermes/plugins/`.
2. Hermes'i yeniden açın, **Hermes Market > Eklentiler > Yüklü** içinde **Türkçeleştir** anahtarını açın; anahtar yeniden kapalı görünürse
   bir kez daha açın (Hermes, düğmeyi ve arka plan bölümünü ayrı ayrı onaylatır). Hermes, dışarıdan gelen kodu
   sizin onayınız olmadan çalıştırmaz; bu yüzden bu anahtar bir kez elle açılır.
   **Hermes uzak bir makineye (ör. VPS) bağlıysa** Market oradaki eklentileri gösterir. Önce **Ajanlar** sayfasında "Bu cihaz" (İngilizce arayüzde "This device") yazan Hermes'i seçip
   **Ajanı aç** deyin, anahtarı sonra açın. İşiniz bitince aynı sayfadan uzak Hermes'e dönün
   ve oradaki bir sohbeti açın: Hermes her açılışta son açık kalan sohbete, onun makinesiyle birlikte döner. Düğme uzak Hermes'te de çalışır.
3. Alt çubukta **🇹🇷 Türkçeleştir** görünür. Görünmüyorsa Hermes'i bir kez daha yeniden açın.

## English

**Install and update:** press the button on [this page](https://kayl34.github.io/kayl-Turkish-autoupdate/guncelle.html#en), choose **Install** in Hermes, then **Bu bilgisayara kur** (install on this computer;
**Bu bilgisayarda güncelle** for an older version) and **Hermes'i yeniden aç** (reopen Hermes).
It is the same for a first installation and for older versions. Turkish texts, settings, prepared packages and backups stay.
**🇹🇷 Turkish / Türkçeleştir** appears in the bottom bar.

**Later updates:** the 🇹🇷 window shows **Eklentiyi güncelle** (update the plugin). Hermes scans the new code and may show "caution" notes; that is expected,
because the language files contain words such as `sudo` and `.ssh`. Read them, then choose to update anyway.

**Also while Hermes is connected to another machine (such as a VPS)** the plugin is always installed on this computer; you do not need to switch. The small installer lets
this computer's Hermes install the plugin and removes itself afterwards. Hermes scans the code first: "caution" notes (see above) do not stop the installation, a
"dangerous" result does.

You can drag the button elsewhere; its place is remembered. Hermes updates do not remove the plugin.

**Remove:** in **Hermes Market > Plugins > Installed** (or `hermes plugins remove kayl-turkish-autoupdate`). The button and window disappear; the Turkish
texts and backups stay and Hermes keeps working. To undo the Turkish pack too, use the window's "… sürümüne dön" button **before** removing.
Backups and work files are in `<Hermes>/kayl-turkish`; delete them when you no longer need them.

**If an installation is cut off** (power failure): open Hermes; the window recognises it and offers the backup. If Hermes does not open:
`python <Hermes>/kayl-turkish/runner/skill/scripts/kta.py backups`, then `... rollback DIR`.

### If the button does not work

**By address:** in **Hermes Market > Plugins** press **+** (install from Git) and paste 
`https://github.com/kayl34/kayl-Turkish-autoupdate#kayl-Turkish-kurulum`; the same installer opens.

**From the ZIP:**
1. Download and unpack [kayl-Turkish-autoupdate-1.2.2.zip](https://github.com/kayl34/kayl-Turkish-autoupdate/releases/download/v1.2.2/kayl-Turkish-autoupdate-1.2.2.zip), then copy the folder `kayl-turkish-autoupdate` into Hermes' plugins folder:
   Windows `%LOCALAPPDATA%\hermes\plugins\`, Linux/macOS `~/.hermes/plugins/`.
2. Reopen Hermes and switch on **Türkçeleştir** in **Hermes Market > Plugins > Installed**; if the switch shows off again, turn it on once
   more (Hermes asks separately for the button and its background part). Hermes does not run code from outside without
   your consent, so this switch is turned on by hand, once.
   **If Hermes is connected to a remote machine (such as a VPS)**, the Market lists the plugins of that machine. First choose the Hermes marked
   "This device" on the **Agents** page and open that agent, then turn the switch on. Afterwards you can return to the remote Hermes on the same page;
   the button works there too.
3. **🇹🇷 Turkish / Türkçeleştir** appears in the bottom bar. If not, reopen Hermes once more.
