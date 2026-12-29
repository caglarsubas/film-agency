# Film Agency geliştirme durumu

Son güncelleme • 2026-12-30T01:06:01+08:00

**M0 yerel kabul koşulları karşılandı. Güncel aşama M1.** Uygulama [yerel çalışma masasında](http://127.0.0.1:8777) çalışır. [Kurulum ve geri yükleme](README.md) · [Çevrimdışı sağlayıcı provaları](docs/CEVRIMDISI_PROVA.md)

## Aşamalar

| Aşama | Tamamlanan işler | Devam eden veya bekleyen işler |
| --- | --- | --- |
| M0 | FastAPI, React, TypeScript, PostgreSQL, dört şema geçişi, Compose, iki yapım, üç çalışma, başvuru geçmişi, oturum ayrımı ve envanter provası | Yerel kabul testleri geçti |
| M1 | Üç yerel örnek ayrı panel koduna eşlendi. Salt okunur PostgreSQL sorgusu doğrulandı. Normal yanıt ve beş olumsuz durum sınandı. Başvuru sonucu ile çekim izni ayrıldı. | Yetkili test paneliyle salt okunur eşleştirme bekliyor |
| M2 | Veritabanı yedeği ve ayrı kopyaya geri yükleme doğrulandı. Sentetik baytlar kapsam ve özetle eşleştirildi. | Gerçek medya aktarımı ve bağımsız fiziksel medya yedeği yapılmadı |
| M3 | Mevcut sözleşme tek PostgreSQL kuyruğuna bağlandı. Altı rota çevrimdışı çalışıyor. Doğrulanmamış iki aday kapalı. | Brioi ve Loopling erişimi, canlı katalog, fiyat, kapasite ve ücretli pilot doğrulanmadı |
| M4 | Doğrulanmış denemeden bağımsız QC taraması ve rapor denetimi sentetik örnekle geçti | Gerçek kaynak eşitlemesi, ileri süreklilik ölçümleri ve insan incelemesi bekliyor |

## M1 • Salt okunur eşleme

- Çalışan yerel veritabanında üç sentetik eşleme var. Uzak karşılıklar henüz doğrulanmadı.
- Yerel denetim yalnız güncel başvuru ve kapsam alanlarını okur. Satır kilidi almaz. Dış kaynağa başvurmadan önce veritabanı bağlantısını kapatır. Eksik veya başka yapıma ait kayıtlar reddedilir.
- Eşleme, salt okunur sorgu ve API için 14 hedefli test geçti. Üç yeni test salt okunur işlem, doğru kapsam ve alan tipi denetimini kapsıyor.
- Bağlı panelde bağımsız bir test ortamı ayırt edilemedi. Panel okuması için hedefin kesinleşmesi bekleniyor. Panelde değişiklik, ön kontrol, üretim veya harcama yapılmadı.

## Son tam test turu

Başlangıçta dağıtımda kural motoru, M3 sözleşmesi ve bağımsız QC aracı vardı. Yerel API, arayüz ve kalıcı kuyruk bulunmadı. İlk paket doğrulaması geçti. Özgün kural dosyaları ve kardeş QC kaynakları korunuyor.

| Denetim | Sonuç |
| --- | --- |
| Kural motoru | 85 ölçüt, iki arayüz ve komut satırında 798 doğrulama geçti |
| M3 sözleşmesi | 16 test geçti |
| Bağımsız QC | 15 test geçti |
| Uygulama | 32 test geçti. 8 API, 1 tarayıcı, 5 envanter, 3 eşleme, 10 kuyruk, 4 makbuz, 1 yeniden başlatma ve yedek testi |
| Arayüz | TypeScript ve Vite geçti. Chromium'da iki sekme, masaüstü ve mobil görünüm, sayfa yenileme ve sunucu yeniden başlatma sınandı. Dış istek gözlenmedi. |
| Veri kalıcılığı | PostgreSQL 14 üzerinde ayrı geçici kümeler ve PostgreSQL 16 üzerinde Compose ile yeniden başlatma ve farklı veritabanına geri yükleme geçti |
| Dağıtım | Önbellek hazırlandıktan sonra yalnız Git kaynaklarıyla ağsız Docker derlemesi geçti. Mac üzerinden uygulama yanıtı ve iki hizmetin sağlık durumları doğrulandı. |
| Gizlilik | Git dışlama örnekleri, Gitleaks, Docker derleme kapsamı ve uygulama imajı denetlendi. Özel klasör ve medya dışarıda. |

**Önceki tam turda 63 test ve 798 kural doğrulaması geçti.** Gerçek üretim çağrısı 0, yeni harcama 0 USD. Özel envanter sayımı yerel medya varlığını kanıtlamaz. Otomatik kontroller insan kabulü sağlamaz.

## Mimari kararlar

- Yapım, bölüm, çalışma, başvuru ve sürüm birlikte doğrulanır. Aynı S04 kodu iki yapımda farklı çalışmalara karşılık gelir. S04 ve S06 birbirinden bağımsızdır. Eski taslağa yazma girişimi HTTP 409 döndürür.
- PostgreSQL tek iş kaynağıdır. Bir iç işin farklı sağlayıcı denemeleri olabilir. Sağlayıcı başına tek etkin iş sınırı bütün işçilere uygulanır. Aynı istek ikinci kayıt oluşturmaz.
- Loopling tekrar anahtarı deneme ve hesap bağlamında sabittir. Brioi zaman aşımında otomatik gönderim yapılmaz. Kimlik veya ücret belirsizken yeniden gönderme ve otomatik rota değişimi kapalıdır. Bilinmeyen maliyet boş kalır.
- QC ayrı çalışır. Bayt sayısı, özet, MP4 biçimi, çözünürlük ve kapsam doğrulanır. Kimliği doğrulanmış bir kaynak bağlantısı olmadan panel için kayıt oluşmaz. Kalite kararı ve teslim ayrıdır.

## Teknik engeller ve sonraki adım

İlk denemede SciPy eksikti ve Docker motoruna erişilemedi. QC bağımlılıkları ayrı sanal ortama yerel önbellekten kuruldu. Docker erişimi geri geldi. Linux bağımlılıkları ilk kurulumda npm ve PyPI üzerinden hazırlandı. Yeni bir makinede ağsız derleme için imaj ve bağımlılık önbelleği gerekir. Açık bir yerel test engeli kalmadı.

**Sıradaki tek adım** M1 için erişimi onaylanmış test panelinde çalışma kodu, başvuru, senaryo, kural ve karar sürümlerini salt okunur karşılaştırmak. Canlı erişim ve harcama kapalı kalır.

## Geliştirme kaydı

Depo sahibinin tercihiyle herkese açıktır. Her anlamlı değişiklikte bu dosyayı ve zaman damgasını güncelleyin. Gönderilecek dosyaları inceleyin, ilgili testleri ve `python3 -B araclar/yayin_kontrolu.py` komutunu çalıştırın. Özel verileri dışarıda tutarak değişikliği bu kayıtla birlikte commit edin ve uzak dala gönderin.
