# Uyumluluk / Compatibility

| Hermes | Türkçe paket / Turkish pack | Metin / Texts | Desktop yamaları / patches | Yalıtılmış Desktop derlemesi / isolated build (Windows 10 x64) |
|---|---|---|---|---|
| v1.0.6 | bundled | 7.759 | 7/7 | önceki sürümde derlendi ve kullanıldı / built and used with the earlier release |
| v1.0.7 | bundled | 7.764 | 7/7 | denenmedi / not tested |
| v1.0.8 | bundled | 7.813 | 7/7 (0002 uyarlandı / merged) | derleme ve tip denetimi başarılı; paketten kaynaklanan test hatası yok (6 test yamasız Hermes v1.0.8 üzerinde de başarısız) / build and type check pass; no test failure caused by the package (6 tests also fail on untouched Hermes v1.0.8) |
| v1.1.0 | bundled | 8.003 | 7/7 (0001 ve 0002 uyarlandı / merged) | derleme ve tip denetimi başarılı; paketten kaynaklanan test hatası yok (1 test yamasız Hermes v1.1.0 üzerinde de başarısız) / build and type check pass; no test failure caused by the package (1 test also fails on untouched Hermes v1.1.0) |
| v1.1.1 | bundled | 8.053 | 7/7 | derleme ve tip denetimi başarılı; paketten kaynaklanan test hatası yok (1 test yamasız Hermes v1.1.1 üzerinde de başarısız) / build and type check pass; no test failure caused by the package (1 test also fails on untouched Hermes v1.1.1) |

- Diğer kararlı sürümler `prepare` ile hazırlanır. / Other stable versions are prepared with `prepare`.
- Canary, beta, rc: desteklenmez. / Not supported.
- Güncelleme, yedek ve geri dönüş akışı küçük bir deneme kurulumunda otomatik testlerle denendi; `update`
  türü ayrıca gerçek bir Hermes kopyasında (Windows 10, v1.0.6 → v1.0.8) kurulum, hata ve geri alma ile sınandı. / The update, backup and rollback flow is covered by automated tests on a miniature installation;
  mode `update` was also run on a copy of a real Hermes (Windows 10, v1.0.6 → v1.0.8): installation, failure and rollback.

## Düğme ve bağımsız güncelleyici / Button and independent updater

Windows 10 x64, 27–28.12.2026, gerçek Hermes kopyalarında, düğmeyle / real copies of Hermes, through the button:

| Sınama / test | Standart Hermes, İngilizce / standard, English | Yamalı ve eklentili kopya / customised copy |
|---|---|---|
| Kurulum, düğmenin yeri, yeniden açılışta kalması / install, position, kept after reload | geçti / pass (ZIP) | geçti / pass (`integrate`) |
| Hazırlık: karşılaştırma, çeviri, yalıtılmış derleme / preparation | geçti / pass (paket hazırdı / bundled package) | geçti / pass (214 metin, yedek model / stand-in model) |
| "Durdur" / stop | geçti / pass | – |
| v1.0.8 → v1.1.0, yeniden açılış / update and reopening | geçti / pass | geçti / pass |
| Bilerek bozulan kurulum, otomatik geri dönüş / forced failure, automatic return | – | geçti / pass (kaynak, paket, ayar aynı / identical) |
| "v1.0.8 sürümüne dön" / rollback button | – | geçti / pass (kaynak, paket, ayar aynı / identical) |
| Kaldırma / removal | – | geçti / pass |

v1.1.0 paketinin 214 yeni metni gerçek bir modelle çevrildi; pencereyle yapılan denemede çeviri yanıtlarını yerel bir yedek model
verdi. / The 214 new texts were translated by a real model; in the rehearsal through the window a local stand-in gave the answers.

### Gerçek kullanıcı kabul testi / Real user acceptance test (28.12.2026)

Kullanıcının günlük kullandığı, özelleştirilmiş Hermes'te (Windows 10 x64; pencere uzak bir Hermes'e bağlı) v1.1.0 → v1.1.1
güncellemesi yapıldı. Hazırlığı ve onayı kullanıcı düğmeyle kendisi verdi; terminal kullanılmadı. / Update v1.1.0 → v1.1.1 on the
user's own, customised everyday Hermes (window connected to a remote Hermes). The user started and approved it with the button; no terminal.

| Aşama / step | Sonuç / result |
|---|---|
| Yeni sürümü bulma, karşılaştırma / find and compare | geçti / pass: 7.995 metin aynen, 5 metin yeni anahtarında, 53 yeni / kept, moved, new |
| Kullanıcının kendi modeliyle çeviri / translation with the user's own model | geçti / pass: 53/53 kabul edildi / accepted |
| Yalıtılmış derleme, tip denetimi, testler / isolated build, type check, tests | geçti / pass; toplam hazırlık 22 dk / preparation 22 min |
| Onay, kapanma, yedek, kurulum, denetim / approval, closing, backup, installation, checks | geçti / pass; 8 dk / min |
| Hermes ve yerel gateway'in yeniden açılması / Hermes and local gateway reopened | geçti / pass |
| Diğer eklentiler, hafıza, zamanlanmış görevler / other plugins, memory, scheduled tasks | dosyalar aynı / files identical (zamanlayıcının kendi zaman kayıtları dışında / except the scheduler's own timestamps) |
| Otomatik geri dönüş / automatic return | gerekmedi; yukarıdaki kopyada sınandı / not needed; tested on the copy above |

Testten sonra bir ekran metni elle düzeltildi: "yönlendirme" → "rota" ve "açmak için açın" tekrarı. Paketteki v1.1.1 dil dosyası, kabul
testinde kurulandan yalnızca bu metinle ayrılır. / One text was corrected by hand after the test (wording and a repetition); the bundled
v1.1.1 language file differs from the tested one only in this text.

### 1.2.0 (28.12.2026)

Güvenlik incelemesinden sonraki kod, Windows 10 x64'te gerçek bir Hermes kopyasında düğmeyle denendi / the code after the security review, on a
real copy of Hermes, through the button:

| Sınama / test | Sonuç / result |
|---|---|
| v1.1.1'in tam yalıtılmış derlemesi / full isolated build | geçti / pass; 6 Hermes testi yük altında 30 saniyeyi aştı, tek başına üç kez geçti / 6 Hermes tests timed out under load, passed alone three times; 1 test yamasız Hermes'te de başarısız / 1 also fails on untouched Hermes |
| Onay penceresinde "Hayır" / "No" in the approval box | geçti / pass: hiçbir şey kapanmadı, değişmedi / nothing closed or changed |
| v1.1.0 → v1.1.1, "Evet" / "Yes" | geçti / pass, 9 dk / min; yedekte başkasına açık dosya yok / no backup file open to other accounts |
| v1.1.1 → v1.1.0 geri dönüş / rollback | geçti / pass; uygulama, ayar ve paket yedekle aynı / app, settings and pack identical to the backup |
| Kimliksiz istek / request without sign-in | 401 |

### 1.2.1 (28.12.2026)

Aynı kopyada, güncelleyici doğrudan başlatılarak (pencere açılmadan) / same copy, updater started directly (window not opened): eski yedeğin reddi, soru açıkken
değişen planda Hermes'in açık kalması, v1.1.0 → v1.1.1 kurulumu ve geri dönüş geçti / refusal of an old backup, a plan changed during the question leaves
Hermes open, installation and rollback: pass.

**Denenmedi / not tested:** Linux ve macOS (betikler ve düğme) / Linux and macOS (scripts and button); Hermes'in hazır paket (MSIX, kurulum dosyası) sürümleri / packaged Hermes builds; Hermes v1.0.7 derlemesi / build.

Testler / tests: `cd tests && python -m unittest`
