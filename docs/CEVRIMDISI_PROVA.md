# Çevrimdışı prova • 29 Aralık 2026

[Pilot şablonunun](PILOT.md) çevrimdışı bölümü iki ayrı rota için çalıştırıldı. Sayılar test kodunun girdileridir. Hizmet fiyatı, hız karşılaştırması veya satın alma önerisi olarak kullanılamaz.

## Brioi • HappyWan • 480p • standard

Bir sentetik deneme, sağlayıcı başına tek iş sınırı. Video referansı 2 saniye, çıktı 5 saniye. Örnek saniye ücreti 0,01 USD. Toplam örnek tahmin 0,07 USD. Brioi denemesine tekrar anahtarı verilmedi.

Kayıt `dry_run` durumunda kaldı. Bir bekleyen kayıt, sıfır tamamlanma, sıfır hata ve sıfır zaman aşımı var. Fiili tutarı bilinmeyen kayıt sayısı bir. Ayrı kesinti testinde uzak kimlik yokken işin yeniden gönderilmediği ve diğer rotanın engellendiği doğrulandı.

## Loopling • Kling 4.5 • 480p • text_or_frames

Bir sentetik deneme, sağlayıcı başına tek iş sınırı. İlk ve son kare yerine örnek kimlikler kullanıldı. Çıktı 5 saniye, örnek saniye ücreti 0,01 USD. Toplam örnek tahmin 0,05 USD. Tekrar anahtarı aynı deneme ve aynı takma hesap adı kapsamında korundu.

Kayıt `dry_run` durumunda kaldı. Bir bekleyen kayıt, sıfır tamamlanma, sıfır hata ve sıfır zaman aşımı var. Fiili tutarı bilinmeyen kayıt sayısı bir. Ayrı yarış testinde aynı isteğin iki kopyası tek denemeye çözüldü. Farklı hesap bağıyla ön kontrol reddedildi.

## Ölçüm sınırları

Her iki provada da gerçek üretim ve kuyruk süresi örnek sayısı sıfır. P50 ve P95 hesaplanmadı. İade, insanın kabul ettiği saniye, kullanılabilir saniye başına maliyet ve yaratıcı kalite ölçülmedi. Gerçek sağlayıcı çağrısı 0, yeni harcama 0 USD. Üretim bağlantısı, OAuth, katalog ve bakiye okuma denenmedi. Örnek MCP ayarları pasif kaldı.

Bağımsız QC sınamasında yalnızca dört karelik yerel renk örneği kullanıldı. Deneme, kapsam, bayt sayısı, özet, MP4 biçimi ve çözünürlük denetlendi. Bozulmuş çıktı veya rapor reddedildi. Aynı makbuzun tekrarı yeni rapor üretmedi. Yetkili kaynak bağlantısı olmadan panel için kayıt oluşmadı. İnsan incelemesi ve teslim ayrı tutuldu.

## Yeniden sınama

```bash
python3 -B -m unittest -v m3.test_contract
.venv/bin/python -B -m backend.local test backend.tests.test_queue backend.tests.test_receipts
```

Sonraki adım M1 için izinli bir test ortamında yalnızca okuma yaparak çalışma kodu ve karar kapsamını karşılaştırmaktır. Bu adım için gerçek hesap veya erişim ayarı kullanılmadı.
