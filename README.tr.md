# 🇹🇷 Hermes'i Türkçe yap

[![KUR VEYA GÜNCELLE](docs/kur-guncelle.svg)](https://kayl34.github.io/kayl-Turkish-autoupdate/guncelle.html)

Düğmeye basın, açılan sayfadaki düğmeyle Hermes'i açın ve **Yükle** deyin; gerisini açılan kurulum penceresi yapar. Hermes uzak bir makineye (VPS)
bağlı olsa da bu bilgisayara kurulur.
İlk kez kuruyorsanız da, eski sürümü kullanıyorsanız da aynı düğme. Sonraki güncellemeler Hermes'in içindeki 🇹🇷 penceresinden gelir.

![Kayl Turkish AutoUpdate v1.2.1: Türkçe Hermes Desktop, 🇹🇷 Türkçeleştir düğmesi ve güncelleme penceresi](docs/kayl-Turkish-autoupdate-v1.2.1.png)

*Örnek güncelleme ekranı; bir deneme kurulumunda alınmıştır. Görüntüdeki sürüm numaraları örnektir.*

## Kayl Turkish AutoUpdate

**Hermes Desktop için ücretsiz Türkçe dil paketi ve güvenli güncelleme becerisi.**
Geliştiren: **İlkay Engin · Firstmoon Projects** · Lisans: MIT · English: [README.md](README.md)

Bağımsız bir topluluk çalışmasıdır; Nous Research ile bağlantılı değildir.

## 1.2.2 sürümünde yeni

- Hermes v1.1.3 ile çalışır; yamalar hiçbir şeyi zorlamadan Hermes'in değişen koduna uyar.
- 793 yeni veya değişen metin, ayrıca ajan sohbetleri, grup sohbetleri ve Kanban için 350 metin (gömülü metinler için 🇹🇷 penceresindeki isteğe bağlı adım gerekir).
- Eklenti güncellemesi 🇹🇷 penceresinden; düzeltilmiş dil paketi yeniden kurulabilir.
- Kurulum yardımcısı güvenlik taraması uyarılarını gösterip yeniden onay ister. Windows'ta 161 test başarılı.

[Sürüm notları ve bilinen eksiklikler](https://github.com/kayl34/kayl-Turkish-autoupdate/releases/tag/v1.2.2)

## Ne yapar?

- Hermes'in resmi kararlı sürümlerini izler. Canary, beta ve rc sürümlerini yok sayar.
- Sürüm yalnızca CLI/Gateway'i değiştiriyorsa bunu söyler ve hiçbir şeyi yeniden derlemez.
- Eski ve yeni İngilizce metinleri karşılaştırır. Değişmeyen çevirileri **aynen** korur, yalnızca yeni ve değişen metinleri çevirir.
- Çeviriyi kullandığınız Hermes modeli yapar; ayrı bir çeviri API'si gerekmez.
- Paketi doğrular, Türkçe özet gösterir ve **onayınız olmadan kurmaz**.
- Önce yedek alır; bir şey ters giderse önceki çalışan hale kendisi döner.

## Gerekenler

Python 3.10+, git ve kurulu Hermes Agent. Desktop'ı kaynaktan derleyecekseniz Hermes'in kendi Node.js ve pnpm araçları kullanılır.

## Tek tıkla kullanma

Eklenti kurulunca Hermes Desktop'ın alt durum çubuğunda, çalışma klasörü (`root`) göstergesinin solunda **🇹🇷 Türkçeleştir** düğmesi
belirir. Tıklayınca açılan pencere kurulu Hermes sürümünü, Türkçe paketin sürümünü ve en yeni kararlı sürümü gösterir.

1. **Güncellemeyi hazırla:** sürümler karşılaştırılır, yalnızca yeni ve değişen metinler kullandığınız modelle çevrilir, paket ayrı bir
   klasörde derlenip sınanır. Hermes bu sırada açık kalır ve kurulu dosyalara dokunulmaz.
2. **Özet:** nelerin korunduğu, çevrildiği ve kurulacağı gösterilir.
3. **Onayla ve kur:** Bu bilgisayarda bir onay penceresi açılır; **Evet** derseniz Hermes kapanır, yedek alınır, yalnızca onayladığınız sürüm kurulur, denetlenir ve Hermes yeniden açılır.
   Bir hata olursa önceki sürüm kendiliğinden geri gelir.

Terminal kullanmanız gerekmez. Yanındaki nokta bekleyen bir iş olduğunu gösterir. Son kurulumu aynı pencereden geri alabilirsiniz.
Kurulum, kaldırma ve ilk açılış: [INSTALL.md](INSTALL.md).

| Hermes kurulumu | Düğme ne yapar? |
|---|---|
| Windows, kaynaktan (standart kurulum) | Hermes'i ve Türkçe paketi birlikte günceller |
| Hazır paket (kaynak klasörü yok), Linux, macOS | Yalnızca dil paketini kurar; Hermes'i kendi güncelleyicisi günceller |
| Başka bir koruma tarafından güncellenen Hermes | Yalnızca dil paketi |

Uzak bir Hermes'e (VPS) bağlıyken de düğme **bu bilgisayardaki** Hermes'i günceller; uzaktaki ayrıca güncellenir.

## Destek

Proje ücretsizdir ve öyle kalacaktır; hiçbir özellik ücretli değildir. İsterseniz geliştiriciye destek olabilirsiniz:

**[☕ Bana bir kahve ısmarla](https://buymeacoffee.com/firstmoon)**

Aynı düğme pencerenin altında da vardır. Destek tümüyle gönüllüdür ve güncellemeleri etkilemez. Düğme yalnızca tıklandığında sayfayı
tarayıcınızda açar; kendiliğinden hiçbir bağlantı kurmaz. Adres `support_url` ayarındadır; boş bırakılırsa düğme pasif olur.

## Gizlilik

- Kişisel veri, telemetri, kullanım istatistiği veya cihaz bilgisi **toplanmaz**; geliştiriciye hiçbir şey gönderilmez.
- Sohbetler, hafıza, parolalar, API anahtarları, oturum bilgileri ve özel dosyalar hiçbir harici hizmete gönderilmez.
- Kendi yapılandırdığınız yapay zekâ modeline yalnızca çevrilecek arayüz metinleri ve paketten kısa örnek çeviriler gider.
- Kahve sayfası yalnızca düğmeye tıkladığınızda açılır.

Kurulan bütün bağlantılar ve gönderilen veriler: [PRIVACY.md](PRIVACY.md).

## Beceri olarak kurma

Klasörü Hermes'in beceri klasörüne kopyalayın ve Hermes'i yeniden başlatın:

- Windows: `%LOCALAPPDATA%\hermes\skills\kayl-turkish-autoupdate`
- Linux/macOS: `~/.hermes/skills/kayl-turkish-autoupdate`

Düğmeyi eklemek için bir kez `python scripts/kta.py integrate` çalıştırılır; bunu Hermes'ten de isteyebilirsiniz. Sonra Hermes'e yazın: **"Hermes Desktop'ı Türkçe yap"** veya **"Türkçe paketi güncelle"**.

Hermes başka bir makinede (VPS) çalışıyorsa beceriyi o makineye kurun: Desktop dil paketini bağlı olduğu Hermes'ten alır.

## Komutla kullanma

```
python scripts/kta.py check                      # yeni kararlı sürüm var mı?
python scripts/kta.py prepare                    # karşılaştır, eksikleri çıkar, paketi hazırla
python scripts/kta.py todo v1.0.8                # çevrilecek metinler
python scripts/kta.py import v1.0.8 ceviri.json  # çevirileri denetle ve kaydet
python scripts/kta.py test v1.0.8 --full         # yalıtılmış klasörde gerçek Desktop derlemesi
python scripts/kta.py plan v1.0.8 --mode pack    # Türkçe özet ve onay kodu (hiçbir şeyi değiştirmez)
python scripts/kta.py install v1.0.8 --mode pack --approval KOD
```

| Kurulum türü | Ne değişir? | Kimin için? |
|---|---|---|
| `pack` | Yalnızca `locales/tr.desktop.yaml` | Hazır Desktop kullananlar ve VPS |
| `desktop` | Dil paketi, kaynak yamaları ve Desktop derlemesi | Kaynaktan kuranlar; Hermes zaten doğru sürümde |
| `update` | Önce Hermes'i tam olarak onayladığınız sürüme geçirir (daha yenisini kurmaz), sonra `desktop` adımları | Kaynaktan kuranlar; tek seferde güncelleme |

Kurulumdan sonra Hermes'i tamamen kapatıp açın ve **Ayarlar > Görünüm > Dil > Türkçe** seçin.

## Otomatik haber alma (isteğe bağlı)

Beceri zamanlanmış görevlerinize kendiliğinden dokunmaz. İsterseniz `scripts/watch.py` dosyasını `<Hermes>/scripts/kta_watch.py`
olarak kopyalayın, içindeki `SKILL` değerine beceri klasörünün yolunu yazın ve şu görevi ekleyin:

```
hermes cron create "0 10 * * *" --name turkce-paket --no-agent --script kta_watch.py
```

Görev model çağırmaz, hiçbir şey kurmaz ve yalnızca yapılacak bir iş varsa mesaj gönderir.

## Yedek ve geri dönüş

```
python scripts/kta.py backups
python scripts/kta.py rollback            # son kurulumdan önceki hal
python scripts/kta.py rollback KLASÖR     # belirli bir yedek
# Windows: kurulumu ve geri almayı normal bir PowerShell penceresinde çalıştırın. Claude masaüstü gibi paketli
# uygulamaların içinde Windows AppData'yı yönlendirir ve kurulum "os error 32" ile durur; plan bunu algılayıp engeller.
```

- Geri dönüş, kurulumdan sonra yazılan sohbetleri ve hafızayı korur. Veritabanlarını da eski haline getirmek için `--restore-db`
  ekleyin; sonradan yazılanlar o zaman geri alınır.
- Yerine geçilen dosyalar silinmez, yedeğin içindeki `failed-…` klasöründe kalır.
- Yedekler `<Hermes>/kayl-turkish/backups` altındadır. `update` yedeği ayar ve `.env` dosyanızı da içerir: **bu klasörü paylaşmayın.**
- Son 5 yedek tutulur (`keep_backups`).
- Yedek klasörü yalnızca sizin hesabınıza, SYSTEM'e ve yöneticilere açıktır. İzin uygulanamıyorsa (ör. FAT/exFAT sürücü) kurulum ve geri dönüş durur.
- Yalnızca alındıktan sonra değişmediği kanıtlanan yedekler geri yüklenir. 1.2.1'den önceki sürümlerin yedekleri için bu kanıt yoktur; dosyaları
  durur ama araç onları geri yüklemez.

## Onay

Kurulum ve geri dönüş, komutla başlatılsa bile bu bilgisayarın ekranında **Evet** ister. Onay kodu tek kullanımlıktır, 15 dakika geçerlidir ve
yalnızca gösterilen işleme uyar. Uzak bağlantıdan veya başka bir ajandan gelen istek bu soruyu yanıtlayamaz. Ekranı olmayan bir sunucuda
(Linux) soru, komutu çalıştırdığınız terminalde sorulur.

## Başka bir güncelleme koruması varsa

Hermes'inizi UpdateGuard gibi bir araç güncelliyorsa beceri bunu tanır ve `update` türünü reddeder. Paketi `export` ile verin:
`python scripts/kta.py export v1.0.8 YENI_KLASOR`. Araç kendiliğinden tanınmıyorsa `config.json` içine `"core_update_owner": "ad"` yazın.

## Ayarlar

`config.default.json` dosyasını değiştirmeyin; farklı değerleri `<Hermes>/kayl-turkish/config.json` içine yazın.

## Bilinen sınırlar

- Yalnızca dil paketi kuruluysa programa gömülü bazı metinler ("Ask Hermes anything" gibi) İngilizce kalır. Hermes'in Windows kaynak kurulumunda
  pencere bunları da Türkçe yapmayı isteğe bağlı olarak önerir; Hermes Desktop bunun için yeniden derlenir.
- Koşula göre değişen birkaç metin ve bazı listeler dil paketiyle ifade edilemez, İngilizce kalır.
- Yamalar değişen Hermes koduna parça parça uyarlanır; yeri kesin olmayan hiçbir değişiklik zorla uygulanmaz. Hermes'in baştan yazdığı bir ekran
  o noktada İngilizce kalır ve onaydan önce adıyla bildirilir. Temel bir dosya uymuyorsa hazırlık, çeviri başlamadan ve kota harcamadan durur.
- Paketler sha256 ile bozulmaya karşı denetlenir, ancak dijital olarak imzalı değildir. Güvendiğiniz yerden indirin.
- Hangi ortamların denendiği: [COMPATIBILITY.md](COMPATIBILITY.md)
