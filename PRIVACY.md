# Gizlilik · Privacy

## Türkçe

Bu eklenti kişisel veri, telemetri, kullanım istatistiği veya cihaz bilgisi **toplamaz**. Bize ait bir sunucu yoktur; geliştiriciye hiçbir şey
gönderilmez. Sohbetler, hafıza, parolalar, API anahtarları, oturum bilgileri ve özel dosyalar hiçbir harici hizmete gönderilmez.

### Kurulan bütün bağlantılar

| Ne zaman? | Nereye? | Ne gider? | Kod |
|---|---|---|---|
| Hermes açıkken kendiliğinden 12 saatte bir (ulaşılamazsa dakikada bir yeniden denenir); pencereyi açınca; "Yeniden denetle"; hazırlık ve kurulum | `api.github.com` | Hermes'in herkese açık sürüm listesi ve commit'i için istek, program adı `kayl-turkish-autoupdate`. Kimlik, sürümünüz veya cihaz bilgisi yok | `scripts/ktalib/releases.py` |
| Aynı zamanlarda (kurulum hariç) | `api.github.com` | Bu eklentinin herkese açık sürüm listesi için istek, aynı program adıyla. `plugin_releases` ayarı boş bırakılırsa yapılmaz | `releases.newest_plugin` |
| Yalnızca "Eklentiyi güncelle"ye **basınca** | `github.com` (bu eklentinin deposu) | Git'in indirme isteği; bunu Hermes'in kendi eklenti yöneticisi yapar | `desktop/plugin.js` |
| Hazırlık ve kurulum | `github.com` (Hermes'in resmî deposu) | Git'in istediği sürüm, dosya ve commit numaraları | `releases.py`, `updater.fetch_pinned` |
| Hazırlıkta, yalnızca yeni veya değişen metin varsa | **Kendi yapılandırdığınız** yapay zekâ modeli, Hermes üzerinden | Aşağıdaki arayüz metinleri | `auto.translate`, `plugin_api.ask` |
| Yalıtılmış derleme ve kurulum | Hermes'in kendi derlemesinin kaynakları: npm kayıt sunucusu, Electron, Node.js, Python paketleri ve GitHub indirmeleri | İndirme istekleri | `builder.full_test`, `updater.finish_core` |
| Yalnızca kahve düğmesine **tıklayınca** | `buymeacoffee.com`, tarayıcınızda | Tarayıcınızın normal sayfa isteği | `desktop/plugin.js` |

Pencere ile eklenti arasındaki istekler bu bilgisayarın içinde kalır.

### Modele giden metinler

- Çevrilecek arayüz metninin anahtarı ve İngilizcesi; metin değiştiyse eski İngilizcesi ve paketteki eski çevirisi
- Tutarlılık için paketten en çok 60 kısa örnek çeviri (herkese açık arayüz metinleri)
- Reddedilen bir çevirinin red nedeni ve sabit çeviri yönergesi

Dil dosyasında **elle yazdığınız** metinler gönderilmez. Eklenti API anahtarınızı görmez; çağrıyı Hermes yapar.

### Bilmeniz gerekenler

- Her internet bağlantısında olduğu gibi karşı taraf IP adresinizi görür. Git, npm ve benzeri araçlar kendi adlarını ve sürümlerini, bazıları işletim sistemi
  türünü de bildirir; bunları biz toplamayız. Model sağlayıcınız ile GitHub, npm ve Buy Me a Coffee'nin kendi gizlilik koşulları geçerlidir.
- Hermes'in kendisi ve derlemede çalışan üçüncü taraf paketler bu taahhüdün dışındadır. Derlemeye API anahtarı ve oturum bilgisi aktarılmaz, ancak derleme
  bir korumalı alan değildir.
- Yedekler, günlükler ve çeviriler yalnızca bu bilgisayarda, diğer hesaplara kapalı `<Hermes>/kayl-turkish` klasöründe (veya seçtiğiniz klasörde) durur.

## English

This plugin does **not** collect personal data, telemetry, usage statistics or device information. There is no server of ours and nothing is sent to
the developer. Chats, memory, passwords, API keys, sign-ins and private files are not sent to any outside service.

### Every connection it makes

| When | Where | What is sent | Code |
|---|---|---|---|
| By itself every 12 hours while Hermes is open (retried every minute while unreachable); when you open the window; "Yeniden denetle" (check again); preparation and installation | `api.github.com` | a request for Hermes' public release list and commit, with the program name `kayl-turkish-autoupdate`. No identity, version or device information | `scripts/ktalib/releases.py` |
| At the same times (except installation) | `api.github.com` | a request for this plugin's public release list, with the same program name. Not made when the setting `plugin_releases` is empty | `releases.newest_plugin` |
| Only when you **press** "Eklentiyi güncelle" (update the plugin) | `github.com` (this plugin's repository) | Git's download request, made by Hermes' own plugin manager | `desktop/plugin.js` |
| Preparation and installation | `github.com` (the official Hermes repository) | the release, file and commit numbers Git asks for | `releases.py`, `updater.fetch_pinned` |
| Preparation, only if texts are new or changed | the AI model **you configured**, through Hermes | the interface texts below | `auto.translate`, `plugin_api.ask` |
| Isolated build and installation | the sources of Hermes' own build: npm registry, Electron, Node.js, Python packages and GitHub downloads | download requests | `builder.full_test`, `updater.finish_core` |
| Only when you **click** the coffee button | `buymeacoffee.com`, in your browser | your browser's ordinary page request | `desktop/plugin.js` |

Requests between the window and the plugin stay inside this computer.

### Texts the model receives

- key and English of each interface text to translate; if it changed, also its old English and the package's old translation
- at most 60 short example translations from the package, for consistent wording (public interface texts)
- why a refused translation was refused, and the fixed translation instructions

Wording **you typed yourself** into the language file is not sent. The plugin never sees your API key; Hermes makes the call.

### Good to know

- As with every internet connection the other side sees your IP address. Git, npm and similar tools state their own name and version, some also the type of
  operating system; we do not collect that. The privacy terms of your model provider, GitHub, npm and Buy Me a Coffee apply to their services.
- Hermes itself and the third-party packages that run during its build are outside this promise. No API key or sign-in is passed to the build, but the build
  is not a sandbox.
- Backups, logs and translations stay on this computer, in `<Hermes>/kayl-turkish` (or the folder you chose), closed to its other accounts.
