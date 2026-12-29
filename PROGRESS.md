# Film Agency geliştirme durumu

Son güncelleme • 2026-12-29T22:44:01+08:00

## Aşamalar

| Aşama | Durum | Kanıt veya sıradaki iş |
| --- | --- | --- |
| M0 | Geliştiriliyor | PostgreSQL, sürümlü şema ve iki sentetik yapım hazır. Yerel API ve arayüz sırada. |
| M1 | Bekliyor | İnceleme durumu ve işlem izni ayrı değerlendirilecek. Canlı bağlantı kapalı. |
| M2 | Bekliyor | Gerçek kaynak taşıma ve bağımsız medya yedeği yapılmadı. |
| M3 | Çevrimdışı kuyruk doğrulandı | Brioi ve Loopling taklitleri, tek kuyruk, yarış ve kesinti testleri geçti. |
| M4 | Yerel bağlantı sınandı | Dört sentetik kare bağımsız tarayıcıda incelendi. İnsan kararı verilmedi. |

## Tamamlanan işler ve test sonuçları

- İlk incelemede tam uygulama bulunmadı. Temiz paket doğrulaması geçti. Kural motorunda 798 doğrulama ve 85 ölçüt, M3 sözleşmesinde 16 test, bağımsız QC aracında 15 test geçti.
- İzole PostgreSQL üzerinde 10 kuyruk ve 4 makbuz testi geçti. İki işçi aynı kapasiteyi alamadı. Kesintiden sonra kimliği belirsiz iş gönderilmedi. Geç olay, yanlış kapsam ve değiştirilmiş dosya reddedildi.
- Envanter provasının 5 testi ve PostgreSQL yeniden başlatma ve ayrı veritabanına geri yükleme testi geçti. Toplam 20 uygulama testi geçti. İkinci envanter provasında yeni kayıt oluşmadı. Geri yüklenen kopyada yapılan değişiklikler kaynağı etkilemedi.
- Özel envanter, medya, erişim bilgileri ve özel oturum notları sürüm kontrolü dışında. Üretim çağrısı ve yeni harcama sıfır.

## Devam eden ve bekleyen işler

Yerel API, oturuma özel taslaklar ve sahne seçimi geliştiriliyor. Tarayıcı denetimi bekliyor. M1 için öncelik sentetik panel yanıtları.

## Teknik engeller

Docker motoru kapalı. Kurulu PostgreSQL ile her test turunda ayrı bir yerel küme başlatılıyor. GitHub deposu sahibinin seçimiyle herkese açıktır. Yalnızca paylaşılabilir kaynak kodu ve teknik belgeler gönderilir.

## Mimari kararlar

PostgreSQL tek iş kaynağıdır. Sağlayıcı denemesi çekimden bağımsızdır. Durum ve maliyet belirsizse tekrar ve otomatik sağlayıcı değişimi kapalıdır. Bilinmeyen ücret boş kalır. QC ayrı çalışır. Teknik doğrulama, yaratıcı kabul veya teslim yetkisi vermez.
