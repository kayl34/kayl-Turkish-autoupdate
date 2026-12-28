# Kurulum ve kaldırma · Install and remove

## Türkçe

**Kurulum (bağlantıyla):** Hermes'te **Hermes Market > Eklentiler** sayfasındaki **+** (Git'ten yükle) düğmesine deponun adresini yapıştırın:
`https://github.com/kayl34/kayl-Turkish-autoupdate`
Yüklemeden sonra etkinleştirme seçeneğini açık bırakın.

**Kurulum (ZIP ile):**
1. [kayl-Turkish-autoupdate-1.2.1.zip](https://github.com/kayl34/kayl-Turkish-autoupdate/releases/download/v1.2.1/kayl-Turkish-autoupdate-1.2.1.zip) dosyasını indirip açın. İçindeki `kayl-turkish-autoupdate` klasörünü Hermes'in eklenti klasörüne kopyalayın:
   Windows `%LOCALAPPDATA%\hermes\plugins\`, Linux/macOS `~/.hermes/plugins/`.
2. Hermes'i yeniden açın, **Hermes Market > Eklentiler > Yüklü** içinde **Türkçeleştir** anahtarını açın; anahtar yeniden kapalı görünürse
   bir kez daha açın (Hermes, düğmeyi ve arka plan bölümünü ayrı ayrı onaylatır). Hermes, dışarıdan gelen kodu
   sizin onayınız olmadan çalıştırmaz; bu yüzden bu anahtar bir kez elle açılır.
   **Hermes uzak bir makineye (ör. VPS) bağlıysa** Market oradaki eklentileri gösterir. Önce **Ajanlar** sayfasında "This device" yazan Hermes'i seçip
   **Ajanı aç** deyin, anahtarı sonra açın. İşiniz bitince aynı sayfadan uzak Hermes'e dönebilirsiniz; düğme orada da çalışır.
3. Alt çubukta **🇹🇷 Türkçeleştir** görünür. Görünmüyorsa Hermes'i bir kez daha yeniden açın.

Düğmeyi sürükleyerek başka yere taşıyabilirsiniz; yeni yeri korunur. Hermes güncellemeleri eklentiyi silmez.

**Kaldırma:** **Hermes Market > Eklentiler > Yüklü** içinde kaldırın (veya `hermes plugins remove kayl-turkish-autoupdate`). Düğme ve pencere gider.
Kurulu Türkçe metinler ve yedekler kalır, Hermes çalışmaya devam eder. Türkçe paketi de geri almak isterseniz kaldırmadan **önce** penceredeki
"… sürümüne dön" düğmesini kullanın. Yedekler ve çalışma dosyaları `<Hermes>/kayl-turkish` klasöründedir; ihtiyacınız kalmadığında silebilirsiniz.

**Kurulum yarıda kesilirse** (ör. elektrik): Hermes'i açın; pencere durumu tanır ve yedeğe dönmeyi önerir. Hermes hiç açılmıyorsa:
`python <Hermes>/kayl-turkish/runner/skill/scripts/kta.py backups` ve `... rollback KLASÖR`.

## English

**Install (link):** in Hermes open **Hermes Market > Plugins**, press **+** (install from Git), paste the repository address:
`https://github.com/kayl34/kayl-Turkish-autoupdate`
Leave enabling after installation on.

**Install (ZIP):**
1. Download and unpack [kayl-Turkish-autoupdate-1.2.1.zip](https://github.com/kayl34/kayl-Turkish-autoupdate/releases/download/v1.2.1/kayl-Turkish-autoupdate-1.2.1.zip), then copy the folder `kayl-turkish-autoupdate` into Hermes' plugins folder:
   Windows `%LOCALAPPDATA%\hermes\plugins\`, Linux/macOS `~/.hermes/plugins/`.
2. Reopen Hermes and switch on **Türkçeleştir** in **Hermes Market > Plugins > Installed**; if the switch shows off again, turn it on once
   more (Hermes asks separately for the button and its background part). Hermes does not run code from outside without
   your consent, so this switch is turned on by hand, once.
   **If Hermes is connected to a remote machine (such as a VPS)**, the Market lists the plugins of that machine. First choose the Hermes marked
   "This device" on the **Agents** page and open that agent, then turn the switch on. Afterwards you can return to the remote Hermes on the same page;
   the button works there too.
3. **🇹🇷 Turkish / Türkçeleştir** appears in the bottom bar. If not, reopen Hermes once more.

You can drag the button elsewhere; its place is remembered. Hermes updates do not remove the plugin.

**Remove:** in **Hermes Market > Plugins > Installed** (or `hermes plugins remove kayl-turkish-autoupdate`). The button and window disappear; the Turkish
texts and backups stay and Hermes keeps working. To undo the Turkish pack too, use the window's "… sürümüne dön" button **before** removing.
Backups and work files are in `<Hermes>/kayl-turkish`; delete them when you no longer need them.

**If an installation is cut off** (power failure): open Hermes; the window recognises it and offers the backup. If Hermes does not open:
`python <Hermes>/kayl-turkish/runner/skill/scripts/kta.py backups`, then `... rollback DIR`.
