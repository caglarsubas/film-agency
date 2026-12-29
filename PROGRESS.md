# Film Agency geliştirme durumu

Son güncelleme • 2026-12-29T22:52:45+08:00

## Aşamalar

| Aşama | Durum | Kanıt veya sıradaki iş |
| --- | --- | --- |
| M0 | Yerel kabul testleri geçti | PostgreSQL, sürümlü şema ve iki sentetik yapım hazır. FastAPI erişim ve düzenleme testleri geçti. React arayüzü Chromium ile doğrulandı. |
| M1 | Çevrimdışı sınandı | Üç çalışma ayrı uzak kodlara eşlendi. Normal yanıt ve beş olumsuz örnek bağdaştırıcı üzerinden sınandı. Canlı bağlantı kapalı. |
| M2 | Bekliyor | Gerçek kaynak taşıma ve bağımsız medya yedeği yapılmadı. |
| M3 | Çevrimdışı kuyruk doğrulandı | Brioi ve Loopling taklitleri, tek kuyruk, yarış ve kesinti testleri geçti. |
| M4 | Yerel bağlantı sınandı | Dört sentetik kare bağımsız tarayıcıda incelendi. İnsan kararı verilmedi. |

## Tamamlanan işler ve test sonuçları

- İlk incelemede tam uygulama bulunmadı. Temiz paket doğrulaması geçti. Kural motorunda 798 doğrulama ve 85 ölçüt, M3 sözleşmesinde 16 test, bağımsız QC aracında 15 test geçti.
- İzole PostgreSQL üzerinde 10 kuyruk ve 4 makbuz testi geçti. İki işçi aynı kapasiteyi alamadı. Kesintiden sonra kimliği belirsiz iş gönderilmedi. Geç olay, yanlış kapsam ve değiştirilmiş dosya reddedildi.
- Envanter provasının 5 testi ve PostgreSQL yeniden başlatma ve ayrı veritabanına geri yükleme testi geçti. Kuyruk, makbuz, envanter ve yedek için toplam 20 test geçti. İkinci envanter provasında yeni kayıt oluşmadı. Geri yüklenen kopyada yapılan değişiklikler kaynağı etkilemedi.
- FastAPI için 8 test geçti. Oturum, yapım ve çalışma ayrımı, eski revizyonda 409, aynı isteğin tekrarı ve yanlış kapsamda çıktı erişimi doğrulandı. Sağlayıcı taklitleri ağ bağlantısı olmadan çalıştı.
- TypeScript ve Vite derlemesi geçti. Playwright masaüstü ve mobil görünümü, uygulama yeniden başlatma, iki sekme, 85 kural, altı panel durumu ve her iki sağlayıcının provasını sınadı. Tarayıcı testi geçti.
- 3 panel eşleme ve referans uyum testi geçti. Dördüncü şema geçişi önceki veritabanına uygulandı. Tam koşuda 32 uygulama testi, 16 M3 ve 15 QC testi geçti.
- Docker Compose ile PostgreSQL 16 ve uygulama sağlıklı. Veritabanı yeniden başlatıldıktan sonra yerel API iki yapım ve üç çalışma döndürdü. Önbellekten ağsız Docker derlemesi geçti. Derleme kapsamı ve uygulama imajındaki dosyalar incelendi.
- Özel envanter, medya, erişim bilgileri ve özel oturum notları sürüm kontrolü dışında. Üretim çağrısı ve yeni harcama sıfır.

## Devam eden ve bekleyen işler

Çalıştırma rehberi ve test kanıtları hazırlanıyor. M1 için yetkili eşitleme bekliyor.

## Teknik engeller

Docker motoruna ilk denemede erişilemedi. Sonradan giderildi. İlk kurulumda eksik Linux paketleri için npm ve PyPI kullanıldı. Yeni bir makinede çevrimdışı derleme önceden hazırlanmış önbellek gerektirir. Kurulu PostgreSQL ile her test turunda ayrı bir yerel küme başlatılıyor. GitHub deposu sahibinin seçimiyle herkese açıktır. Yalnızca paylaşılabilir kaynak kodu ve teknik belgeler gönderilir.

## Mimari kararlar

PostgreSQL tek iş kaynağıdır. Sağlayıcı denemesi çekimden bağımsızdır. Durum ve maliyet belirsizse tekrar ve otomatik sağlayıcı değişimi kapalıdır. Bilinmeyen ücret boş kalır. QC ayrı çalışır. Teknik doğrulama, yaratıcı kabul veya teslim yetkisi vermez.
