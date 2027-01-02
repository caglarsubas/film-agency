# Pictal · Film Agency geliştirme durumu

Son güncelleme • 2027-01-03T00:15:45+08:00

**M0 yerel kabul koşulları karşılandı. M1 arşiv ve pilot başvurusu eşleşti. M3 üç sağlayıcıda gönderim, inceleme ve düzeltme döngüsünü çevrimdışı doğruladı. Canlı gönderim kapalı.** [Yerel çalışma masası](http://127.0.0.1:8777) yeniden yanıt veriyor. Studio v2 arşivini koruyor. v3 çekim izni, iki ayrılmış anahtar kotası ve Loopling özel teklifi salt okunur denetimden geçti. Süreli kanıtlar her karar öncesinde yenilenir. Son karar yönetmende. [Kurulum ve geri yükleme](README.md) · [Çevrimdışı sağlayıcı provaları](docs/CEVRIMDISI_PROVA.md)

## M2 • Masaüstü istemcileri ve öneriler

- [Sonucu yeniden denetleme](docs/CHATGPT_PLAN.md#inceleme-sonucunu-doğrulama) • Salt okunur `--verify-subscription` komutu işçi, katalog, geçerli plan ve Studio kaydını karşılaştırıyor. İlk isteğin sonucu yeniden doğrulandı. Yeni çağrı yok. Sonraki denemelerde akışın hangi denetimde durduğunu ham içerik veya yetki belirteci yazmadan ayırt etmek için sabit aşamalar ve olay sayısı eklendi. 68 istemci ve 10 ilgili sunucu, işçi ve tarayıcı testi geçti.

- [İlk abonelik incelemesi](docs/CHATGPT_PLAN.md#inceleme-sonucunu-doğrulama) • Sentetik v3 planında tek bir devamlılık isteği gönderildi. Yetki, kimlik, katalog ve inceleme HTTP 200 döndürdü. İşçi geçerli öneri kaydetmedi. Studio, API ve yerel veritabanında aynı istek için `subscription`, `blocked`, boş öneri doğrulandı. 19 eski tablo değişmedi. Tekrar, kredi harcaması veya video üretimi yok. İki dilde kaynak ayrımı ve onay uyarısı eklendi. 34 istemci, iki tarayıcı sınaması ve çalışan arayüzün yeniden yükleme denetimi geçti.

- İlk abonelik incelemesinden önce Mac işçisi ağ katmanında da tek istekle sınırlandı. Yanıt kaybında yeniden bağlanmıyor. Terminal yalnız sabit aşama ve HTTP durumlarını bildiriyor. Akışta tekrar ipucu ve olay kimliği ile kesik yanıt denetimleri dahil 34 çevrimdışı sınama geçti.

- [Studio’da çevrimdışı deneme](docs/CHATGPT_PLAN.md#studio-içinde-inceleme) • Hazır istekte **Run offline simulation** sabit bir örnek gösterir. Terminal ve ekran aynı örneği ve tek kullanımlık kaydı kullanır. Üç odakta eşzamanlı ikinci deneme ve sonrasında canlı işçi talebi reddedildi. Tam çevrimdışı turda 798 kural kontrolü, 16 sözleşme, 15 QC, 58 istemci, 521 sunucu ve 486 işçi testi geçti. Son arayüz değişikliğinden sonra derleme, 64 istemci ve 10 ilgili sunucu ve tarayıcı testi geçti. Kurulu sürümde eski tablolar değişmedi. Salt okunur MCP ve Studio v3 bağlamları eşleşti. Gerçek inceleme veya harcama yapılmadı.

- [Studio içinde inceleme](docs/CHATGPT_PLAN.md#studio-içinde-inceleme) • Sentetik planın kadraj, devamlılık veya hareket incelemesi için model seçimi ve tek kullanımlık Mac işçisi eklendi. Sahte izin sağlayıcısı ve akışla kota kesintisi, yetki değişimi, kesik yanıt ve çift işlem sınandı. 64 istemci testi ve dokuz yeni sunucu, işçi ve tarayıcı testi geçti. 012 yedek kopyada denendi, ardından yerel kurulumda önceki 19 tablo eşleşti. Model seçenekleri ve sınır çalışan Studio’da doğrulandı. Sır, özel içerik veya kullanım bilgisi depoya gönderilmedi. Harcama ve gerçek model çağrısı yok.

- [Haftalık sınır](docs/CHATGPT_PLAN.md#etkinleştirme-için-gerekli-kanıtlar) • Onaylanan Pictal uygulama sınırı kaydedilip sayfa yeniden yüklendikten sonra doğrulandı. Kredi izni ve otomatik yükleme kapalı kaldı. Yerel gözlem ile özel rapor yenilendi. Çıkarım veya harcama yok.

- [Uygulama sınırları ve özel rapor](docs/CHATGPT_PLAN.md#kişisel-hesapta-uygulama-sınırını-kaydetme) • Pictal için plan izni ve hesaba açık model listesi gerçek katalog yanıtıyla doğrulandı. ChatGPT kullanım ayarlarındaki kayıtlı uygulama payı, kullanım, kredi izni ve otomatik yükleme ayrı incelendi. Tarihli gözlem yalnız eşleşen yerel kayıt ve katalogla gösterilir. Hesap ayrıntıları Git dışında. Çevrimdışı 52 istemci, 8 bağlantı, 5 masaüstü uygulama testi ve 798 kural doğrulaması geçti. Özel raporda 390 ve 1280 pikselde yatay taşma ya da dış istek yok. Ayar değişikliği, çıkarım, üretim ve ödeme yok.

- [Plan izni ve model listesi](docs/CHATGPT_PLAN.md#tek-seferlik-model-listesi-denetimi) • Yalnız sahibinin açtığı tarayıcı oturumu ve tek seferlik yerel dönüş ile hesap kataloğu sorgulanabiliyor. İmza, hesap, kapsam, reddedilen izin, tekrar ve kota hataları çevrimdışı sınandı. Son kayıt okunurken ağ kullanılmıyor. Kalıcı belirteç veya ücretli geçiş yok. 798 doğrulama ve 1074 test geçti (16 sözleşme, 15 kalite, son tekrarda 44 istemci, 513 uygulama ve tarayıcı, 486 arşiv ve işçi). Canlı üretim ya da harcama yok.

- [Çalışan oturumun doğrulanması](docs/DESKTOP_MVP.md#kayıt-bağlantı-ve-ekran) • ChatGPT ile oturum açılmış yerel uygulama sunucusuna bağlanan denetim eklendi. Kimlik yenilemeden, model çağrısı yapmadan ve açık konuşmaları okumadan geçici bir oturumun v3 yanıtı Studio ile bire bir karşılaştırıldı. Üç yeni taşıma testi geçti. Üretim veya harcama yok.

- [Kayıt ve bağlantı](docs/DESKTOP_MVP.md#kayıt-bağlantı-ve-ekran) • Mac üzerindeki iki istemcide gerçek kayıt denetlendi. Çalışan yerel uygulama sunucusunun yeni geçici oturumunda tek okuma aracı bağlandı. Sentetik v3 yanıtı Studio istemcisiyle eşleşti. Beş kayıt testi ve sekiz oturumlu prova geçti. Model çağrısı, canlı üretim ve harcama yok.

- [Masaüstü kabulü](docs/DESKTOP_MVP.md#çevrimdışı-kabul) • 011 yerel Studio’ya uygulandı. Yedekten geri yüklenen kopya ve geçiş sonrası 18 eski tablonun tamamı başlangıçla eşleşti. ChatGPT ve Mac Codex için kayıt salt okunur. İki çalışma zamanı da 8777 üzerinden sentetik v3 bağlamını okudu. 798 doğrulama ve 1054 test geçti (16 sözleşme, 15 kalite, 32 istemci, 513 uygulama ve tarayıcı, 478 arşiv ve işçi). Model çağrısı, üretim ve harcama yok.

- [Yerel MCP profili](docs/DESKTOP_MVP.md) • Yalnız sentetik planı okuyan istemci, sürüme ve istek kimliğine bağlı öneri kaydı ve iki dilli Studio görünümü eklendi. Beş geçiş testi ve 32 istemci testi geçti. Mac üzerinde ChatGPT ve Codex ayrı çalıştırıldı. Sekiz geçici oturumda kaydı geri okuma, tekrarlı istek, eski sürüm, bağlantı kesilmesi ve yerel kota duraklatması sınandı. Kararlar değişmedi. Model çağrısı, üretim ve ödeme yok. Özel yedek ayrı veritabanına geri yüklendi. 011 geçişi kopyada sınandı.

## M3 • Geçmiş planları doğrulama

- [Brioi için görev ve ücret eşleştirmesi](docs/SUBMISSION_WORKER.md#brioi-için-görev-ve-ücret-eşleştirmesi) • Üç Mac işçisinin ayrı salt okunur kontrolleri ve operatörün iki günlük okuması geçti. Canlı görev ve ücret satırı yok. Sentetik provada eksik makbuz ve tek birim fark ödemeyi açık tuttu. Doğru makbuz, görev ve ayrılmış anahtar sayaçları eşleşince aynı iş yeni gönderim olmadan kapandı. Yerel kanalın süre sınırı da sınandı. 798 kural ve 1047 test geçti (16 sözleşme, 15 kalite, 30 istemci, 508 uygulama ve tarayıcı, son tekrarda 478 arşiv ve işçi). Yönetmen kopyası canlı izne ve yerel kayda göre yenilendi. Üretim, işlem öncesi izin veya harcama yok.
- [Onaylı v3 ve yönetmen dosyası](docs/PILOT.md#onaylı-v3-ve-yönetmen-dosyası) • Yeni rapor yalnızca canlı izin dönemi yerel Studio ile aynıysa, şema geçerliyse ve kuyruk uygunsa hazırlanıyor. 19 çevrimdışı test geçti. Yeni okumada eşleşme doğrulandı. Özel HTML ve JSON içerikleri, erişim izinleri ve özeti yerelde denetlendi. Üç ayrı karar bekliyor. İş, harcama ve işlem öncesi izin yok.
- [Canlı kota doğrulaması](docs/PILOT.md#canlı-kota-doğrulaması) • Anahtar Zinciri yeniden denendi. Kurulu araç iki kullanılmamış özel kotayı ve tam ayarlar için özel MCP teklifini doğruladı. Süreli yönetmen kopyası yerelde oluşturuldu. Yeni Swift kaynağında çelişkili kota, hesap, anahtar ve önbellek yanıtları reddediliyor. İki çevrimdışı örnek grubu ve iki tip denetimi geçti. Kurulu uygulamalar değişmedi. İş, ödeme veya işlem izni yok.
- [Koşullu pilot hazırlığı](docs/PILOT.md#eksik-hesap-kanıtı-varken-hazırlık) • İki konsol sınırı ve hesap tarifeleri yeniden doğrulandı. Playground teklifi özel anahtardan ayrı gösteriliyor. Mac'te iki ayrılmış kota kontrolü ve özel teklif süre aşımına uğradı. Çelişkili iki ücret gözlemi mutabakatı durduruyor. Üç bağlantı denetiminde de yeni iş açılmadığı sınandı. 798 kural kontrolü ve 1034 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 508 uygulama ve tarayıcı, 465 arşiv ve işçi). Üretim, işlem öncesi izin ve harcama yok.
- [Yerel pilot durumu](docs/SUBMISSION_WORKER.md#studioda-yerel-pilot-durumu) • Studio, etkin v3 bağlantısını ve üç rotadaki iş ve mutabakat durumunu ayrı gösteriyor. v2 arşivi korundu. Beş veritabanı testi ile mobil tarayıcı akışı geçti. Çevrimdışı Docker derlemesi bu Mac'te açıldı. İki hizmet de sağlıklı. Canlı yerel ekranda üç rotada da gönderim yok.
- [İşçi bağlantıları ve kesin hesap](docs/SUBMISSION_WORKER.md#işçi-bağlantıları-ve-kesin-hesap) • Etkin v3 kaydıyla Unlimited model, kapsam ve sıfır kredi teklifi canlı olarak okundu. Üç işin bağımsız hesap kontrolü geçici PostgreSQL ve sentetik videolarla doğrulandı. Eksik ücret kaydı bekletildi, eşleşen tutar geldiğinde aynı iş yeniden gönderilmeden kapandı. İşlem öncesi izin, üretim ve harcama yok.
- [Studio veritabanına yerel erişim](docs/SUBMISSION_WORKER.md#studio-veritabanına-yerel-erişim) • Mac işçisi var olan yerel PostgreSQL kuyruğuna yalnız işlem süresince bağlanıyor. İki canlı okuma ile v3 etkinleştirildi. Üçüncü okumada kalıcı kayıt ve dönem eşleşti. Önceki kayıt korundu. Kuyruk boş, işlem yetkisi kapalı. 12 odaklı test geçti.
- [Onaylı v3 ve yönetmen dosyası](docs/PILOT.md#onaylı-v3-ve-yönetmen-dosyası) • Canlı tekil kararın etkin izinle, doğru planla ve üçüncü başvuru ile eşleşmesi doğrulandı. 70 etkin kural, 15 kapsam dışı, açık konu yok. Özel yedek ve içindekiler listesi alındı. Süreli yönetmen dosyası üç kararı ayrı tutar. 28 çevrimdışı test geçti. İş, işlem öncesi izin ve ödeme yok.
- [Güvenilen süreçte pilot işçisi](docs/SUBMISSION_WORKER.md#güvenilen-süreçte-pilot-işçisi) • Tek kullanımlık Unlimited teklifinin gönderim özeti, Budget anahtarının fiyat denetimi ve özel MCP bağlantısı v3 işçisinde birleşti. İzin geri çekilince işlem durdu. Üç sentetik video arşive ve incelemeye ulaştı. 980 çevrimdışı test ve 798 doğrulama geçti. Salt okunur hesap, fiyat, grup ve iki kullanılmamış anahtar kotası eşleşti. Süreli özel yönetmen dosyası yenilendi. Panelde etkin izin yok. Canlı işlem istemcileri, kesin hesap mutabakatı ve tekil yönetmen kararları bekleniyor. Üretim ve harcama kapalı.
- [Kalıcı kuyruk ve çekim izni](docs/SUBMISSION_WORKER.md#kalıcı-kuyruk-ve-çekim-izni) • Özel yedek geri yüklendi ve şema 010 geçici kopyada sınandı. Studio uygulaması güncellendi, kalıcı şema ve kayıt sayıları doğrulandı. İki kapsayıcı sağlıklı. Yeni salt okunur denetim yuvaların boş olduğunu gösterdi. Panelde izin yok, v2 etkin kalıyor. İki bağımsız olumlu panel okuması gerektiren v3 bağlaması yalnız sentetik verilerle sınandı. 17 odaklı test geçti. İş ve ödeme yok.
- [v3 onay rehberi](docs/PILOT.md#v3-onay-rehberi) • Özel raporda değişen dokuz yanıtı, 70 önerinin 157 kaynak bağlantısını ve kapsam dışı 15 gerekçeyi doğruladık. İki ekran genişliğinde okuma sınandı. Yeni salt okunur araç iki durum okumasını başvuru, kural sürümü ve panel kaydıyla karşılaştırıyor. Belge geçti, insan kararı ve etkin çekim izni bekleniyor. Olumlu izin yolu yalnızca sentetik verilerle sınandı. Dış işleme koşulları, güncel fiyat ve kota, işçi bağlantısı ve çekim başına yönetmen onayı açık. 952 çevrimdışı test ve 798 kural doğrulaması geçti. Gönderim ve harcama kapalı.
- [v3 gönderim koşulları](docs/SUBMISSION_WORKER.md#v3-gönderim-koşulları) • Üç rota onaylı belgenin üçüncü başvurusuna bağlandı. 70 etkin kural kimliği, tek plan, üç sabit çekim ve tek deneme sınandı. Özel taslak, makbuz, fiyat politikası ve tavanlarla yapılan ek çevrimdışı provada üç farklı 120 karelik sentetik dosya yerel arşiv makbuzlarına ve incelemeye ulaştı. Kararlar ve sağlayıcılar simüle edildi. Panelin güncel NO_RELEASE yanıtı üç rotada da anahtar ve fiyat sorgusundan önce akışı durdurdu. İnsan kararı, etkin çekim izni, canlı işlem doğrulaması ve son yönetmen kararı bekleniyor. 798 kural denetimi ve 944 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 497 uygulama ve tarayıcı, 386 araç testi). Özel yönetmen dosyaları iki genişlikte doğrulandı. Kalıcı veritabanına dokunulmadı. Canlı üretim, bloke ve harcama yok.
- [v3 yönetmen kontrol listesi](docs/PILOT.md#v3-yönetmen-kontrol-listesi) • Üç sağlayıcı için bire bir ayar, ayrı tavan ve kota denetimi eklendi. Unlimited sıfır kredi, Budget grubu değişken fiyat, özel MCP tek klip teklifiyle doğrulandı. İki anahtarda da kota kullanılmamıştı. Özel HTML ve JSON dosyaları yalnız Mac'te. Fiyatlı ve fiyatsız görünümler iki genişlikte kontrol edildi. Panelde insan incelemesi sürüyor. Brioi işçisinin v3 denemesini reddettiği sınandı. 798 kural denetimi ve 937 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 497 uygulama ve tarayıcı, son değişikliklerle yeniden çalıştırılan 379 araç testi). Canlı üretim, bloke ve harcama yok.
- [v3 başvurusunu doğrulama](docs/PILOT.md#v3-başvurusunu-doğrulama) • Onaylı taslak bir kez gönderildi. Üçüncü başvuru ve beş parça halindeki panel belgesi yerel taslakla eşleşti. Belge geçti. 70 öneri, 15 kapsam dışı ölçüt, sıfır açık sorun. İnsan incelemesi, çekim izni ve nihai yönetmen kararı bekleniyor. Özgün v2 korundu. Studio arşiv etiketi iki dilde güncellendi. 47 hedefli test geçti. Yerel raporda 70 yanıt ve kaynak, Studio'da süresi geçmiş fiyatların gizlenmesi dar ve geniş ekranda doğrulandı. Üretim ve harcama yok.
- [Yeni inceleme taslağı](docs/PILOT.md#yeni-panel-incelemesi-için-yerel-taslak) • Özgün v2 kaydına dokunmadan v3 taslağı ve özel karşılaştırma dosyası hazırlandı. Dokuz yanıt önerisi güncellendi, 61 yanıt korundu. 15 ölçüt kapsam dışı. Eksik alan yok. Yerel kural motoru imza ve insan incelemesi olmadan izin vermedi. Dar ve geniş ekranda karşılaştırma ile güncel pilot dosyası doğrulandı. 798 doğrulama ve 930 çevrimdışı test geçti. Panel, üretim ve harcama yetkisi değiştirilmedi.
- [Canlı kota doğrulaması](docs/PILOT.md#canlı-kota-doğrulaması) • İki anahtarda da API ile ayrılmış tavanın tamamı doğrulandı. Özel Loopling anahtarıyla fiyat alındı. Brioi grup seçimi konsolda ayrıca doğrulandı. İşçi her iki anahtarı yönetmen kararı öncesinde ve gönderim bağlantısından sonra tekrar denetliyor. Özel kanıtlar Mac'te tutuldu. Studio arayüzü veritabanı şeması değişmeden güncellendi. Mac yardımcı aracı, 39 belge testi, 17 taşıma testi, 24 MCP testi ve 16 kota senaryosu geçti. Geçici veritabanında gerçek tavanlarla çevrimdışı prova tekrarlandı. Üretim, harcama ve bloke yok. İnsan incelemesi ve son karar bekleniyor.
- [Pilot bütçe değişikliği](docs/PILOT.md#pilot-bütçe-değişikliği) • Yönetmen kararı özgün fiyat içermeyen dosyaya, yaratıcı karara, T02 politikasına ve üç ayrı tavana bağlandı. Özel kaydı ve iki rapor görünümünü 36 çevrimdışı testle sınadık. Eski tekliflere yeni süre veya üretim yetkisi verilmiyor. Yeni panel değerlendirmesi, kota denetimi, özel MCP teklifi ve son işlem kararı bekleniyor. Üretim ve harcama yok.
- [Pilota özel değişken fiyat kararı](docs/PILOT.md#pilota-özel-değişken-fiyat-kararı) • T02 kararını özgün yaratıcı onaya, istek özetine, tek gruba ve tek denemeye bağladık. İşçi kararı iki kez denetliyor. Güncel fiyatlı dosya ve fiyat içermeyen inceleme dosyası, önerilen kapsamı mevcut sıfır işlem yetkisinden ayırıyor. Süresi geçmiş teklif veya hesap tarifesi MCP teklifi sayılmıyor. Salt okunur panelde 70 öneri, 15 kapsam dışı ölçüt ve sıfır açık sorun doğrulandı. 798 doğrulama ve 908 çevrimdışı test geçti. Geçici veritabanındaki 14 senaryo yerel tavanlarla ayrıca geçti. Studio ve iki özel dosya dar ve geniş ekranda doğrulandı. Yalnız arayüz yerel hizmete alındı. Yeni panel incelemesi, özel MCP teklifi, işlem anında kota denetimi ve nihai karar bekleniyor. Üretim ve harcama yok.
- [Kota esaslı pilot provası](docs/SUBMISSION_WORKER.md#brioi-için-kota-önerisi) • Geçici PostgreSQL üzerinde Unlimited, Budget ve özel MCP akışı üç ayrı sentetik MP4 ile arşiv ve incelemeye ulaştı. Bu ilk provada yalnız anahtar tavanı onaylıydı. Kalan kota, grup, anahtar, fiyat, iade ve kayıp yanıt sınandı. 798 kural denetimi ve 903 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 497 uygulama ve tarayıcı, 345 arşiv ve inceleme). Bu sayıya dahil 12 test, özel tavanlarla ve önceki tarife senaryosuyla da tekrarlandı. Yalnız arayüz yerel hizmete alındı. Sunucu şeması korunarak iki genişlikte doğrulandı. [Fiyatsız inceleme](docs/PILOT.md#teklif-süresi-dolduğunda-yönetmen-incelemesi) güncel panel kaydıyla eşleşti. 70 yanıt insan kararını bekliyor. Açık sorun yok. Eski teklifler kullanılamaz. Güvenilen canlı kota doğrulaması, fiyat kararı, panel kararı ve nihai işlem izni yok. Canlı üretim ve harcama yok.
- [Pilot onay listesi](docs/PILOT.md#brioi-fiyat-ve-rota-denetimi) • Studio, üç çekim için gerekli kontrolleri İngilizce ve Türkçe gösteriyor. Süre dolunca erişim, tutar ve kota bilgileri gizleniyor. Üç model ve sonraki kontrol adımları görünür kalıyor. Hatalı belgeyle liste oluşturulmuyor. Çevrimdışı arayüz derlemesi ve geçici PostgreSQL üzerinde tarayıcı testi geçti. Üretim kilidi korunuyor. Kota esaslı alternatif henüz onaylanmadı.
- [Brioi fiyat ve rota denetimi](docs/PILOT.md#brioi-fiyat-ve-rota-denetimi) • Grup tarifesi ve genel tahmin eşleşti. Anahtar yalnız Budget grubunu kullanıyor. Önceden tanımlı kota kullanılmamış. İşlem fiyatı sabitlenemiyor. Gözlemde rota, fiyat, kota veya kapsam değişirse doğrulama düşüyor. Bu kayıt gönderim yetkisi vermiyor. Loopling için bekleyen maliyetin başka hesapla ve REST ile aşılamadığı, teklif kodunun yeniden kullanılamadığı da sınandı. 798 kural denetimi ve 889 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 497 uygulama ve tarayıcı, 331 arşiv ve inceleme). Özel pilot dosyası iki ekran genişliğinde doğrulandı. Panelde insan kararı bekleniyor. Üretim ve harcama yok.
- [Limitli Loopling MCP işçisi](docs/SUBMISSION_WORKER.md#limitli-loopling-mcp-gönderimi) • Özel anahtarla tek klip teklifi ve süreli hesap kanıtı eşleşti. Kuyruk toplam harcamayı ve bekleyen işleri iki kez denetliyor. Eksik yanıt, anahtar değişimi, eksik dosya, tekrar ve limit aşımı çevrimdışı sınandı. Panel okuması ve iki ekran genişliğinde özel rapor doğrulandı. 798 kural denetimi ve 883 test geçti (16 sözleşme, 15 kalite, 30 istemci, 497 uygulama ve tarayıcı, 325 arşiv ve inceleme). Mac fiyat okuyucusunun çevrimdışı kontrolleri geçti. Brioi sabit fiyat sağlayamıyor. Panel kararı ve yönetmen izni bekleniyor. Canlı işçi kurulmadı. Üretim ve harcama yok.
- [Loopling MCP ile tek klip fiyatı](docs/PILOT.md#loopling-mcp-ile-tek-klip-fiyatı) • Mac üzerinde ayrı profil ve okuma yetkisi ile model listesi ve ücretsiz teklif doğrulandı. Kling ses ayarı, tek klip fiyatı, süre, panel ve iki REST anahtarının sınırları kontrol edildi. Teklif özeti REST fiyatından ve izinlerinden ayrıldı. Brioi genel tahmini grup tarifesiyle eşleşti. Bağlayıcı REST fiyatları ve panelde insan kararı bekleniyor. 798 kural denetimi ve 858 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 497 uygulama ve tarayıcı, 300 arşiv ve inceleme). 16 yeni test bu toplama dahil. Yerel dosya iki ekran genişliğinde doğrulandı. Üretim, bloke, gönderim ve harcama yok.
- [Yaratıcı onay ve anahtar limitleri](docs/PILOT.md#yaratıcı-onay-ve-anahtar-limitleri) • Yönetmenin onayı özgün pilot dosyasıyla eşleşti. İki pilot anahtarına onaylanan limitler uygulandı ve sağlayıcı konsollarından doğrulandı. Tutarlar ve makbuzlar yalnız Mac'te tutuldu. Unlimited için sıfır kredilik teklif, diğer iki rota için tahmin ve hesap tarifesi doğrulandı. İki kesin işlem teklifi ve panel kararı bekleniyor. Önceki limit doğrulamasını geçersiz kılan değişiklikler ve fiyat aşımı uyarısı sınandı. 798 kural denetimi ve 842 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 497 uygulama ve tarayıcı, 284 arşiv ve inceleme). Yedi yeni test bu toplama dahil. Yeni dosya iki ekran genişliğinde doğrulandı. Ön kontrol, gönderim, üretim ve harcama yok.
- [Salt okunur panel istemcisi](docs/PILOT.md#bağlı-paneli-salt-okunur-doğrulama) • Durum ve kayıt listesi iki kez okundu. Eksik listesiyle beş taslak parçası doğrulandı. İki bağımsız okuma aynı inceleme dosyası özetini verdi. API, CLI ve MCP hazırlık sonuçları eşleşti. 798 kural denetimi ve 835 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 497 uygulama ve tarayıcı, 277 arşiv ve inceleme). On inceleme dosyası testi bu toplama dahil. Etkin çekim kararı yok. İşlem kaydı açılmadı, yetki ve harcama sıfır.
- [Yönetmen inceleme dosyası](docs/PILOT.md#yönetmen-inceleme-dosyası) • Güncel Pre-production Review yanıtı v2 belgesi, makbuz ve Studio kopyasıyla eşleşti. 70 öneri ve 15 kapsam dışı kural doğrulandı. Belge geçti, insan kararı bekleniyor. Üç rota için erişim, hesap tarifeleri ve teklif türleri karşılaştırıldı. Bu ilk denetimde iki ücretli sağlayıcıda anahtar limitleri yetersizdi. Özel tutarlar yalnız Mac'te kaldı. 7 yeni çevrimdışı test ve iki ekran genişliğinde görünüm denetimi geçti. Ön kontrol, hesap değişikliği, üretim ve harcama yok.
- [Gönderim, inceleme ve düzeltme](docs/SUBMISSION_WORKER.md) • Üç rotada altı farklı sentetik MP4 geçici PostgreSQL ile eşleşti. Üç ilk çekimde kamera kayması ölçüldü. Üç düzeltme için önceki izin reddedildi. Ayrı test kararlarıyla incelenen üç yeni çekim yönetmen aşamasında durdu. Kayıp yanıt, aşım, geçersiz dosya, aynı baytların başka sağlayıcı veya düzeltme olarak dönmesi ve değişen ayarlar sınandı. 798 kural kontrolü ve 825 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 497 uygulama ve tarayıcı, 267 arşiv ve inceleme). 56 işçi testi bu toplama dahil. Canlı hizmete kurulum, gerçek gönderim, harcama ve nihai onay yok.
- M3 gönderim öncesi kontrolleri • Mevcut PostgreSQL kuyruğunda provadan ayrılmış tek kullanımlık kayıt, sağlayıcı kapasitesi, işlem teklifi ve yönetmen kararı bağlandı. Üç rotanın Mac üzerindeki taşıma kodu bağlantı kurulduktan sonra da süreyi doğruluyor. 16 kuyruk, 8 panel ve 13 taşıma testi geçti. Karar, fiyat ve bağlantı yanıtları sentetik. Çalışan Studio'ya kurulum, üretim ve harcama yok.
- [Dudak kenarı ve göz hareketi](docs/PROGRAMATIK_ERISIM.md#dudak-hareketini-okuma) iki yandaki ince değişimleri ve kararlı göz ayrıntısını izliyor. İkinci kör seride 36 belirgin tepkiden 33'ü doğru çıktı, üçünde yatay hareketin sonu ikinci ölçümde kaçtı. Düzeltmeden sonra 255 eski sayısal örnek tekrar sınandı. 91 gecikme ve 90 zamanında tepki doğru sınıflandı, birinde karar verilmedi. 73 belirsiz açıklık incelemede kaldı.
- Son bağımsız seride önceki sürümle aynı 32 örnek karşılaştırıldı. Yanlış gecikme uyarısı yediden sıfıra indi. 14 gecikmeden 12'si ve 14 zamanında tepkiden 10'u doğru bulundu. Dört belirsiz açıklıkta karar verilmedi. Altı çekim zamanlaması belirsiz kaldı. Beşinde iki piksellik yatay değişim kaçtı, birinde gözler erken yükseldi. Doğru 22 sonucun 15'i ek inceleme gerektirmedi. İki kesintisiz hareket yanlışlıkla kısa duraklama incelemesine girdi. Bu seri gerçek görüntü başarısını ölçmez. Yeni ayrık çekim bekleniyor.
- 798 kural kontrolü ve 769 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 481 uygulama ve tarayıcı, 227 arşiv ve süreklilik). API, CLI ve MCP 40 planda eşleşti. Yerel izleyici güncellendi. Dört değişiklik dört tarama başlattı. İki yerel rapor dar ve geniş ekranda doğrulandı. Veriler Mac’te, son onay yönetmende. Canlı üretim, gönderim ve harcama yok.
- [Duraklama sonrası hareket](docs/PROGRAMATIK_ERISIM.md#dudak-hareketini-okuma) için ilk iki inceleme çözüldü. Bağımsız piksel ölçümü ve aralığın yeniden açılıp kapandığını gösteren yüz ölçümü ilkinde iki karelik örtüşme, ikincisinde 23 karelik gecikme gösterdi. 171 eski sayısal örnek tekrar sınandı. İlk yeni kör seride 16 gecikmeden 14'ü, 16 zamanında tepkiden 11'i saptandı. Sekiz belirsiz açıklığın tamamı incelemede kaldı. Yanlış uyarı yok. Yatay dudak hareketinde altı erken bitiş ve bir erken göz hareketi ayrıca inceleniyor. Üç yapımda yeni ayrık gerçek çekim yok. Arşiv ve süreklilik için 220 test geçti. Üçlü çevrimdışı provada üç sonuç da eşlendi, tekrar doğrulandı ve canlı kuyruk kapalı kaldı. Son onay yönetmende. Gönderim ve harcama yok.
- [Hafif aralık kalan dudaklar](docs/PROGRAMATIK_ERISIM.md#dudak-hareketini-okuma) için son aralık aynı çekimdeki daha dar bir aralıkla karşılaştırılıyor. Önceki üç yanlış uyarı artık iki aralığın kareleriyle incelemeye gidiyor. 139 eski sayısal örneğin tekrarında 98 belirgin tepki ve 41 belirsiz sonuç doğru ayrıldı. Eski gerçek çekimde gecikme işareti korundu.
- Önceden ayrılmış, önceki örneklerle ortak karesi olmayan 32 yeni sayısal örnekte bağımsız değerlendirme yapıldı. Önceki sürüm 12 hafif açıklığın onuna gecikme, ikisine zamanında tepki demişti. Güncel sürüm bunların ve dört daha belirgin açıklığın tamamında karar vermedi. Sekiz gecikme ve sekiz zamanında tepki doğru karelerde saptandı. İkisinde ayrıca zamanlama incelemesi istendi. Üç yapımın arşivinde yeni ayrık çekim bulunmadı. Gerçek görüntüde bağımsız doğrulama bekliyor.
- 798 kural kontrolü ve 756 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 481 uygulama ve tarayıcı, 214 arşiv ve süreklilik). Yerel API, CLI ve MCP 40 planda eşleşti. Mac izleyicisi güncellendi. Sabit bekleme süreli ilk denemede bildirimler ayrı ayrı doğrulanamadı. Her taramanın bitişi takip edildiğinde dört değişiklik dört tarama başlattı. Özel veriler yerelde, son karar yönetmende. Canlı üretim, gönderim ve harcama yok.
- İlk yeni kör sayısal sınamada 20 açık örneğin onunda bitiş erken bulundu. İkinci seride 16/16 bitiş doğruydu, sekiz belirsiz örneğin üçünde yanlış uyarı çıktı. Son düzeltmelerden sonra önceki 121 örnek tekrar sınandı. Ayrı tutulan son seride beş gecikme ve beş zamanında tepkinin tamamında hareket, durağan biçim ve ilk ortak yükseliş doğru karede bulundu. Sekiz belirsiz sonun beşinde karar verilmedi. Dudakların hafif aralık kaldığı üç örnek yanlış uyarı verdi. Bu sonuçlar sayısal sınamadır. Son karar yönetmende. Mac izleyicisi güncellendi ve dört ardışık değişiklikte tarama yaptı. 798 kural kontrolü ve 750 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 481 uygulama ve tarayıcı, 208 arşiv ve süreklilik). API, CLI ve MCP 40 planda eşleşti. Üretim, gönderim ve harcama yok.
- [Dudak hareketi incelemesi](docs/PROGRAMATIK_ERISIM.md#dudak-hareketini-okuma) daralma, hareketin sonu ve durağan biçimi ayırıyor. Eski örnekte on karelik fark daralma ile devam eden hareket arasındaydı. Görünür hareket ve durağan biçim arasında üç kare kaldı. Bağımsız yerel akış ölçümü aralığın sonunu destekledi. Bakış iki uçtan da geç kalıyor. Küçük ikinci hareketler ilk duraklamadan sonra da taranıyor. Tüm yapımlarda 815 kayıt, 1.572 makbuz ve yerel kaynaklar tekrar kontrol edildi. Yeni ayrık çekim yok. Gerçek çekim başarısı için yeni örnek bekleniyor.
- 798 kural kontrolü ve 741 çevrimdışı test geçti (16 sözleşme, 15 kalite, 30 istemci, 481 uygulama ve tarayıcı, 199 arşiv ve süreklilik). Yerel API, CLI ve MCP 40 planda eşleşti. İki özel rapor dar ve geniş ekranda doğrulandı. Yeni tahminler yerel deftere yazılıyor. Yalnız bağımsız gözlem geldiğinde puanlanıyor.
- [Yeni çekimlerin otomatik sınanması](docs/PROGRAMATIK_ERISIM.md#yeni-çekimlerin-otomatik-sınanması) Mac oturumunda etkin. İlk dizin bildirimi denemesi yinelenemedi. Doğrudan dosya sistemi dinleyicisiyle art arda dört arşiv dışı işaret değişikliği ayrı tarama başlattı. Ayrıca 15 dakikalık yeniden tarama var. 815 kaydın makbuzları eşleşti. Yeni bağımsız çekim yok. İki eski çekimin yalıtılmış tekrarında önceki gözlemler sabit tahminlerle eşleşti. Bir kayıtta düşük dudak açıklığı son görünür hareketten on kare erken bulundu. Bu fark incelemeye ayrılır. Son kör sayısal seride kalıcılık işareti bir örnekte son göz konumundan dört kare önce geldi. Bu işaret ilk hareketten ayrı tutuluyor. Yönetmen onayı gerekiyor. Üretim ve harcama yok.
- [Ağız ve bakış zamanında](docs/PROGRAMATIK_ERISIM.md#başlangıç-konumu-ve-tepkinin-zamanı) bir veya iki kare erken çıkan son hareket düzeltildi. İlk yeni kör sayısal seride göz kutusunun koyu kenarı yüzünden 16 açık olayın tümü kaçtı. Kenar ve açık kalma denetimleri sonrası tekrar sınamasında 36/36 açık kapanış ve 12/12 belirsiz örnek doğru ayrıldı. Ardından 20–48 kare/sn hızlarında önceki örneklerle kare paylaşmayan ayrı bir kör seride sekiz gecikme ve sekiz zamanında tepki doğru bulundu. 16/16 kapanış ve ilk ortak yükseliş tam karedeydi. Altı belirsiz zaman örneğinde çekimser kalındı. Altı yaklaşma kontrolü de beklentiyle eşleşti. Eski çekimdeki işaretler değişmedi. Bunlar sayısal ölçümler ve geçmiş kayıttan tekrar. Yeni çekim başarısı henüz ölçülmedi. Son onay yönetmende. Üretim ve harcama yok.
- Yeni çekimler için [görüntü örtüşmesi denetimi](araclar/agent_novelty.py) tüm kareleri önceki kaynaklarla karşılaştırıyor. Ayna, sıra değişikliği, kesit ve yeniden kodlama örnekleri sınandı. Düşük ayrıntı veya bölgesel düzeltme şüphesinde inceleme gerekiyor. Arşivdeki 815 kaynağın tamamını kapsayan 950 başvuru dizisi ve 249.068 kare yalnız Mac’te saklandı. İki eski örnek elendi, kısmen değiştirilmiş örnek incelemeye ayrıldı. 22/22 odaklı test geçti. Yeni bağımsız çekim bulunmadı. Son karar yönetmende, üretim kapalı.
- [Yaklaşma ve bakış zamanı](docs/PROGRAMATIK_ERISIM.md#başlangıç-konumu-ve-tepkinin-zamanı) için hareketli arama alanı, ilk kareye bağlı izleme, hedef hareketi ayrımı ve kalıcı değişimden geriye doğru başlangıç arama eklendi. İlk 32 kör sayısal örnekte yaklaşma eksiklerinin 2/6'sı yakalandı, bir belirsiz örnekte yanlış uyarı verildi. Bakış işareti 4–10 kare geç kaldı. Düzeltmelerden sonra ayrı hazırlanan 22 yeni sayısal örnekte 8/8 kusur işaretlendi, 8/8 normal hareket desteklendi ve 6/6 belirsiz örnekte karar verilmedi. İlk ortak göz hareketi 8/8 örnekte doğru karede, ağız hareketinin sonu iki kare erken bulundu. Bunlar sayısal denetim sonuçlarıdır. Arşivde ayrık yeni çekim bulunmadı. İki denetim de gerçek yeni çekimlerle bağımsız doğrulama bekliyor.
- Çevrimdışı doğrulamada 798 kural kontrolü ve 698 test geçti (16 sözleşme, 15 kalite, 30 istemci, 481 uygulama ve tarayıcı, 156 arşiv ve süreklilik). Dört eski çekimde yerel sonuçlar yeniden üretildi. API, CLI ve MCP 40 planda eşleşti. Özel karşılaştırmalar Mac'te kaldı. Son karar yönetmende. Gönderim ve harcama yok.
- [Araç hareketi](docs/PROGRAMATIK_ERISIM.md#araç-hareketi-için-ek-kanıtlar) için üç yeni kanıt eklendi. Direğin önünden geçen renk bandı biniş sırasını, üst ve alt kapı kenarları kesmedeki hareketi, iki omuz ve direksiyondaki el ise görünen çekişi sınar. Üç eski bulgu tekrar incelemeye giriyor. Örtülü temas, kilit ve fiziksel kesişme doğrulanmış sayılmıyor. 19 odaklı çevrimdışı test geçti. İki ek hareket denetimi için ayrık yerel kayıt bulunamadı. Sayısal sınama sonuçları gerçek çekimlerden ayrı tutuluyor. Son onay yönetmende. Üretim ve harcama yok.
- [Başlangıç konumu ve tepki zamanı](docs/PROGRAMATIK_ERISIM.md#başlangıç-konumu-ve-tepkinin-zamanı) için tüm kareleri kullanan iki denetim eklendi. Dokuz eski açığın altısı doğrudan, üçü dolaylı ölçümle işaretlendi. Bir küçük nesne için dar aralıktaki gözlemler ayrıştı. Bu tekrarlar ayar çalışmasıdır. Ayrık iki yeni çekimin 314 karesini bağımsız değerlendirici inceledi. Sonuçlar açılmadan önce üç kusurdan biri yakalandı. Diğer ikisi sonradan eklenen ölçümlerle aynı kayıtlarda işaretlendi. Bağımsız puan değişmedi. Diğer yapımda uygun yeni kaynak kalmadı. Yeni denetimlerin bağımsız doğrulaması yeni kaynak bekliyor.
- M3 yerel sürümde 798 kural kontrolü ve 685 test geçti (16 sözleşme, 15 kalite, 30 istemci, 481 uygulama ve tarayıcı, 143 arşiv ve süreklilik). API, CLI ve MCP 40 planda eşleşti. 15 kart ve 211 oynatma konumu denetlendi. Bir koruma kartına temas kanıtı eklendi. Önceki kararlar ve öneriler korundu. Özel rapor yerelde. Son onay yönetmende, canlı gönderim ve harcama yok.
- [Hareket denetimleri](docs/PROGRAMATIK_ERISIM.md#hareketin-hedefini-ve-sırasını-sınama) eklendi. İki yerel gözlemci farklı kareleri, beklenen seçeneği görmeden inceler. Temas, alıcı, hedef, nesne ve sıra için kısa kanıtlar gösterilir. Biniş, kapı açıklığı ve beden hareketi kamera kaymasına göre ölçülür. Kilit ve örtülü tutuş yönetmende kalır. 21 odaklı test, 134 arşiv ve süreklilik testi, 30 istemci testi geçti. Ağsız uygulama derlemesi ve yerel kurulum sonrası iki çalışmanın yanıtı değişmedi. Geçmiş açıkların tekrarı ve ayrı çekimlerle bağımsız sınama sürüyor. Özel kayıtlar yerelde. Üretim, harcama ve otomatik onay yok.
- M3 • [Bağımsız sınama](docs/PROGRAMATIK_ERISIM.md#bağımsız-sınama) ve yerel hizmet denetimi tamamlandı. Yapılandırılmış ölçümler daha önce kaçan altı bulguyu tekrar gösterdi. Dört kontrolün üçünde özellik desteklendi, birinde ölçüm yetersiz kaldı. Yeni 10 ve ardından 4 tam çekim ayrı değerlendirildi. İki hedef metni hatası özgün kaynaktan doğrulanıp tekil ölçüt düzeyinde ayrıldı. Bağımsız değerlendiricinin kalan dokuz bulgusunun hiçbiri otomatik sonuçta kesinleşmedi. 13 çekim çekimser kaldı. Bir olumlu oyda hareket tarifleri uyuşmadı. Çelişen gözlemleri karşılaştırma ve sabit kamera kontrolü eklendi. Sonradan yapılan ölçümler ilk puana katılmadı. Üçüncü yapımın önceki arşiviyle örtüşmeyen yeni tam çekim yok. İki ek kesit bağımsız çekim sayısına dahil edilmedi. Sonraki ihtiyaçlar eylemi kimin tamamladığı, nesneyle temas, sıranın ve hedefin doğrulanması. 798 kural, 16 sözleşme, 15 QC, 30 istemci, 475 arka uç ve tarayıcı, 124 arşiv ve süreklilik testi geçti. API, CLI ve MCP eşleşti. Ağsız imajda 204 kare bağlantısı doğrulandı. Özel sonuçlar yalnızca yerelde. Taslak gönderimi, harcama ve otomatik onay kapalı.
- [Kare ölçümleri](docs/PROGRAMATIK_ERISIM.md#kare-ölçümleri) göz yönü, tepki sırası ve büyüklüğü, baş hareketinin zamanı, iki sabit noktaya göre duraklama ve özgün bölgenin korunması için eklendi. Etkin kaynak ve düzeltme anahtarına bağlı kanıtlar iki turda aynı kalır. Belirsizlik veya uyarı yeni öneriyi durdurur. Yön, duygu ve fiziksel konum için gözle kontrol gerekir. Eski ölçümsüz kayıtlar okunabiliyor. Özel aralıkları ve tahminleri dışlayan kurallar genişletildi. 31 hedefli test, 121 arşiv ve süreklilik testi, 30 istemci testi ve ağsız imaj derlemesi geçti. Tam çevrimdışı paket, geçmiş karşılaştırması ve ayrı bir değerlendiriciyle yeni çekim sınaması sürüyor. Bir yapımda yeni tam çekim bulunamadı. Harcama, üretim ve yönetmen onayı yok.
- [Ajan incelemesi](docs/PROGRAMATIK_ERISIM.md#yerel-ajan-incelemesi) iki çalışmada kalıcı Studio hizmetine bağlandı. 15 kart, 36 inceleme turu, 72 rol denetimi ve tarayıcıda 199 kare düğmesi doğrulandı. İki koşullu düzeltme için altı çevrimdışı metin özeti API, CLI, MCP ve tarayıcıda eşleşti. Yedi koruma, beş ek inceleme ve bir açık yönetmen tercihi var. Ham model tavsiyesinin senaryo ile çelişebildiği görüldü. Artık gözlemin yanında doğrudan ilgili kabul koşulu gösteriliyor. İlk 14 geçmiş aralığın oyları yeni kuralla tekrar değerlendirildiğinde tümü çekimser kaldı. Ayrı görüntü bölgesi, zaman ve korunan kare ölçümleri destekleyici kanıttır. Yeni bağımsız çekimlerle doğrulama, sesin dinlenmesi ve son karar bekliyor. Çevrimdışı 798 kural, 16 sözleşme, 15 QC, 30 istemci, 452 arka uç ve tarayıcı, 112 arşiv ve süreklilik denetimi geçti. Son değişikliklerden sonra 45 hedefli test, 30 istemci testi, arayüz ve ağsız imaj derlemesi yeniden geçti. Özel veriler yerelde, önceki kayıtlar korunuyor. Üretim, harcama, gönderim ve yeni onay yok.
- [Yerel ajan döngüsü](docs/PROGRAMATIK_ERISIM.md#yerel-ajan-incelemesi) eklendi. İki ayrı yerel görüntü modeli, ayrık karelerle ikinci tur, arşiv karşılaştırması, ses, ışık, kurgu ve kalite ölçümleri ve kural tabanlı yapımcı birlikte çalışıyor. İlk geçmiş karşılaştırmasında modeller altı etiketli kusuru yakalayamadı. Üç yanlış olumlu değerlendirme ve üç çekimser sonuç üzerine kararsız yanıtın olumlu karara katılması engellendi. Bölgesel hareket, korunan alan ve komşu kare denetimleri eklendi. 44 hedefli test, 30 istemci, 112 arşiv ve süreklilik testi ve ağsız imaj derlemesi geçti. Tam paket ve kalıcı hizmet denetimi sürüyor. Son karar yönetmende, üretim ve harcama kapalı.
- [Düzeltme planları ve inceleme rolleri](docs/PROGRAMATIK_ERISIM.md#düzeltme-planları-ve-inceleme-rolleri) Studio, API, CLI ve MCP üzerinde doğrulandı. İki çalışmadaki 15 kartta 60 gözlem ve gelecekteki denemeler için 60 ayrı kabul koşulu var. Yönetim, devamlılık, kurgu ve kalite kontrol görevleri ile yapımcı özeti ayrıldı. Rol dağılımı kurala bağlı. Otomatik bağımsız eleştiri ve yönetmen kararı bekleyen konular açık. Tarayıcı 83 kare seçimini doğruladı. Yedi kısa metin çalışması için üç sağlayıcıda 21 çevrimdışı istek özeti eşleşti. Yalıtılmış provada üç gönderim engellendi, üç sentetik sonuç ters sırayla eşlendi ve yeniden doğrulandı. Çevrimdışı 798 kural denetimi, 16 sözleşme, 15 QC, 29 istemci, 440 arka uç ve tarayıcı, 112 arşiv ve süreklilik testi geçti. Son bağlantı filtresinden sonra 29 hedefli test ve kalıcı hizmet denetimleri yeniden geçti. Özel metin ve kareler yerelde. Canlı üretim, ücret ve yeni iş yok.
- [Arşiv kapsamı](docs/PROGRAMATIK_ERISIM.md#arşiv-kapsamını-karşılaştırma) Studio, API, CLI ve MCP üzerinde açıldı. Her kaynak kendi kare hızında senaryo süresiyle karşılaştırılıyor. Süre uyumu, eylemin gerçekleşmesi ve yönetmen kararı ayrı değerlendiriliyor. Değişen kaynak veya eşlemede karşılaştırma kapanır. Arşivde eksik hareketler ile açık yönetmen tercihleri bekliyor. Özel kanıtlar yerelde kaldı. Kalıcı hizmette 18 görüntü çifti doğru karelerde açıldı. Eski geri bildirim, planlar ve veritabanı hizmeti korundu. Üç programatik arayüz aynı sonucu verdi. İngilizce ve Türkçe, masaüstü ve mobil görünüm, çevrimdışı 798 kural denetimi, 16 sözleşme, 15 QC, 28 istemci, 436 arka uç ve tarayıcı, 112 arşiv ve süreklilik testi geçti. Kuyruk boş. Üretim ve harcama yok.
- [Senaryo ve kılavuz eşlemesi](docs/PROGRAMATIK_ERISIM.md#senaryo-ve-kılavuzu-eşleme) eklendi. İki çalışma için etkin başvurular salt okunur karşılaştırıldı. Senaryo ve kılavuz kareleri ayrı tutuluyor. Önceki geri bildirimler kaybolmuyor ve yeni sürüme eski bir düzeltme aktarılmıyor. Uyuşmazlıkta yönetmen kararı korunuyor. Arşivde yeterli görüntü bulunmayan eylemler açık. Studio içinde aynı kurgunun iki anı yan yana incelenebiliyor. Özel kayıtlar yalnız yerelde. Docker açılışında yalnız iki Studio hizmeti çalıştı. İnceleme dizinini yenilemek için uygulama yeniden bağlandı, veritabanı değişmedi. API, CLI, MCP ve tarayıcı doğrulandı. Çevrimdışı 798 kural denetimi, 16 sözleşme, 15 QC, 28 istemci, 432 arka uç ve tarayıcı, 112 arşiv ve süreklilik testi geçti. Eski istem biçimi korunduktan sonra 21 hedefli test ve iki kurgunun birebir uyumluluk denetimi geçti. Canlı üretim ve harcama yok.
- [Feedback & fixes](http://127.0.0.1:8777/#repairs) ile iki bağımsız kurgunun işaretli aralıkları geçmiş düzeltmelere bağlandı. Ajan gözlemleri ile yönetmen kararları ayrı tutuluyor. Doğrudan plan bağlantısı son karşılaştırmanın iki karesini açıyor. Açık senaryo ve sürüm farklarında yeni deneme önerisi kapalı. Özel dersler ve kanıtlar yerelde, inceleme dizini salt okunur. Kalıcı hizmette tarayıcı, API, CLI ve MCP doğrulandı. Çevrimdışı pakette 798 kural denetimi, 16 sözleşme, 15 QC, 27 istemci, 427 arka uç ve tarayıcı, 105 arşiv ve 7 süreklilik testi geçti. Kurgu denemeleri ve yönetmen kabulü bekliyor. Yeni çekim, gönderim ve harcama yapılmadı.
- [Geri bildirim ve düzeltme geçmişi](docs/PROGRAMATIK_ERISIM.md#geri-bildirim-ve-düzeltme-geçmişi) için dokuzuncu geçiş, API, CLI ve MCP eklendi. Onaylı karşılaştırmalar ve geçmiş düzeltmeler, ortak kural üzerinden ayrı bir hedef aralığa bağlanıyor. İyileşme iddiası için farklı kaynak, komşu kesmeler ve korunan ayrıntılar gerekiyor. 15 yalıtılmış arka uç ve 27 istemci testi geçti. Bu adımda yalnız veri katmanı ve programatik erişim sınandı. Yeni üretim ve harcama kapalı.
- [Pre-production Review ve pilot onay listesi](docs/PROGRAMATIK_ERISIM.md#pilot-onay-listesi) Studio, API, CLI ve MCP üzerinden açılıyor. Üç deneme ve anahtar bazında yuvarlama doğrulandı. v2 yalnız belge testidir. Değişen bütçe için imzasız yerel inceleme taslağı hazırlandı. Panel değiştirilmedi. İnsan kararı, etkin çekim izni ve kesin ücretli işlem teklifleri bekleniyor. Çevrimdışı pakette 798 kural denetimi, 16 sözleşme, 15 QC, 24 istemci, 411 arka uç ve tarayıcı, 105 arşiv ve 7 süreklilik testi geçti. Bütçe uyarısı eklendikten sonra yalıtılmış kümede 8 hedefli test yeniden geçti. Üretim ve harcama sıfır.
- [Pilot hazırlığı](docs/PILOT.md#pilot-teklifleri-ve-insan-incelemesi) için yerel API, erişim, sıfır kredilik teklif, genel tahmin ve hesap tarifesini ayrı gösteriyor. İki anahtarın gerekli kalan tutarı ayrı hesaplanıyor. İstek ve erişim özeti değişince veya süre dolunca teklif eşleşmesi kalkıyor. 22 arka uç ve 3 istemci denetimi geçti. Panelde v2 insan incelemesini bekliyor. Kesin ücretli işlem teklifleri, anahtar limitleri ve etkin çekim izni açık. Üretim, ayar değişikliği ve harcama yapılmadı.
- Eşleşen pilot başvurusundan sağlayıcı denetimi ve üretim engelleri ayrı ayrı okunabiliyor. Süresi dolan erişim, fiyat ve limit kayıtları ekrandan kaldırılıyor. Güncel panel kontrolünde belge geçti, açık madde yok, insan incelemesi bekleniyor ve çekim izni yok. Hesap ve limit ayrıntıları yerelde kaldı. Docker üzerinde API, CLI, MCP, İngilizce masaüstü ve Türkçe mobil görünüm doğrulandı. 798 kural kontrolü ile 16 sözleşme, 15 QC, 19 istemci, 405 arka uç ve tarayıcı, 105 arşiv ve 7 süreklilik testi geçti. Üretim öncesi gerçek teklif, kapasite, limit, erişim, izin ve ön kontrol koşulları korunuyor.
- Sağlayıcı denetimi yalnızca tam Unlimited kapsamı ve iki hesap tarifesi doğrulanırsa tamamlanabiliyor. Anahtarın kalan limitini hesap tarifesiyle karşılaştıran isteğe bağlı salt okunur kontrol eklendi. Yalnızca engellenen sağlayıcılar tutuluyor. Yanlış pilota ait, eski veya tutarsız raporlar reddediliyor. 39 hedefli Python ve 19 istemci testi geçti. Üretim, harcama ve limit değişikliği yapılmadı.
- Docker Desktop yeniden başlatıldığında yalnız iki Studio hizmeti ayağa kalktı. Daha sonra bağımsız olarak başlatılan diğer işlerin çalışması korundu. Son denetimde çalışan konteynerler arasında yalnız Studio uygulaması ve veritabanı otomatik yeniden başlatmaya ayarlıydı. Yeni veya yeniden oluşturulan harici hizmetlerin başlatma ilkeleri ayrıca değişebilir.
- Son çevrimdışı doğrulamada 798 kural kontrolü, 16 sözleşme, 15 QC, 18 istemci, 402 arka uç ve tarayıcı, 105 arşiv ve 7 süreklilik testi geçti. İlk turda sahne panosu açma adımı zaman aşımına uğradı. Tam tekrar ve üç ek tarayıcı çalıştırması geçti. TypeScript, Vite, Compose ve ağsız Docker derlemesi başarılı. Yerel uygulamada üç desen birlikte oynatıldı, ortak kare ve konum doğrulandı. Kalıcı iş, deneme ve çıktı makbuzu sayıları sıfır. Canlı model yanıtları, güncel hesap kapsamları ve ücretler sınanmadı.
- Arşiv ve sahne panosuna üç sağlayıcılı ayar ile sürüme bağlı metin isteği önizlemesi eklendi. Ortak ve özel istemler ayrı doğrulanıyor. Eski revizyon, değişen referans, eksik rota veya tohum değeri varsa istek denetimi kapalı. 19 hedefli test geçti. İki sürümlü örnekte API, CLI ve MCP aynı üç istek özetini okudu. Özel metin ve notlar bu raporda yer almadı. Kayıtlı planlar kuyruğa eklenmez.
- Ayrı çevrimdışı prova galerisinde üç sentetik zamanlama klibi kuruldu. Tarayıcıda bağlı oynatma, kare ilerletme ve ortak konum doğrulandı. API, CLI ve MCP aynı üç eşlemeyi okudu. 18 istemci testi ve iki oynatma tarayıcı testi geçti. Normal pilot görünümü değişmedi. Docker üzerinde yalnız uygulama ve veritabanı sağlıklı, kalıcı deneme sayısı sıfır.
- Arşiv kaydı ile oynatma kopyası arasındaki kesintilerde dosya kimliği korunuyor. Aynı baytların başka bir sağlayıcıya elle veya otomatik bağlanması engellendi. Kesintiden dönüş, yinelenen veya eşzamanlı işlem ve başka bir bozuk kayıttan bağımsız kurtarma dahil 29 yerel test geçti.
- Üç sağlayıcı için sentetik PILOT480 provası tek karşılaştırmayı geçici kuyruktan yerel arşiv ve oynatmaya taşıdı. Bağımsız makbuzla MP4 alma ve aynı sonucu yeniden doğrulama eklendi. 15 çevrimdışı test geçti. Üç gönderim denemesi engellendi, üç dosya eşlendi, üç tekrar doğrulandı. Canlı gönderim ve harcama sıfır.
- Docker Desktop yeniden başlatıldı. Yalnızca mevcut uygulama ve veritabanı konteynerleri açıldı. Her iki hizmet sağlıklı, yerel HTTP yanıtı 200 ve üretim kuyruğu boş. Yeniden başlama ilkesi Compose dosyasına eklendi. Diğer projelerin ayarları değiştirilmedi.
- Kör tarama sonrasında aynı görüntülerle yapılan tekrar denetiminde önceden kaçan hareket anları işaretlendi. Ek adaylar doğrulanmış kusurlardan ayrı tutuluyor. Kısmi baş kaldırma, kesme sınırları ve takip kaybı inceleme aralıkları eklendi. Değişiklikler için yeni ve bağımsız kusurlu çekimler hâlâ gerekli.
- Son çevrimdışı çalıştırmada 798 kural doğrulaması ve 546 test geçti. Kapsam 16 sözleşme, 15 bağımsız kalite, 18 istemci, 385 uygulama, 105 sayısal ve 7 birleşik tarama testidir. Yerel arayüz, API, CLI, MCP, özel rapor ve karar defteri doğrulandı. Kalıcı veritabanı hizmeti korundu. Üretim kuyruğu boş.
- [Yerel devamlılık denetimi](docs/SONUC_TOPLAMA.md#hareket-ve-etkileşim-taraması) hareket duraklaması, yön, baş kaldırma, el ve nesne hareketi ile çekilme zamanını ayrı inceliyor. Kamera kesmesi veya takip kaybı zamanlamayı belirsiz bırakabiliyor. Kurgu hedefi kusur veya çekim yetkisi sayılmıyor.
- 798 kural doğrulaması, 16 sözleşme, 15 bağımsız kalite, 18 istemci, 385 uygulama, 96 sayısal ve 5 birleşik tarama testi geçti. Arayüz çevrimdışı derlendi. Kör değerlendirmede bağımsız çekimler, önceki otomatik taramalar ve kısmi aralıklar ayrı tutuldu. Bir yapımda yeni tam çekim bulunmadı. Hareket kesintilerinin bir bölümü kaçtı. Yeni örneklerde karşı açı ve el takibi kapsamı sınırlı.
- [Yönetmen kararları](http://127.0.0.1:8777/#collected/decisions) yerel deftere kaydedildi. Bekleyen kartlar ayrı filtreleniyor. Değişen öneri veya kanıt eski kararı devralmıyor. 31 toplama testi, 18 istemci testi ve arayüz derlemesi geçti. Kalıcı hizmette tüm kararların, iki dildeki karşılaştırmaların ve API, CLI, MCP eşitliğinin doğrulaması tamamlandı. Kaynaklar, plan bağlantıları ve veritabanı hizmeti korundu.
- [Yan yana kare incelemesi](http://127.0.0.1:8777/#collected/director) sürümleri kendi kare saatleriyle gösteriyor. Yönetmen geri bildirimi, özgün çekim tarifi ve ekip yorumu ayrı etiketlendi. Karşılaştırma seçimleri, tam kareler, hareket ayrıntıları ve doğrudan kayıt bağlantıları eklendi.
- Güncel özel kartların tamamı dosya özetleri ve kaynak kayıtlarıyla doğrulandı. Gerçek yerel arayüzde tüm görüntü çiftleri, Türkçe mobil görünüm ve İngilizce masaüstü görünümü sınandı. Proje ve plan bağlantıları değişmedi. Kartların hazırlandığı sırada kararlar beklemedeydi.
- M3 ve M4 için [özel yönetmen karşılaştırması](docs/SONUC_TOPLAMA.md#yönetmen-karşılaştırmaları) eklendi. Kaynak kareleri, eski kurgu ve aynı yapıma ait alternatif kanıtları ayrı doğrulanıyor. Oturum geçmişi ve kişisel kararlar genel sonuç listesine eklenmedi. Toplayıcı ve karşılaştırmaya ilişkin 28 test geçti. İki dilli görünüm kalıcı yerel hizmette doğrulandı.
- [Devamlılık sorunları](http://127.0.0.1:8777/#collected/issues) kaynağı, önerilen kesmeyi ve eski kurguyu ayırıyor. [Yönetmen incelemesi](http://127.0.0.1:8777/#collected/uncertain) yaratıcı karar veya ek açı gerektiren görüntüleri topluyor. Katman veya önceki ret tek başına kusur sayılmıyor.
- Notlu kaynaklar [yerel tarayıcıyla](docs/SONUC_TOPLAMA.md#kareli-devamlılık-incelemesi) yeniden çözüldü. İki eşleme aynı dizini üretti. Hizmette tüm kaynak ve kurgu aralıkları, mevcut katalog bağlantıları, API, CLI ve MCP doğrulandı. Özel inceleme raporu ve kareler yalnızca yerel diskte.
- Tarayıcı testinde gezinme sonrası yanıt gövdesine erişim hatası giderildi. Yeniden çalıştırılan tam paket geçti. Kalıcı hizmette her notlu videoda kareye giderek duraklatma, iki dil ve dar ekran doğrulandı. Veritabanı hizmeti aynı kaldı. O aşamada yönetmen değerlendirmeleri beklemedeydi.
- Alt kenar denetimi artık sabit zemin çizgileri ile hareketi ayırıyor. Önceki gerçek görüntü denetimlerinde uyarı aralıkları değişmedi. Sentetik tekrar denemelerinde sınıflar aynı kaldı, beş uyarının kare aralığı değişti. 72 sayısal test geçti. Durağanlık denetiminde bölgesel değişim ile zayıf sinyal ayrıldı. Sekiz yeni birim testi geçti.
- Sabit çekimlerde aksesuar dizilimi, ilk adet, boşalan konum ve alım sayısı ayrı denetleniyor. Fazladan sıranın son elemanı, hedef sıranın sağ ucuyla karıştırılmıyor. Kesme, eksik kadraj ve yer değiştirmede karar erteleniyor. 68 sayısal test ve arayüz tip denetimi geçti.
- Yönetmen kararına bağlı başarısız prova sınıfı eklendi. Özgün hedefin doğrulanması çekim onayı vermiyor. Yerel karar işlendi. Önceki kanıt ve dizin korundu.
- [Katalog dışı çekimlerin](http://127.0.0.1:8777/#collected/archive-records) özgün yapım ve plan bilgisi ayrı gösteriliyor. API, CLI ve MCP aynı alanları denetliyor. Eski kullanım yalnız aynı yapımdaki numarasız kaynakla ilişkilendirilebiliyor. Farklı yapım, numaralı plan veya yetersiz kanıt inceleme gerektiriyor.
- İkinci eşleme turunda kapsamı doğrulanan kaynaklar eski kurgu, özgün prova, ses denemesi, hedef alternatif veya ayrı arşiv olarak kaydedildi. [İnceleme notları](http://127.0.0.1:8777/#collected/notes) bölgesel eşleşmeleri, geçmiş retleri ve devamlılık uyarılarını iki dilde gösteriyor.
- Aynı girdilerle iki çevrimdışı eşleme özdeş dizin üretti. Yeni dizin yayımlandıktan hemen sonra ilk okuma HTTP 503 döndürdü. Yeniden deneme ve art arda üç okuma beklenen raporla aynı sonucu verdi. Kalıcı bir hata görülmedi. Geçici hatanın nedeni doğrulanamadı.
- [Sonuç arşivi](docs/SONUC_TOPLAMA.md#kurgu-kanıtıyla-yeniden-eşleme) ortak kurgu kaynağını hedeflenen alternatiften ayırıyor. Birden çok plan tek videoya bağlanabiliyor. Eski inceleme kimlikleri korunuyor.
- Özel defter, video, sürüm ve kanıt özetleri birlikte doğrulanıyor. Kararsız planlar iki dilde filtreleniyor. Aynı planın kayıtlı örneği varsa iki video karşılaştırılabiliyor.
- [Önceki kurgu](http://127.0.0.1:8777/#collected/history), özgün prova hedefi ve ses denemesi ayrı tutuluyor. Eski plan numaraları güncel çalışmaya aktarılmadı.
- 798 kural doğrulaması ve 504 test geçti. Kapsam 16 sözleşme, 15 bağımsız kalite kontrolü, 18 istemci, 383 uygulama ve 72 sayısal inceleme testidir. Arayüz ve uygulama imajı çevrimdışı derlendi.
- Kalıcı yerel hizmette API, CLI ve MCP aynı raporu döndürdü. Arşiv, katalog ve kurgu dosyalarında aralık okumaları doğrulandı. Önceden kaydedilmiş bağlantı ve inceleme kimlikleri korundu. Yeni indirme, kuyruk işi, üretim veya harcama yok.

## Aşamalar

| Aşama | Tamamlanan işler | Devam eden veya bekleyen işler |
| --- | --- | --- |
| M0 | FastAPI, React, TypeScript, PostgreSQL, on iki şema geçişi, Compose, iki yapım, üç çalışma, başvuru geçmişi, oturum ayrımı ve envanter provası | Yerel kabul testleri geçti |
| M1 | Yalıtılmış provada üç yerel örnek ayrı panel koduna eşlendi. Salt okunur PostgreSQL sorgusu doğrulandı. Normal yanıt ve beş olumsuz durum sınandı. Başvuru sonucu ile çekim izni ayrıldı. | Arşiv eşlemesi iki bağımsız turda doğrulandı. Pilot belgesi eşleşti ve değerlendirmeyi geçti. İnsan incelemesi bekleniyor. Çekim izni kapalı |
| M2 | Veritabanı yedeği ve ayrı kopyaya geri yükleme doğrulandı. Sentetik baytlar kapsam ve özetle eşleştirildi. Oturum açılmış yerel uygulama sunucusunda MCP okuması doğrulandı. [Plan izni, model listesi ve kullanım sınırları](docs/CHATGPT_PLAN.md) ayrı kaydedildi. Studio’da model seçimi, tek kullanımlık inceleme ve öneri çevrimdışı doğrulandı. | Canlı çıkarım kapalı. Etkinleştirmeden önce sınırlar yeniden kontrol edilir. Aynı Mac’te taslak kurtarma kopyası doğrulandı. Fiziksel disk kaybı koruma kapsamı dışında |
| M3 | Mevcut sözleşme tek PostgreSQL kuyruğuna bağlandı. Altı rota çevrimdışı çalışıyor. [Sonuç arşivi ve plan bağlantıları](docs/SONUC_TOPLAMA.md) etkin. [Otomatik sonuç eşlemesi](docs/PILOT.md#sonuçları-otomatik-eşleme) çevrimdışı doğrulandı. Üç sağlayıcının ayarları ve [pilot videoları](http://127.0.0.1:8777/#pilot-videos) yan yana karşılaştırılabiliyor. [Pilot görünümü](docs/PILOT.md) beş eşleşmenin dördünde çevrimdışı örnek gösteriyor. [Gönderim işçisi ve düzeltme döngüsü](docs/SUBMISSION_WORKER.md) üç rota ve altı çekimle geçici veritabanında sınandı. | Genel tarifeler okundu. Brioi model listesi, Loopling hesap erişimi ve iki hesap tarifesi doğrulandı. Loopling iş gönderim yetkisi, işlem teklifi ve kapasite doğrulanmadı. Üretim izni kapalı |
| M4 | Doğrulanmış denemeden bağımsız QC taraması ve rapor denetimi sentetik örnekle geçti. Kesme noktalarında sürümlü inceleme, yönetmen beklentisi, görüntü ve nesne kontrolleri eklendi | Gerçek kaynak eşitlemesi ve insan incelemesi bekliyor |

## M1 • Salt okunur eşleme

- Bağımsız [M1 provası](README.md#m1-salt-okunur-panel-denetimi) geçici PostgreSQL kümesinde ayrı süreçler kullanır. Üç sabit sentetik çalışma için 36 salt okunur istekte üç olumlu eşleşme ve dokuz beklenen ret doğrulandı. Üç eski sürüm, üç yabancı kapsam ve üç karar değişikliği reddedildi. Tüm sonuçlarda çekim izni kapalı kaldı.
- 19 hedefli test geçti. Bağlı panel okunmadı veya değiştirilmedi. Olumlu dış eşleme hâlâ bekliyor.

- [Komut satırı denetimi](README.md#m1-salt-okunur-panel-denetimi) üç sabit örneği kabul eder. Yerel süreç ağ erişimi olmadan çalışır. Yetkili istemci yalnızca durum, filtreli liste ve yeniden durum okumasını iletir. Kural sayıları üç kaynakta karşılaştırılır. Eşleşme sonucu yalnız denetim içindir.
- Üç sentetik olumlu örnek geçti. Bağlı panelde aynı denetim üç kez `not_found` ve `allowed=false` döndürdü. Erişim hatası, yanlış kapsam ve tutarsız kayıt ayrı ele alınır.
- Bağlı panelde yalnız durum ve çalışma koduna göre filtrelenmiş liste okundu. Durum yanıtının istenen kodu geri döndürmesi, kaydın varlığını kanıtlamaz.
- Ayrı bir kontrolde iki geçmiş kaydın karşılaştırılabilen alanları güncel okumalarla uyuştu. Karar sürümü iki okuma arasında sabitti. Tarihli özette bu alan bulunmadığından geçmişle sürüm eşitliği doğrulanamadı. Bu kayıtlar yerel örneklere bağlanmadı.
- Karşılaştırıcı, yerel kaydı salt okunur işlemde seçer ve bağlantıyı kapatır. İki durum okuması arasındaki filtreli listede tek ve doğru çalışma, başvuru, senaryo, kural, karar sürümü, sahne ve plan kapsamı aranır. Yerel veya uzak kayıt değişirse sonuç geçersizdir. Ham yanıt saklanmaz. Başarılı eşleşme de izin vermez.
- Eşleme, salt okunur sorgu ve API için 24 hedefli test geçti. Bağımsız test ortamı ayırt edilemedi. Uzak kayıt açılmadı, ön kontrol, üretim veya harcama yapılmadı. Uygulama çevrimdışı kalır.

## Pictal arayüzü, tema ve dil seçimi

- Varsayılan görünüm koyu tema. Açık tema tercihi tarayıcıda saklanır, açık sekmelerde eşitlenir. İki görünümün ilk çizimi React yüklenmeden de doğru renkte. Klavye ile seçim, mobil ekran, logo değişimi, taslağın korunması ve iki dil doğrulandı. TypeScript derlemesi ve dört hedefli arayüz testi geçti.

- Varsayılan dil İngilizce. EN ve TR seçimi tarayıcıda korunur. Taslaklar, sorular ve kimlikler değişmez. Örnek metinlerin çevirisi yapım ve çalışma kapsamına bağlıdır.
- 85 kuralın altı metin alanı İngilizceye çevrildi. Kaynak kataloğun özeti, kimlik sırası ve 510 metin alanı sınandı. Özgün motor ve etkinlik koşulları korunuyor.
- Çalışma masası yerel marka kitindeki Pictal logosunu, Inter ve Instrument Serif yazı tiplerini kullanıyor. Üç logo, üç yazı tipi ve iki lisans özetle doğrulanır. Kaynak dosyalar ve özel yapım geçmişi herkese açık depoya eklenmedi. Kit yoksa sistem yazı tipleri ve metin başlığı kullanılır.

## Yerel yapım geçmişi

- İsteğe bağlı özel katalog mevcut FastAPI sunucusunda salt okunur çalışır. Yapım, çalışma ve görüntü kimliği birlikte aranır. Uygulama yalnız katalogda kayıtlı MP4 dosyalarını ve kapakları sunar. Dosya yolunu ve içerik özetini tarayıcıya göndermez. Veritabanına başvuru, onay veya kuyruk kaydı açılmaz.
- Katalog ve bağlama tanımları kod kökü dışında kalır. Dosyalar yerel hizmete salt okunur bağlanır. Katalog bulunmadığında örnek çalışma alanı kullanılabilir.
- Beş API testi geçti. Kapsam, dosya bütünlüğü, eksik kaynak, zaman işaretleri, tarayıcı erişim sınırı ve kısmi okuma denetlendi. Uygulama özel projeleri açabiliyor.

Özel kaynakları açan iki dilli dizin ve çalışma notları Git kökünün dışında tutuluyor. Masaüstü ve mobil genişlikte dil geçişi, yenileme ve yerel dosya yolları kontrol edildi. Sayfa açılışında dış istek gözlenmedi. Özel oturum bağlantıları, yapım bilgileri ve arşivler örnek veritabanına, derleme kapsamına veya depoya eklenmedi. Geçmişteki bir kabul yeni bir izin oluşturmaz.

## Mevcut Higgsfield taslaklarını koruma

- Arşivleme, üretim kuyruğundan ve uygulama sunucusundan bağımsız bir yerel komuttur. Yalnız tamamlanmış video taslaklarının mevcut dosyalarını alır. Yeni çekim, ücretli yükseltme, hesap ayarı ve uzak yazma işlevi yoktur.
- Kısmi dosya, boyut, SHA-256, akış özellikleri ve tam çözümleme denetlenir. Eski sürümün üzerine yazılmaz. Mevcut yerel kayıtlar yerinde doğrulanır. Erişim bağlantısı makbuza veya günlüğe eklenmez.
- Altı çevrimdışı arşiv testi geçti. Bağlı geçmişteki tamamlanmış taslaklar yerel dosya ve makbuzlarla karşılaştırıldı. Doğrulanmayan proje bağları gelen kutusunda tutuluyor.

## Yerel oynatma ve geçmiş

- Uygulamada her proje, sahne ve sürüm ayrı açılıyor. Katalog varsa varsayılan görünüm özel yapımlardır. Örnek çalışma alanına geri dönülebilir. Arama, medya türü, sürüm, plan işaretleri ve kare adımları yalnız yerel oynatıcıyı etkiler.
- Arşiv makbuzları ile proje dosyalarının özet ve boyut eşitliği kontrol edilir. Eşleşmemiş videolar ayrı gösterilir. Oynatma ve arşivleme bir yetki kararı üretmez.
- 11 hedefli test geçti. Gerçek tarayıcıda sentetik klip geçişleri, yenileme ve veri değişmezliği sınandı. Yerel proje kopyaları ve gelen kutusu dış çağrı olmadan ayrıca açıldı.

## Arşiv ile proje eşleştirmesi

- Gelen kutusunda kayıp, sembolik veya boyutu değişmiş katalog kaynağı bağlı sayılmaz. Yerel arşivde bir kopya varsa oynatıcı içeriğini ayrıca doğrular. Kopya yoksa kayıt erişilemeyenler arasında kalır.
- Tarihsel çekim kayıtları iş kimliği, özet ve kare sayısı üzerinden kontrol edildi. İnceleme örnekleri denemelerin alt kümesidir. Proje bağlantısı veya yaratıcı onay üretim tarihinden çıkarılmaz.
- 17 hedefli test geçti. Özel kurulumda yerel arşiv yeniden tarandı. Yeni indirme veya hata oluşmadı. Tarayıcıda projeler, plan seçimi ve gelen kutusu açıldı. Dış istek ve oynatma hatası görülmedi.

## Günlük yerel arşiv kontrolü

- [Çalışma düzeni](docs/TASLAK_ARSIVI.md) yeni ve kayıp taslakları önce ele alır. Sonra geçmişten düşmüş olanlar dahil bütün yerel makbuzlar boyut ve SHA-256 ile denetlenir. Kullanıcının cihazındaki zamanlama ayrıdır. Kaynak kurulumu otomatik erişim başlatmaz.
- Sekiz çevrimdışı arşiv testi geçti. Önceki tam taramanın yinelenmesi ve boş girişle yerel kontrol, eldeki kopyalarda eksik veya hatalı dosya göstermedi. İlk gerçek zamanlanmış koşu henüz gözlenmedi.

## Sağlayıcıdan bağımsız deneme arşivi

- [Yerel dosya kabulü](docs/TASLAK_ARSIVI.md#üç-sağlayıcının-hazır-mp4-dosyaları) aynı plan ve deneme için üç farklı sağlayıcının mevcut çıktısını saklıyor. Etiket, kaynak dosya ve geçerli sürüm ayrıldı. Operatörün kaynak beyanı sağlayıcı doğrulaması sayılmaz. Sunucu özgünleri ve ek klasörü salt okunur açar.
- Üç yeni arşiv testiyle birlikte 14 denetim geçti. Sürüm ayrımı, aynı dosyanın tekrarı, farklı içeriğin üzerine yazılmaması, kayıp kopya ve hatalı video kontrol edildi. Sağlayıcıdan yeni çıktı talep edilmedi.

## Aynı planı üç sağlayıcıyla karşılaştırma

- [Yapım düzeni ve kararlar](docs/YAPIM_MODELI.md) yapım, çalışma, plan ve deneme bağını korur. Erişim alanı ve sezon düzeni öneri aşamasında. İçerik türü, dağıtım biçimi, tür etiketleri ve sağlayıcılar ayrı özelliklerdir.
- Ortak istem, süre, kadraj oranı ve sağlayıcı başına rota, model, farklı istem, tohum, kaynak ve not bir sürümde saklanıyor. PostgreSQL kaydı değişmez. Tekrarlar, eşzamanlı kayıt, yabancı klip, eski sürüm ve içerik değişimi sınandı. Kayıtlar bu cihazdaki oturumlar arasında görülebilir.
- Yerel görüntüler yan yana oynatılabilir. Farklı plan, deneme ve model etiketleri görünür. Geçmiş klipler yeni bir üretime mal edilmez. Prova üretim kuyruğuna iş bırakmaz. Gerçek çoklu gönderim için ayrı işlem izinleri, rota doğrulaması ve maliyet denetimi gerekecek.
- Tarayıcı testinde yeni sürüm açılırken ikinci bir kayıt yazılabildiği görüldü. Düzenleme ve kayıt düğmeleri ayrıldı. İki bilinçli kaydetme için tam iki POST denetlendi. Bağımsız Git kopyasında geçici dizinin tümü paket sanılıyordu. Kardeş QC klasörü bulunan paket ile tek başına kaynak kurulumu ayrıldı. İki test kümesi de yeniden geçti.

## Arşivin son kontrolü

- Günlük komut tarama zamanı, makbuz ve doğrulanmış bayt sayısı ile hata toplamını tek adımda yayımlar. Taslak kutusu dosya durumunu ve tarihli sonucu ayırır. Eksik, eski veya hatalı kontrolü belirtir. Yedeklenen veritabanının kapsamı ayrıca görünür.
- 16 hedefli test, TypeScript ve arayüz derlemesi geçti. Yalnız yerel dosyalarla yapılan yeni SHA-256 kontrolü eksik kopya göstermedi.

## Karşılaştırma taslaklarının korunması

- Düzenlenen istem, rota, tohum, klip seçimi ve notlar aynı sekmede yapım, çalışma ve katalog sürümüne göre saklanır. Kalıcı sürüm ancak kullanıcının kaydetme işlemiyle oluşturulur. Başarıdan sonra geçici taslak temizlenir. Kaydedilmemiş taslağı değiştirme ve silme onay gerektirir.
- Aynı sekmede yenileme, çalışma ekranına dönme, ayrı sekme, geçmişi açma, kaydı yeniden deneme ve silmeyi iptal etme akışları sınandı. Eşzamanlı derleme sırasında bir tarayıcı zaman aşımı görüldü. Derleme tamamlandıktan sonra tekrarlı denetim ve tam iki test kümesi geçti.
- Özgün devir paketi temiz bir geçici dizinde tekrar doğrulandı. Özel kurulumda gelen kutusundaki tarihli bütünlük özeti, arşiv klibi seçimi ve tüm yapımlarda yerel oynatma kontrol edildi. Uygulama ile PostgreSQL sağlıklı. Açık kaynak imajı yalnız kaynak kodundan oluşturuldu.

## Hazır videoyu karşılaştırmaya bağlama

- Üç sağlayıcı sütununda **Add local MP4** yedi etiketi hazırlar. Yerel komut etiketleri ve dosya yolunu gizli girişle alır. Dosya yolunu Studio’ya göndermeden kopyayı ve makbuzu oluşturur. Eski JSON girişi korunuyor.
- **Refresh and link** yalnız güncel sürümdeki tek makbuzlu eşleşmeyi seçer. Sunucu dosyanın boyutunu ve SHA-256 özetini kontrol eder. Hata durumunda seçim ve yazılan notlar korunur. Kalıcı karşılaştırma sürümü ayrı kaydedilir. Sağlayıcı ve model bilgisi operatör beyanıdır.
- TypeScript ve Vite geçti. Önce 28 hedefli test, ardından geçici PostgreSQL üzerinde 85 uygulama testi geçti. Chromium’da iki dil, dar ekran, yanlış model, değişen sürüm, makbuzsuz kayıt, aynı boyutta bozuk video, oynatma ve tek kayıt denetlendi. Geçici terminalde iki giriş de ekrana yansımadı.
- Bu adım yalnız sentetik verilerle sınandı. Özel kurulum yeniden başlatılmadı. Canlı bağlantı, kuyruk işi veya harcama yok. Yerel engel yok.

## Kayıtlı karşılaştırmaları süzme

- **Filter versions** ile seçili çalışmanın kayıtları plan, deneme ve modele göre birlikte süzülebiliyor. Model seçimi kayıtlı varyantlara bakıyor. Eşleşen sürüm sayısı ve toplam gösteriliyor. Filtre dışında kalan açık sürüm korunuyor. Hiç eşleşme yokken de güncel taslağa ve yazılan notlara dönülebiliyor.
- Filtreler tarayıcıda çalışıyor. Geçmiş yalnız ilk açılışta okundu. Filtreleme sırasında yeni istek, kayıt, sağlayıcı bağlantısı veya kuyruk değişikliği gözlenmedi. Özel arşiv ve çalışan kurulum değiştirilmedi.
- TypeScript, Vite, 10 hedefli karşılaştırma testi ve geçici PostgreSQL üzerinde 86 uygulama testi geçti. Dört sentetik kayıtta benzer adlar, birden fazla model, boş sonuç, açık sürüm ve taslağın korunması sınandı. Chromium’da İngilizce koyu ve Türkçe açık görünüm toplam altı genişlikte kontrol edildi.
- Yerel engel yok. M1 için olumlu dış eşleme bekleniyor.

## İki kayıtlı sürümü inceleme

- **Compare with** seçilen referansı solda ve açık kaydı sağda gösterir. Ortak ayarlar, sağlayıcıya özgü seçenekler, kullanılabilir klip bağları, tahminler ve inceleme notları yan yana görülebilir. **Changes only** aynı kalan satırları gizler.
- Aynı numaralı farklı planlar, değişen sağlayıcı sırası, eklenen veya çıkarılan sağlayıcı, boş tohum ve sıfır ayrı sınandı. Filtre dışında kalan referans ve taslağa dönüşte kaydedilmemiş notlar korundu. İnceleme yeni kayıt veya kuyruk işi oluşturmadı.
- TypeScript, Vite, 11 hedefli karşılaştırma testi ve geçici PostgreSQL üzerinde 87 uygulama testi geçti. İngilizce koyu ve Türkçe açık görünüm toplam altı genişlikte incelendi. Uzun istem ve notlar 320 piksel genişlikte yatay taşma yapmadı.
- Özel kurulum ve arşiv değiştirilmedi. Canlı işlem veya harcama yapılmadı. Yerel engel yok.

## Kaynaklara göre yerel arşiv kontrolü

- [Archive health](docs/TASLAK_ARSIVI.md#kaynak-bazında-kontrol) açık istekle proje kataloğunu, Higgsfield taslaklarını ve üç sağlayıcıdan içe aktarılan denemeleri ayrı ayrı denetler. Katalogda aynı içerik yer alsa bile kayıp taslak kopyası eksik sayılır. Boyut ve SHA-256 doğrulaması oynatma önbelleğinden bağımsızdır.
- Eksik, değişmiş veya okunamayan dosyalar sağlayıcıya göre sayılır. Hatalı makbuzlar ve makbuzsuz dosyalar kaynak düzeyinde görünür. İstemci yalnız sayısal özet, kaynak, sağlayıcı ve kontrol saatini alır. Durdurma ve diğer kaynakta hata olsa da incelemeye devam etme sınandı.
- TypeScript ve Vite, 29 hedefli test ve geçici PostgreSQL üzerinde 97 uygulama testi geçti. Okuma sırasında değiştirilen dosya, aynı boyutta bozulma, eski sürüm, sembolik bağlantılar, boş klasör, erişim sınırları ve yinelenen denetimler sentetik örneklerle kontrol edildi. İki dil ve iki tema toplam altı ekran genişliğinde denendi.
- Gerçek arşiv okunmadı. Günlük görev ve özel kurulum değişmedi. Bu kontrol bağımsız fiziksel yedek kanıtı sağlamaz. Yerel test engeli yok.

## Komşu planların sınır kareleri

- [Review cut boundaries](docs/YAPIM_MODELI.md#kesme-noktalarını-inceleme) oynatmayı durdurur. İşaretli kliplerde önceki planın son, seçili planın ilk ve son, sonraki planın ilk karesi birlikte görülebilir. Bir kareye tıklamak ana oynatıcıyı oraya taşır ve plan seçimini korur.
- Tarayıcının bildirdiği görüntü zamanı hedefle karşılaştırılır. Bu bilgi yoksa konum tahmini olarak belirtilir. Komşusu olmayan uçlar boş kalır. Otomatik kalite kararı verilmez.
- Sentetik kliplerde tek karelik plan, ilk ve son kesmeler, işaretsiz giriş, hızlı seçim, zaman bilgisi desteği olmayan tarayıcı, iki dil ve mobil ekran geçti. Önizlemeler yeni dosya, dış istek veya kuyruk işi oluşturmadı. İki temada toplam altı genişlik incelendi.
- TypeScript, Vite, Compose yapılandırmaları, 98 uygulama, 16 M3, 15 bağımsız QC testi ve 798 kural doğrulaması geçti. Yerel engel yok. Çalışan özel kurulum değişmedi.

## Kesme noktasında süreklilik bulguları

- İşaretli bir klipte seçili kesmenin iki karesi vurgulanır. [Bulgu, önem ve sorumlu](docs/YAPIM_MODELI.md#süreklilik-bulguları) her iki komşu plandan görülebilir. Aynı sekmede tamamlanmamış gözlemler kesme bazında saklanır. Tahmini konumda yeniden inceleme düğmesi kapalı kalır.
- Altıncı şema geçişi gözlem ve durum geçmişini ayrı, değişmez kayıtlarla tutar. Kaynak ve işaret sürümü oynatmada ve kayıtta eşleşmelidir. Eşzamanlı yeniden inceleme, eski veriye yazma ve yinelenen istekler sınandı. Kuyruk veya izin kararı değişmez.
- TypeScript, Vite ve 10 hedefli test geçti. Geçici veritabanında gözlem, tekrar inceleme ve yeniden açma zinciri yeniden başlatma ve geri yükleme sonrasında korundu. Chromium'da iki tema ve iki dilde 320–1480 piksel arası altı genişlik incelendi. Yerel engel yok.

## Taslakları atama yapmadan gruplama

- [İnceleme grupları](docs/TASLAK_ARSIVI.md#inceleme-grupları) aynı kadraj oranında üç kare örneğini, kalanlarda zaman yakınlığını kullanır. Doğrulanmış yerel dosyalardan ayrı bir dizin üretir. Örnek görüntüler kaydedilmez. Dizin yenilenene kadar yeni taslaklar ayrı kalır.
- Gelen kutusunda gruba göre filtreleme, önceki ve sonraki gruba geçme, sessiz önizleme ve tekil inceleme çalışır. Bozuk dizin listeyi engellemez. Eşleşmiş bir klip eski dizin aracılığıyla yeniden eklenemez. Grup veya dosya adından otomatik atama yoktur.
- 17 hedefli test, TypeScript ve Vite geçti. Sentetik kayıtlarda bozuk medya, okunamayan makbuz, yinelenen üyelik, kaynak değişikliği, iki dil ve dar ekran sınandı. Yerel engel yok.

## Yerel kurtarma

- Depolama ve kurtarma yalnız bu Mac’le sınırlı. Ayrı bir disk geliştirme koşulu değildir. [Kurtarma kopyası](docs/TASLAK_ARSIVI.md#aynı-macte-kurtarma-kopyası) mevcut taslakları ve makbuzları yeni, özel bir dizine alır. Kopya kaynak arşivden bağımsız olarak boyut, SHA-256 ve makbuz kümesiyle doğrulanır.
- 16 hedefli test geçti. Sentetik örneklerde kaynak sonradan değiştirildi, bir çift tamamen kaldırıldı, kopyalama kesildi ve hatalı bağlantılar denendi. Mevcut hedefe yazılmadı. Günlük arşiv görevi değişmedi. Disk arızası riski sürüyor.

## Çekim panosu

- [Çekim panosunda](docs/YAPIM_MODELI.md#çekim-panosu) kaynak seçimi, altışar planlık görsel sayfalar, ilk, orta ve son kareler, sürümlü plan notları ve yerel referans deneme bulunur. Kesme incelemesine ve üç sağlayıcı karşılaştırmasına geçilebilir. Belirsiz eşleşmeler boş kalır.
- Yedinci geçiş plan kayıtlarını kurgu, işaret ve sürüme bağlar. Değişen referans, eşzamanlı kayıt, yeniden deneme, tek karelik plan, iki dil ve mobil gezinme dahil 29 hedefli test geçti. TypeScript ve Vite geçti.

## Çekim Öncesi ve yedi iş akışı

- [Plan kontrolleri](docs/YAPIM_MODELI.md#çekim-öncesi-ve-plan-kontrolleri) son kayıtlı sürümü, altı not alanını, bitiş ile sonraki başlangıcı ve referans dosyasını aynı kurgu içinde denetler. İki planın hareket ve süreklilik notları yan yana açılır. Giriş kesmesi bir kez sayılır. Açık engeller ve yeniden incelemeler ayrı görünür. Doğrulama ve oynatma aynı deneme sürümünü kullanır.
- 85 ölçüt korundu. Hazırlık sorusu ve görüntü denetimi aynı kural kimliğinden okunur. Bu yerel ek, kayıtlı kanıtların varlığıyla sınırlıdır. Boşlukları, değişen referansları ve eksik komşu notlarını gösterir. Kural etkinliği, insan kabulü, yetki, izin ve kuyruk değişmez. Raporun panel durumu denetlenmedi olarak kalır.
- İlk tam turda iki tarayıcı testi eski oynatma adresini ve birden fazla öğeyi seçen açma düğmesini bekledi. Aynı sürümü doğrulayan istekler ve ilgili denetimin seçimi ile tam tur yeniden geçti. İki dilde ve iki temada 320–1480 piksel arasında altı genişlik denendi. Temiz kopya testi ve yerel uygulama geçişi tamamlandı.

## Proje kontrolleri ve yerel API

- **Project checks** her çalışmanın işaretli kurgularını ve mikslerini aynı ekranda gösterir. Kullanıcı eksik notları, açık bulguları, referans durumlarını ve işaretsiz başlangıçları ilgili sürüme geçerek inceleyebilir. Kaynak okunamazsa sonuç boş kalır. Değişen kurgu için eski panoya geçiş yapılmaz.
- `/api/v1/productions`, `/api/v1/shot-checks`, `/api/v1/takes`, `/api/v1/comparisons` ve oturum başlığı isteyen `/api/v1/openapi.json` eklendi. GET ile HEAD kimlikleri ayrıldı. Uygulama ve API aynı plan kontrollerini kullanır. Özetler salt okunur işlemde üretilir. Dosya yolu, istem ve gözlem metni özetlere girmez.
- İşaretler görüntüdeki gerçek kesmeyi kanıtlamaz. Aralıklar her kaynak için ayrı sayılır. Aynı çalışma içindeki eşit zamanlama grupları aynı kare hızı, kare sayısı ve işaret konumlarını belirtir. Görüntü eşitliği, etkin kural veya onay çıkarılmaz.
- 47 hedefli test, TypeScript ve Vite geçti. Kapsam, doğrulanamayan medya, aynı işaretlere sahip ayrı kurgular, mobil görünüm ve iki dil denendi.

## CLI ve MCP

- [Programatik erişim](docs/PROGRAMATIK_ERISIM.md) ile yerel yapımlar, işaretli kurgu raporları, plan ayrıntıları, sürüme bağlı denemeler, karşılaştırma ayarları, kurallar ve çevrimdışı rotalar okunur. CLI için ek paket gerekmez. MCP resmî SDK ile stdio kullanır.
- Varsayılan durumda yedi okuma işlemi vardır. İki yerel yazma işlemi açık seçim ister. Aynı ortak istemci yalnız yerel hizmete erişir. Hassas notlar CLI argümanlarına yazılmaz. Makbuzlar kullanıcı metnini geri döndürmez. İnsan kabulü, panel, sağlayıcı ve kuyruk yetkileri korunur.
- Geçici veritabanında CLI ve MCP aynı kurguya yazıp birbirinin sonucunu doğruladı. İlk denemede sentetik kimlik biçimi düzeltildi. Sürüm çakışması, tekrar gönderim, iletişim hatası ve yönlendirme denendi. Başvuru, kuyruk ve deneme sayıları değişmedi. Temiz kopya testleri ve yerel çalışma masasında salt okunur karşılaştırma tamamlandı.

## Arşivden plan notları ve çekim sonrası denetim

- [Yerel ilk sürüm aktarımı](docs/PROGRAMATIK_ERISIM.md#arşivden-ilk-plan-sürümü-ve-çekim-sonrası-inceleme) kaynak ve geri bildirim kayıtlarını doğru işaret aralığına bağlar. Aday, seçilen referans ve insan kararı ayrıdır. Aktarım var olan notları değiştirmez. PostgreSQL işleminde prova, yeniden deneme ve toplu geri alma sınandı.
- Kadraj, kısa aralık, tek kare sıçraması, düşük hareket ve işaret içi görüntü değişimi için yerel ölçüm eklendi. İki dilde geri bildirim konu başlıkları ile kontrol özetleri API, CLI ve MCP üzerinden okunur. 24 hedefli uygulama testi ve 5 istemci testi geçti. Panoda gösterim ve tam test turu tamamlandı.
- İlk sürümün kaynakları, yönetmen notlarından türetilen kontroller, belirsiz eşleşmeler ve ölçüm noktalarının komşu kareleri panoda açılır. Ses örnekleri ayrı dinlenir. Aday önizlemesi kayıtlı referansı değiştirmez. Proje özeti ile aralık filtreleri inceleme işaretlerini ve bağlantısız kayıtları gösterir.
- İlk tarayıcı denemesinde açık panoyu yenileme sonrasında ikinci kez açmaya çalışan test düzeltildi. Hedefli deneme ve tam tur geçti. Yerel kurulum ve veri doğrulaması tamamlandı.
- Tüm işaretli aralıkların ilk sürümleri özel arşivden aktarıldı. Altı not alanı ve komşu aralıkların giriş çıkış notları kayıtlı. Eşleşmesi belirsiz veya karşılığı bulunmayan kaynaklar boş bırakıldı. Kısmi referansların kapsamı yerel kaynak notlarında belirtilir. Kullanıcının incelemesi bekleniyor.
- Kayıtlar uygulamadan tekrar okundu. Notlar, referanslar, kaynaklar ve ölçümler girdiyle karşılaştırıldı. Aynı aktarımın tekrarı yeni kayıt önermedi. Yalnız bu Mac’teki süzülebilir rapor ve özel veri dosyaları depo dışında tutuldu.

## Çekim sonrası ikinci tarama

- [Yerel tarayıcı](docs/PROGRAMATIK_ERISIM.md#çekim-sonrası-ikinci-tarama) kaynak dosyayı yeniden doğrular. Görüntü değişimini iki yandaki harekete göre değerlendirir. Kısa parlaklık değişimini ve dar kenarları ayrıca bildirir. İlk işaretin öncesi ve işaret üzerindeki değişimler kapsanır.
- Kaynak yüksekliği, yazı süresi ve konumu, özgün ses kanallarının düzeyi, ses otomasyonu ile eylem zamanı ve provada kesilebilecek replikler ayrı ölçülür. Önceki sürüm ve kullanıcı değerlendirmeleri korunur. İkinci tarama verileri salt okunur kitaplığa bağlanır. Kontrol özetlerinde özel metin bulunmaz.
- 31 hedefli test geçti. İlk sentetik hareket örneği periyodik olarak başlangıç parlaklığına sıçrıyordu. Kesintisiz hareket sınaması için yönü kademeli değişen örnek kullanıldı. Çekim panosunda ikinci tarama görünümü ve özel karşılaştırmalar eklendi. Kurgu kareleri ile başka bir provaya ait gözlemler ayrı belirtilir. Arşivdeki ilk ölçümler korunur.
- Eşleştirilmiş tüm dosyalarda ilk sonuçlar yeniden üretildi. İkinci taramanın dosya bazında tekrarında kareler, ölçümler ve tarihsel inceleme kayıtları aynı kaldı. İnsan yorumu, sürüm farkı, halen gözlenen ve örnekte giderilmiş bulgular ayrı etiketlendi. Tarayıcıda küçük ekran, kaynak filtresi ve komşu kareler denendi. Yerel kurulum denetimi tamamlandı.
- Kurulu uygulamada tüm işaretli sürümlerin API, CLI ve MCP sonuçları eşleşti. Tarayıcıda kaynak yüksekliği, ses, prova zamanlaması ve görüntü değişimi filtreleri ile komşu kareler açıldı. Dış istek, yazma veya sayfa hatası gözlenmedi. Özel karşılaştırma raporu ve örnek kareler depo dışında kaldı. Otomatik kontroller insan onayı vermez.

## Yönetmen notlarıyla süreklilik

- [Çevrimdışı tarama ve veri sözleşmesi](docs/PROGRAMATIK_ERISIM.md#yönetmen-notlarıyla-süreklilik) yönetmen beklentisini kare bazında gözlemle karşılaştırır. Kasıtlı değişim, kadraj dışı durum, örtülme ve sürüm uyuşmazlığı ayrılır. Kimlik ve niyet için görsel inceleme gerekir.
- Sınıf sayısı değişimleri iki taraftaki örnekler, ortak doku ve sabit konumla süzülür. İsteğe bağlı bölge ölçümleri belirgin renk konumu, parlak ayrıntı ve hareket değişimi içindir. Model çevrimdışı çalışır. Özel gözlemler ve görseller Git dışında tutulur.
- API, CLI ve MCP için aynı kayıt üzerinden metinsiz sonuçlar sağlandı. 37 hedefli test geçti. Kalibrasyon ve yerel kurulum doğrulaması tamamlandı. Otomatik bulgular karar veya izin oluşturmaz.
- Proje listesi, sürüme özgü durum filtresi, zaman sırasıyla karşılaştırılan iki kare ve ölçüm sekmesi eklendi. İngilizce ve Türkçe arayüz derlendi. Çekim panosu ile proje kontrollerinin iki tarayıcı testi geçti. Denetim sırasında yeni çekim notu veya karar yazılmadı.
- İlk taramada küçük nesneler sayım dışında kaldı. Algılanan bir nesnenin kadraja bütünüyle sığmadığı örnekler de vardı. Önceki geniş planı sonraki açıyla karşılaştıran görünürlük hedefi ve yatay kenar ölçümü eklendi. Algılama eksikliği ayrı gösteriliyor. Görüntüden çıkış, örtülme ve farklı sürüm, yokluk kanıtı sayılmıyor.
- 23 sentetik süreklilik testi ve tam çevrimdışı paket geçti. Geçmiş örneklerin yeniden oynatımı yalnız aynı veri üzerindeki tutarlılığı gösterir. Yeni kurgularda doğruluk oranı henüz ölçülmedi.
- İşaretli her kurgu kendi içerik özeti ve işaret aralıklarıyla tarandı. Seçili kaynaklarda komut satırı tekrarları aynı kare ölçümlerini verdi. Kurulu uygulama, CLI ve MCP özetleri ile ayrıntıları eşleşti. Tarayıcıda yönetmen notu, görüntü ipucu ve iki kare görünümü denendi. Özel raporun arama, süzme, yakınlaştırma ve küçük ekran kontrolleri geçti. Kaynaklar, inceleme kararları ve iş kuyruğu değişmedi.
- Kısıtlar devam ediyor. Nesne algılayıcısı küçük veya örtülü ögeleri kaçırabiliyor. Yeterli kare bulunmayan kısa kesmeler sayı denetimi dışında kalıyor. Yeni bir kurgu için gözlemler yeniden eşlenmeli. Rol, beden yönü, temas ve kasıtlı zaman atlaması insan tarafından değerlendirilmeli.

## Son tam test turu

Başlangıçta dağıtımda kural motoru, M3 sözleşmesi ve bağımsız QC aracı vardı. Yerel API, arayüz ve kalıcı kuyruk bulunmadı. İlk paket doğrulaması geçti. Özgün kural dosyaları ve kardeş QC kaynakları korunuyor.

| Denetim | Sonuç |
| --- | --- |
| Kural motoru | 85 ölçüt, iki arayüz ve komut satırında 798 doğrulama geçti |
| M3 sözleşmesi | 16 test geçti |
| Bağımsız QC | 15 test geçti |
| Uygulama | Geçici PostgreSQL üzerinde 201 test geçti. Atlanan test yok. |
| CLI ve MCP | 5 istemci testi geçti. API, CLI ve MCP uçtan uca provası uygulama sayısına dahil. |
| Arayüz | TypeScript ve Vite geçti. Chromium ile iki dil, iki tema, karşılaştırma taslağı, yerel içe aktarma, filtreler, sürüm farkları, arşiv kontrolü, çekim panosu, plan kontrolleri ve kesme noktaları sınandı. |
| Temiz Git kopyası | `5028a9f` ile çevrimdışı npm kurulumu, TypeScript, Vite, 50 hedefli uygulama testi, 16 M3 ve 5 istemci testi geçti. Kopya test sonunda temiz kaldı. |
| Görüntü ölçümleri | Ayrı tarama ortamında yedi sentetik piksel testi geçti. |
| Yapılandırma | Compose normal ve örnek ayarlarla doğrulandı. Docker motorunun yanıt vermemesi yeni imaj kurulumunu engelledi. |
| Gizlilik | 48 Git dışlama örneği, geçmiş ve seçili değişiklikler denetlendi. Gitleaks bulgu bildirmedi. |

**Tam pakette 237 test ve 798 kural doğrulaması geçti.** Ayrıca yedi piksel testi geçti. Temiz kopyadaki 71 tekrar toplama dahil edilmedi. Denetimler yerel bağımlılıklarla ve sentetik verilerle çalıştı. Özel envanter sayılmadı. Testler gerçek arşivi kullanmadı. Canlı üretim ve harcama yapılmadı. İnsan kabulü ve M1 için olumlu dış eşleme bekleniyor.

## Yerel kurulum doğrulaması

- `5028a9f` için yerel tarama tamamlandı. Geçici PostgreSQL ve ayrı bir portta açılan Studio ile özel deneme raporlarının salt okunur kabulü sınandı. Sayfalı API, CLI ve MCP sonuçları aynıydı. Her çalışmada bir denemenin otomatik ve bağımsız kareleri oynatıcıda açıldı. Geçici kümede yazma kaydı oluşmadı. Özel görsel rapor dört ekran genişliğinde dış istek olmadan çalıştı.
- Docker Desktop çalışır durum bildirdi ancak motor sorguları zaman aşımı ve HTTP 500 ile sonuçlandı. Normal uygulama portu yanıt vermedi. Paylaşılan motor yeniden başlatılmadı. Güncel imajın kurulması ve kalıcı çalışma masasının yeniden doğrulanması bekliyor.

### Önceki kurulum

- Önceki kurulumda yalnız uygulama `b2a8122` sürümüne güncellendi. İmaj yerel önbellekten ağsız derlendi. Önceki imaj geri dönüş için saklandı. PostgreSQL çalışmaya devam etti ve şema yedinci geçişte kaldı. O kontrolde uygulama ve veritabanı sağlıklıydı.
- Aktarım öncesi ve sonrasında yerel veritabanı yedekleri okundu. Özgün kaynaklar salt okunur bağlandı. Prova işlemi geri alındı ve ardından yerel ilk sürümler kaydedildi. Başvuru, iş, deneme, karşılaştırma ve süreklilik bulgusu sayıları değişmedi. Kullanıcıya ait sürümler korunur.
- Arşiv aktarımından sonra tarayıcıda işaret süzme, aday görüntüleme, yalnız ses örneği, işaretler arasında ilerleme ve ölçülen konumun iki komşusuyla birlikte gösterimi sınandı. Panel kararı ve otomatik yaratıcı kabul üretilmedi.
- Kurulu sürümde yedi okuma işlemi API, CLI ve MCP üzerinden aynı sonuçları verdi. Tüm işaretli kurguların özet ve plan ayrıntıları karşılaştırıldı. Tarayıcıda her çalışmanın proje kontrollerinden doğru panoya geçildi. İki dil ve iki temada masaüstü ve mobil görünümler denendi. Dış istek ve kayıt değişikliği gözlenmedi.
- Kaynak bütünlüğü, görüntü ve ses akışları ile seçili geçiş kareleri yerelde incelendi. Görsel gözlemler ve kare örnekleri depo dışındaki özel raporda tutuldu. Onaylar ve yapım kayıtları değiştirilmedi.

### Önceki şema geçişi ve kurulum geçmişi

- Uygulama imajı ve yeni şema geçişini tanıyan geri dönüş imajı yerel önbellekten ağsız derlendi. Geçişten önce PostgreSQL yedeği alındı, içindekiler listelendi ve yedeğin tamamı okundu. Geçici veritabanında sentetik plan sürümleri yeniden başlatma ve geri yükleme sonrasında aynı kaldı.
- Docker Desktop kapalıydı. Mevcut iki hizmet kendi birimleriyle yeniden başlatıldı. Yalnız uygulama `3e001ac` ile yenilendi. Yedinci geçiş uygulandı. Uygulama geçişi sırasında PostgreSQL yeniden başlatılmadı. Tüm uygulama bağlamaları salt okunur kaldı. İki hizmet sağlıklı.
- Kurulumda işaretli tüm kurgular için panoya, kesme geçmişine ve denetime salt okunur erişildi. Aralık toplamları ve kısmi oynatma yanıtları doğrulandı. Tarayıcıda her çalışmadan seçilen bir kurgunun ilk, orta, son kareleri, görsel sayfası, kural soruları, kesme komşuları ve gelen kutusu filtreleri sınandı. Dış istek, yazma veya sayfa hatası gözlenmedi. Görüntü konumunun doğrulanması içerik kabulü sağlamaz.
- Önceki imajda OpenAPI belgesini denetim amacıyla oluştururken üç medya yolunun GET ve HEAD işlemleri için yinelenen işlem kimliği uyarısı alındı. Yeni sürümde işlemler ayrıldı ve benzersiz işlem kimlikleri sınandı.
- Yerel veritabanı yedeği ayrı bir fiziksel medya yedeği sağlamaz. M1 olumlu dış eşlemesi bekliyor.

## Alternatif çekimlerde süreklilik

- Referans listesi dışındaki denemeler için salt okunur tarama eklendi. Kaynak ve model özetleri ile kare sayısı doğrulanır. Kesme denetimiyle birlikte çekim içi ani değişim, özne boyutu, kadraj kenarı, zemin sınırı ve önceden incelenmiş görüntü ayrıntısı karşılaştırılır. Yönetmen koşulları ölçümden önce verilir. Zayıf görünürlük veya eksik nesne algısı onay ya da hata sayılmaz.
- 30 hedefli test geçti. Özel denemelerin ilk tahminleri, ayrı inceleme notları açılmadan önce sabitlendi. Aynı kaynak baytları, geçmiş kurguyla olası örtüşmeler ve kararsız örnekler ayrı tutulur. Hareket ve görüş alanı kaynaklı kaçırmalar aşağıdaki denetimlere işlendi.

### Deneme incelemesi

- Medya oynatıcısı denemeyi kaynak anahtarına bağlar. İki kare arasında geçiş, belirsiz ölçüm, otomatik ipucu ve bağımsız değerlendirme ayrıdır. `GET /api/v1/takes`, `pictal takes` ve `pictal_takes` aynı süzülmüş özeti sunar. Özel gözlem metni yalnızca sabitlenmiş denemenin yerel ayrıntısında açılır.
- Çevrimdışı arayüz derlemesi, 16 API testi ve bir Chromium testi geçti. Kaynak değişikliği, kapsam dışı okuma, boş rapor, kare seçimi, dil ve mobil görünüm sınandı. Ölçümler ve geçici oturum denetimi tamamlandı. Kalıcı kurulum bekliyor.

### Hareket ve görünürlük denetimleri

- [Deneme taraması](docs/PROGRAMATIK_ERISIM.md#alternatif-deneme-incelemesi) kesintisiz geri çekilme koşulunu, sabit arka plandaki ayrıntı kaybını ve görünür yaklaşma hareketini ölçer. Yerel Vision ile 24 fps görüntüde baş ve bilek hareketleri gövdeye göre karşılaştırılır. Kadraj dışı bagaj kayıp sayılmaz.
- 36 kural testi ve dört piksel testi geçti. Üç ayrı komut satırı taraması önbellekten bağımsız olarak aynı raporu üretti. İlk kör grupta kaçırılan hareketler düzeltme sonrası yeniden değerlendirildi. Yeni kör grup, genişleyen kadraj ve başlangıç konumu için ek denetim gerektiğini gösterdi. İlk tahminler korunuyor.

### Yeni örneklerde düzeltme

- İkinci kör ölçümün ilk tahminleri saklandı. Kadraja kenardan kademeli giriş, ilk görünümde hatalı zemin konumu, sabit işarete göre kişi sırası ve çift dikey parlama denetimleri eklendi. İkinci kişinin görülemediği plan açık inceleme olarak kalır. Elle konmuş işaret ve sensör ölçümü ayrıdır.
- 45 hedefli çevrimdışı test geçti. Aynı örneklerdeki düzeltmeler ayrı kaydedildi. Yeni ölçümün bağımsız doğrulaması için farklı çekimler gerekir. Özel notlar ve kaynak görüntüler yerel kalır.

- Kaynak dosyanın farklı olması görüntünün tümüyle yeni olduğunu kanıtlamaz. Geçmiş kurguyla ve önceki örneklerle benzer kare dizileri ayrı tutuldu. Bu ayrımdan sonra yeni kör sınamada kalan sorunlar otomatik olarak bulunamadı. Sonraki düzeltmelerin aynı görüntülerdeki başarısı bağımsız doğrulama değildir. Anlam, rol ve mekân değerlendirmesi açık inceleme gerektirir.

## M4 · Bağımsız çekim karşılaştırması

- Tam kare parlaklık örüntülerini önceki değerlendirmeler, kurgular ve yeni grubun kendi içinde karşılaştıran çevrimdışı denetim eklendi. Yansıtma, parlaklık farkı ve farklı kare sıraları hesaba katılır.
- Aday kümesi ve önceki sürümün tahminleri özel yerel alanda sabitlendi. Yeni kaynaklar ile yalnızca makine taramasından geçmiş çekimler ayrı izleniyor. Ayrıntısız yüzeyler ve ağır kırpmalar için benzerlik bulunmaması bağımsızlık kanıtı sayılmaz.
- 13 sentetik sınama geçti. Yerel örneklemde dışlama kümesine karşı ve ikili taramada eşik üstü örtüşme bulunmadı. Bağımsız değerlendirme etiketleri henüz açılmadı. Canlı işlem yapılmadı.

## M4 · Görüş alanına bağlı süreklilik ipuçları

- Kadrajdaki insan sayısı, bagaj, arka planda beklenen kişi, kesintili tavan profili ve iniş yönüne göre basamak görünümü için yerel ölçümler eklendi. İngilizce ve Türkçe etiketler, salt okunur rapor ve ana makine komutları güncellendi.
- Dört önceki kaçırma ilgili olayda inceleme ipucu verdi. Görüntüler ayar için kullanıldığından bağımsız başarı sayılmadı. Karşılaştırma çekimlerinde yeni yanlış uyarı görülmedi.
- Kod, adaylar, beklenen olaylar ve tahminler sabitlendikten sonra ayrı görsel inceleme açıldı. Kalabalığın başka bölgede toplanması, zorunlu geniş açılışın yakın başlaması ve kenardan doğal çıkış için düzeltme gerekiyor.
- 208 uygulama testi, 32 görüntü testi, 798 kural doğrulaması, 16 sözleşme, 15 QC ve 5 istemci testi geçti. Derleme ve Compose yapılandırmaları doğrulandı. Üretim, harcama ve onay yok.

## M4 · Bağımsız incelemede bulunan sapmalar

- Arka planda işaretlenen alanı başka yerdeki kişilerden ayıran denetim ve grup açılışının tek kişilik yakın plana dönüşmesi için ayrı ipucu eklendi. Doğal çıkış sırasında kişinin kapladığı kenarla sınırlı değişim elendi.
- İlk kör sınamada iki sorun kaçtı ve bir yanlış uyarı çıktı. Üçü yeniden oynatmada düzeldi. İlk ölçüm korundu. Ayrı bir çekim grubunun sonraki kör sınamasında pencere arkasında kısmen görünen kişiden kaynaklanan bir yanlış uyarı bulundu.
- 209 uygulama testi ve 34 görüntü testi geçti. Kural, sözleşme, QC, istemci, derleme ve Compose kontrolleri de geçti. Yerel motor yanıt vermedi. Paylaşılan hizmetler yeniden başlatılmadı.

## M4 · Görüntü kanıtı ve ikinci karşılaştırma

- Araç içinde kısmen görünen kişinin boy eşiği nedeniyle yok sayılması önlendi. Uyarı belirsizliğe döner. Plan seçimi, bölgeyi kapatan nesneler ve uzun tavan profili kesintileri için sınamalar eklendi.
- İki kör turda toplam iki sorun kaçtı, iki yanlış uyarı oluştu. Belirsiz kadrajlar ayrı bırakıldı. Tekrarda kaçırmalar işaretlendi ve iki yanlış uyarı kalktı. Ek düzeltmelerin aynı görüntülerde doğrulanması bağımsız başarı sayılmadı. Sonraki karşılaştırma için farklı kaynaklardan doğrulanmış olumlu örnekler gerekiyor.
- Sayısal karşı örneklerde çerçevenin ortasındaki uzun boşluklar ve görüşü kesen araçlar incelendi. Yalnız grup sayısını doğrulayan ipucu bagaj eksikliğine kanıt sayılmaz. Değişen bir sentetik kontrolde genel sıçrama uyarısı kaldı.
- 211 uygulama, 35 yerel görüntü, 16 sözleşme, 15 QC ve 5 istemci testi ile 798 kural doğrulaması geçti. TypeScript derlemesi, Compose yapılandırması ve çevrimdışı envanter toplamları doğrulandı. Doğrudan tarayıcı komutları saklanan sonuçları yeniden üretti.
- Yalıtılmış PostgreSQL oturumunda API, MCP ve CLI aynı sonuçları verdi. Masaüstü ve mobil kare incelemeleri geçti. Önceki yerel raporların kopyaları korundu. Kalıcı uygulama ve Docker motoru yanıt vermedi. Canlı üretim, harcama ve otomatik onay yok.

## M4 · Planın kendi koşulları ve zaman aralığı

- Üç açık durumda özgün çekim talimatı, yerel kaynak ve kullanılan kurgu aralığı karşılaştırıldı. Zamanlama ile ekran yönü sapmaları ayrıldı. Geniş plan ölçütü tek kişilik ayrıntıya taşınmadı.
- Çekim aralığı, poz, kadraj, ayak konumu ve ışık zamanlaması için koşullar eklendi. Gözlemler, olası hatalar ve bağımsız değerlendirmeler ayrı saklanıyor. Önceki raporlar aynı sözleşmeyle okunabiliyor.
- Bağımsız görüntü incelemesi açılmadan önce kod, üç yapımın örnekleri, koşullar ve tahminler sabitlendi. Kadrajdan taşma bulundu. Araçtaki küçük kişi ile hareketli ön planın değerlendirmesi sürüyor. Çıkarıma dayalı kaynak bağlantıları kataloğa yazılmadı.
- 214 uygulama ve 41 görüntü testi, 798 kural doğrulaması, 16 sözleşme, 15 QC ve 5 istemci testi geçti. Ön yüz, envanter toplamları ve Compose yapılandırmaları doğrulandı. Üretim ve harcama yok.

## M4 · Bağımsız karşılaştırma ve değişikliklerin yeniden denetimi

- Üç yapımda önceki örneklerle ve kendi içinde benzerlik taramasını geçen çekimlerin görsel denetiminde tam boy koşulundaki kadraj kaybı saptandı. Tek bir sorun örneği genel başarı oranı için yetersizdir.
- İlk ölçümde bir ön plan çıkışı yanlış alarm verdi. Araç içindeki kısmi kişi için yeterli kanıt üretilemedi. İkinci ölçümde hareket sınırı ve araç içindeki tutarlı konum kullanıldı. İlk sonuçlar ayrı tutuldu. Önceki taramalarda yalnız ilgili çıkış uyarısı değişti.
- 214 uygulama ve 43 görüntü testi geçti. Kural, QC, envanter, sözleşme ve istemci sınamaları, derleme ile Compose doğrulaması geçti. Dokuz doğrudan komut satırı ölçümü aynı çıktıyı üretti. Yalıtılmış tarayıcı, API, MCP ve CLI denetiminde iş kuyruğu değişmedi.
- Normal yerel hizmet yanıt vermedi. Kimliği çıkarıma dayanan adaylar kataloğa alınmadı. Ek hata örnekleri ve kalıcı hizmetin yeniden doğrulanması bekleniyor. Canlı işlem yok.

## M4 · Görünürlük, konum ve durma zamanı

- Önceki belirsiz grup görüntüsü kaynak kareleri, plan yönü ve aynı dosyaya bağlı inceleme ile çözüldü. Grup görünse de kişi yanlış camdaydı ve dışarıda kalması gereken kişi kapanışta görünmedi. Sonraki kurguda kullanılan bölüm bu açıdan önce bitiyor.
- Sabit araçtaki cam konumu ve karşı taraftaki sabit kişiyle son görünürlük ayrı sınanıyor. Ana kişinin kadraj sınırı, ayakların durma süresi ve tek kesme anı için isteğe bağlı koşullar eklendi. Konum işaretleri aynı planda ölçülür. Kimlik, koltuk teması ve onay çıkarımı yapılmaz.
- 48 sayısal görüntü testi ve dört plan sözleşmesi testi geçti. Üç yapımın ayrık örneklerindeki ilk kestirimler bağımsız değerlendirmeler açılmadan önce kaydedildi. Hataların karşılaştırması ve kapsamlı regresyon denetimi sürüyor.
- Yerel konteyner yöneticisi açık görünüyor ancak motor ve uygulama zaman aşımına uğradı. Paylaşılan hizmetler yeniden başlatılmadı. Üretim ve harcama kapalı.

## M4 · Ayrık çekimlerde iki bağımsız sınama

- İlk 30 çekimde 16 doğrulanmış sapmanın dördü, ayrı tutulan altı çekimde iki sapmanın biri aynı olay ve aralıkta işaretlendi. İlk sınamada bir, ikinci sınamada iki yanlış kesme uyarısı vardı. Doğrulanamayan tek bir adımın zamanlaması sayıya girmedi. Birden çok sapma aynı çekimde olabilir. Bunlar zor örneklerdir, geneli temsil etmez.
- Flaşın ardından görüntü hareketinin sürmesi, durma anından sonraki ayak izi ve işaretli çizginin ötesindeki son konum inceleniyor. Kısmi profillerde tek kişi sayımı ile baskın kişinin konumu ayrıldı. Hareket yönü tek başına ekran tarafı koşulu sayılmıyor.
- Aynı görüntülerin son tekrarında 18 sapmanın 12’si işaretlendi. Üç yanlış kesme uyarısı kalktı. Bu sonuç yeni bağımsız puan değildir. Yolcu görünürlüğü, çok kısa adımlar ve aralıklı kadraj kaybı için kare incelemesi gerekiyor. Kaynağı dolaylı eşleşen çekimler katalog dışında tutuldu.
- 215 uygulama ve 51 görüntü testi, 798 kural denetimi, 16 sözleşme, 15 QC ve beş istemci testi geçti. Derleme, envanter ve Compose kontrolleri başarılı. 25 katalog ölçümü komut satırında aynı sonucu verdi. Yalıtılmış API, MCP, CLI ve tarayıcıda okuma doğrulandı. Kuyruk değişmedi.
- Docker Desktop açık ancak motor ve kalıcı hizmet yanıt vermedi. Yerel bağımsız değerlendirme ve uygulama durumu ayrı tutuldu. Canlı üretim, sağlayıcı isteği ve harcama yok.

## M4 · Kısa hareket ve yolcu görünürlüğü

- İsteğe bağlı kare sıklığında inceleme, kısa kadraj kaybı ve durma sınırındaki ayak hareketi için eklendi. Sabit araçta yalnızca görülen cam bölümü ve eşleşen ayaklar kullanılabiliyor. Belirsiz durma anı otomatik karar vermiyor.
- Önceden kaçan altı örneğin tekrarında altısı da incelemeye girdi. Üçü dolaylı yolcu belirtisi. Önceki puanlar korunuyor. Bağımsız ölçüm için ayrılan görüntüler ve sayısal sınama sonuçları karşılaştırma öncesi sabitlendi.
- 55 sayısal görüntü ve beş sözleşme testi geçti. 23 yerel komut satırı tekrarı aynı çıktıyı verdi. Ayrık değerlendirme ve regresyon sürüyor. Canlı üretim ve harcama kapalı.

## M4 · Kesme zamanlaması ve kısa poz hataları

- Yeni görüntülerde iki aydınlatma değişimi ek kesme sanıldı. Bir kadraj uyarısı doğrulanan aralıktan önce geldi. Geçişin görüntü dokusu ve aynı kenarda süren temas artık ayrıca ölçülüyor. İki karelik ani poz sıçraması, yavaş adım ve baskın kişiyi kaybetme için gerileme testleri eklendi.
- Önceki 18 doğrulanmış olayda aynı koşulu karşılayan işaretler 12’den 16’ya çıktı. Kalan iki olayda yalnızca dolaylı uyarı var. Son konum ile ilk temas anı ayrı tutuldu.
- İlk ölçümde 22/30, düzeltilmiş tekrarda 29/30, ayrı kör sette 18/18 sonuç eşleşti. Bir örnekte eksik pozlar nedeniyle karar verilmedi. Sayısal örnekler gerçek görüntü başarımı olarak sayılmıyor.
- 216 uygulama, 58 sayısal görüntü, 798 kural, 16 sözleşme, 15 QC ve beş istemci denetimi geçti. Derleme, envanter ve Compose doğrulandı. 23 komut satırı tekrarı aynı çıktıyı verdi. Yalıtılmış ortamda API, MCP, CLI ve tarayıcı okuması eşleşti. Kuyruk değişmedi. Kalıcı hizmet ve Docker motoru süre aşımında. Canlı üretim veya harcama yok.

## M4 · Ayrık kaynaklar ve doğrulama sonrası yeniden sınama

- İlk 21 kaynakta on doğrulanmış olay bulundu. Kontrol türü ve kare aralığı birlikte arandığında ilk ölçümde yedisi doğruydu. İki geniş aralıkta kesme sayısı yanlıştı. Bir kadraj uyarısı erken geldi. Aynı görüntülerdeki düzeltme tekrarı on olayı da buldu. Bu tekrar bağımsız bir başarı oranı değildir.
- Düzeltmeden sonra ayrılan dokuz adayın altısı eski görüntülerle örtüştü. Kalan üç çekimde iki ayrı inceleme aynı iki kusuru doğruladı. Bir kesme doğru karede bulundu. Kadraj uyarısı yanlış karelerdeydi. Kutu alt sınırı gerçek kesilmeyi kanıtlamıyor. Ayakkabı ile alt kenar arasındaki görünür zeminin denetlenmesi açık.
- Bir yapımda kalan tüm kaynaklar önceki karelerle örtüştü. Bu yapımın on eski çekimiyle yapılan tekrar dört olayı da buldu. Diğer yapımda altı geçici eşleşmenin yalnızca bakış sürekliliği sınandı. Doğrulanmış kusur görülmedi ve otomatik atama yapılmadı.
- Çevrimdışı raporda 40 inceleme ve 193 kare doğrulandı. Masaüstü ve dar ekranda filtreler, büyütme ve klavye gezinmesi geçti. 26 komut satırı tekrarı eşleşti. API, MCP, CLI ve tarayıcı kontrolleri yalıtılmış ortamda yeniden geçti. Yerel kayıtların doğrulama özetleri karşılaştırıldı. Özel içerikler Git dışında kaldı. Canlı üretim veya harcama yok.

## M3 · Üç sağlayıcı için pilot hazırlığı

- Mevcut rota sorgusuna [pilot görünümü](docs/PILOT.md) eklendi. API, CLI ve MCP aynı beş sağlayıcı ve model eşleşmesini kontrol eder. Varsayılan sekiz kayıt değişmedi. Dört eşleşmenin çevrimdışı örneği var. Loopling HappyWan yerel katalogda bulunmuyor.
- İlk üçlü için Higgsfield Seedance 2.5 Unlimited, Brioi HappyWan ve Loopling Kling 4.5 öneriliyor. Prova girdileri sırasıyla metin, video ve kare örneği. Ortak referans kanıtı, hesap kapsamı ve maliyet bilinmeden adil kıyas veya otomatik gönderim yapılamaz.
- M1 olumlu dış eşlemesi ve sağlayıcı erişimi açık. Tek kuyruğa bağlanacak ayrı varyant işleri, canlı bağdaştırıcılar, işleme özel karar, fiyat ve yetki kayıtları gerekiyor. Süreklilik denetimlerinin tüm olası kusurları bulması pilot ön koşulu değildir.
- Üç hazırlık testi, altı istemci testi, 16 sözleşme ve 19 geçici veritabanı testi geçti. Yanıtlar yalnızca çevrimdışı bilgi verir. Sağlayıcı çağrısı, canlı üretim ve harcama yok.

## M4 · Yolcu konumu ve kadraj kanıtı

- Önceki iki yolcu olayı için aynı kişi üzerindeki yüz, boyun ve iki bilek görünür yol çizgisiyle eşleştirildi. Dışarıda durma ve yanlış cam farklı sinyallerdir. Önceki yanlış cam puanları değiştirilmedi. Kadrajda ilk kutu teması yerine ardışık karelerdeki kenar karşıtlığı karşılaştırılıyor. Önceki yanlış aralık doğrulanan kesilmeye taşındı.
- İki ayrı incelemeyle karşılaştırılan beş yeni kaynakta bir kesilme doğru bulundu, iki temiz kadrajda uyarı olmadı, bir kadrajda yanlış uyarı çıktı ve bir pencere ölçümü sonuçsuz kaldı. Yol çizgisi görülemeyen kayıt yeni yolcu koşulunun olumlu kanıtı sayılmadı. Bağımsız 12 sayısal yolcu sınamasında tüm kararlar eşleşti.
- 219 uygulama testi, 60 sayısal görüntü testi, 798 kural, 16 sözleşme, 15 QC ve altı istemci testi geçti. 12 komut satırı tekrarı ölçümlerle eşleşti. Yanlış kadraj uyarısında kaynak çözünürlüğü inceleniyor. Canlı üretim ve harcama kapalı.

## M4 · Kaynak çözünürlüğünde alt kenar denetimi

- Son RGB satırı görüntü küçültülmeden önce doğrulanıyor. Üç karelik aralık önceki karedeki zeminden bağımsız. İlgili çekimde işaret gerçek kesilme aralığının içinde kaldı. Ayrı çekimdeki yanlış uyarı yerini belirsizliğe bıraktı. Yeni görüntülere ait ilk kör puanlar değişmedi.
- İlk sayısal kenar setinde 8/12, üç karelik düzeltme sonrasında aynı örneklerde 9/12 eşleşme görüldü. İkinci bağımsız sette 6/8 sonuç eşleşti. Üç kusur doğru aralıkta saptandı, iki temiz görüntü incelemeye kaldı. Zemin ayrımı ve yalnızca temas eden tabanlar hâlâ insan kontrolü gerektiriyor.
- 219 uygulama testi, 61 görüntü testi, 798 kural, 16 sözleşme, 15 QC ve altı istemci testi geçti. Derleme, envanter ve Compose doğrulandı. 12 yerel komut satırı ölçümü eşleşti. Yalıtılmış API, MCP, CLI ve tarayıcı kontrolleri geçti. Kuyruk değişmedi. Çevrimdışı rapor iki ekran genişliğinde doğrulandı.
- Sıradaki üretim adımı M1 olumlu dış eşleme ve M3 karşılaştırma sürümünden sağlayıcı başına ayrı iş hazırlığı. Canlı bağdaştırıcılar, ortak referans, erişim, maliyet ve işlem yetkisi doğrulanmadan pilot açılmaz. Docker motoru ve kalıcı uygulama süre aşımında. Özel dosyalar yerel kaldı. Canlı üretim veya harcama yok.

## M3 · Üç sağlayıcı için istek ve yanıt bağdaştırıcıları

- Beş saniyelik tek bir sentetik iskele planı, aynı İngilizce metinle 16:9 ve 480p olarak hazırlanıyor. Üç ayrı model için yalnız metin kullanılıyor. Kamera, el, ayakkabı ve arka plan hareketi karşılaştırılabilecek. Gerçek yapım verileri kullanılmıyor.
- Higgsfield MCP taslağında Unlimited seçili, kredi kullanımı kapalı. Model takma adı geçmişte gözlendi. Brioi HappyWan ve Loopling Kling 4.5 için REST gövdeleri ile durum yanıtları ayrıştırılıyor. Loopling tekrar anahtarı denemeye ait. Belirsiz yanıt uzlaştırma gerektiriyor.
- 13 bağdaştırıcı ve 16 sözleşme testi geçti. İstek gövdesi ve prova zarfı ayrı özetleniyor. Gerçek fiyatlar bilinmiyor. Hesap, güncel katalog ve canlı taşıma doğrulanmadı. Gönderim ve harcama yok.

## M3 · Tek karşılaştırma ve üç ayrı çekim işi

- `.venv/bin/python -B -m backend.pilot_queue` geçici PostgreSQL üzerinde aynı karşılaştırmaya bağlı üç iş ve üç ayrı deneme oluşturdu. Yeniden okuma aynı kimlikleri döndürdü. Üç deneme de `dry_run` durumunda kaldı ve üçünün de işçi tarafından alınması reddedildi.
- 008 geçişi tek kuyruğu koruyor. Yeni karşılaştırma bağı yalnız prova kayıtlarında kullanılıyor. Hazırlık yarıda kalırsa üç yazım birlikte geri alınıyor. Kalıcı kümeye kurulum veya kayıt yapılmadı.
- Eşzamanlı tekrar, yeniden başlatma, değiştirilen istek, başka kapsam ve geri alma dahil 25 test geçti. Sağlayıcıya gönderilen iş ve harcama sıfır.

## M1 · Arşivdeki çalışma bağları ve pilot planı

- Yerel yapım, bölüm, sahne ve çekim kayıtları ayrı kaynaklardan doğrulandı. Bağlı paneldeki iki arşiv çalışması için durum, tek çalışmaya göre filtreli liste ve yeniden durum okundu. İlk turun özetleri Mac’te tutuldu. İkinci turda iki çalışma da eşleşti. Tarihli kaynakta eksik karar sürümü geçmişe dönük doğrulanmış sayılmadı.
- Bağlı paneldeki üç sentetik sorgu `not_found` döndürdü. Yerel üç olumlu prova ile dokuz beklenen ret geçti. Pilot işlerini oluşturmadan önce ilgili sentetik başvuru, panel kodu, kural sürümü ve plan da karşılaştırılıyor. Bu eşleme uzak pilot kaydının bulunduğunu göstermez.
- Panel ve kuyruk için 30 test geçti. Karar, plan listesi, bölüm veya okuma sırasında yerel bağ değişirse eşleşme geçersiz. Ham panel yanıtı kaydedilmedi. Panelde yazma, işleme özgü ön kontrol, canlı üretim ve harcama yok.

## M3 · Prova işleri ile olağan işleri ayırma

- İlk tam uygulama taramasında iki geri alma testi aynı yapımın daha önce açılmış olağan planını buldu. Yeni sentetik pilot kodu panel örneğinde bağımsız tanımlandı. Plan, başvuru ve çekim denemesi eşleşse bile farklı karşılaştırmanın veya olağan işlemin aynı işe eklenmesi her iki yönde reddediliyor.
- Üç sağlayıcıda da beklenen işlem ve tam gövde denetleniyor. Ek medya, kredi kullanımı, farklı çözünürlük veya başka işlem isteği engelliyor. Sentetik pilot dışındaki bir kapsamdan önizleme alınamıyor.
- API, panel ve kuyruk için 50 hedefli test ve tek karşılaştırmalı prova geçti. Tam taramanın tekrarı sürüyor. Gerçek gönderim veya harcama yok.

## M3 · Tek pilot önizlemesi için API, CLI ve MCP

- [İlk pilot](docs/PILOT.md) üç gövdeyi, ortak metni, istek özetlerini ve canlı engelleri içeriyor. [Üç istemci](docs/PROGRAMATIK_ERISIM.md) aynı `view=draft` sonucunu okuyor. Çalışan hizmette `node clients/pictal.mjs routes --view draft` kullanılabilir. `view=pilot` beş rota seçeneğini ayrı tutuyor.
- Yeni görünüm parametre, ücretli geçiş, medya veya özel üretim girdisi kabul etmiyor. CLI ve MCP içeriği ve özetleri tekrar doğruluyor. İzole sunucudan alınan çıktı yerel oluşturucuyla aynı. İstemcilerin altı testi ve API, uçtan uca erişim ve kuyruk dahil 31 hedefli test geçti.
- İlk taramadaki iki çakışma giderildi. Tam çevrimdışı tekrarında 252 uygulama, 61 sayısal görüntü, 16 sözleşme, 15 QC ve altı istemci testi ile 798 kural doğrulaması geçti. TypeScript, derleme ve Compose yapılandırması doğrulandı. Docker motoru ve kalıcı hizmet yanıt vermedi. Güncel kod geçici oturumda çalıştı. Sağlayıcıya gönderim ve harcama yok.

## M3 · Pictal Studio içinde üçlü pilot

- Rota provasında ayrı bir sentetik pilot önizlemesi var. Ortak istem, süre, en boy oranı, çözünürlük, çekim ve model kodları ile eksik onayları Türkçe veya İngilizce gösteriyor. Kullanıcının seçili çalışmasından veri almıyor.
- Sekmedeki önizleme ilk açılışta tek bir yerel okuma yapıyor. Dil değişikliği yeni istek oluşturmuyor. 320 pikselde açık tema, masaüstünde koyu tema ve 503 hatasından sonra yeniden okuma doğrulandı. Sekiz tarayıcı, uç ve dil testi geçti. Önizleme sağlayıcıya veya kuyruğa yazmıyor.

## M3 · Kayıp yanıt ve durum sorgusu

- Higgsfield tekil iş sorgusu, Brioi ve Loopling durum okumaları sentetik örneklerle doğrulandı. Bilinen iş kimliği kayıp yanıtta korunuyor. Kimlik yoksa durum isteği hazırlanmaz. Başka iş kimliği reddediliyor. Yinelenen olay aynı kaydı döndürüyor.
- Son tam tarama temiz. 254 uygulama, 61 görüntü, 16 sözleşme, 15 QC ve 6 istemci testi ile 798 kural doğrulaması geçti. İki bağımsız prova ayrıca çalıştı. Üç sentetik panel eşleşmesi, dokuz beklenen ret, üç ayrı kuyruk işi ve üç engellenmiş alma işlemi doğrulandı. Arayüz derlendi. Compose yapılandırması geçti.
- Yerel rapor ve JSON taslakları bu Mac’te saklandı. Kalıcı uygulamaya kurulum yapılmadı. Sonraki adım pilotun bağlı test panelinde doğrulanması. Hesap kapsamı, gerçek fiyat ve işleme özel onaylar açık. Canlı üretim ve harcama sıfır.

## M1 · Pilot kaydını tek başına doğrulama

- Yeni [salt okunur denetim](README.md#pilotun-bağlı-panelde-denetlenmesi) sadece sabit pilot için durum, filtreli liste ve tekrar durum istiyor. Plan sayısı eşit olsa da istenen kod yoksa doğrulama geçmiyor. Yanıtlar saklanmıyor. Çalışan Studio veya kalıcı veritabanı gerekmiyor.
- Bağlı Çekim Öncesi panelinde pilot için iki durum okuması da `NO_RELEASE`, liste boş. Köprü `not_found` ve `allowed=false` döndürdü. Arşiv kayıtları bu boşluğu doldurmak için kullanılmadı. Dış eşleme, panelde gerçek bir test kaydı ve karşılaştırılabilir yerel karar sürümü gerektiriyor.
- 29 panel ve eşleme testi geçti. Uzak yazma, iş ön kontrolü, çekim ve harcama yapılmadı.

## M3 · Brioi ve Loopling canlı okuma bağlantıları

- Ayrı HTTPS okuyucusu yalnızca dört sabit GET yoluna izin veriyor. Hesap bilgisi yalnız ilgili sağlayıcının tek yetkili okumasına bağlanabiliyor. Genel fiyat istekleri kimlik bilgisi taşımıyor. Yönlendirme, gövde, yeniden deneme veya üretim aracı yok.
- İki sağlayıcının güncel genel katalogları okundu. Beş saniyelik referanssız 480p pilot için HappyWan başlangıç tarifesi ve Kling 4.5 saniye ile klip tutarları ayrı hesaplandı. Genel fiyat hesaba özel teklif sayılmıyor. Hesap bağlantısı bulunmadığında erişim doğrulanmamış kalıyor.
- 16 yalıtılmış test geçti. Fazla büyük veya çelişkili yanıtlar, yanlış sağlayıcı, yönlendirme ve yetki hatası sınandı. Anahtar oluşturulmadı. Canlı üretim ve harcama yok.

## M3 · Hesap kapsamı ve zaman sınırlı sağlayıcı raporu

- Higgsfield'ın model ve hesap okumalarıyla pilotun metin, süre, kadraj ve çözünürlük koşulları karşılaştırıldı. Brioi ve Loopling genel tarifeleri ayrı okundu. Hesap ayrıntıları ve denetim kayıtları depoya alınmadı.
- Denetleyici yalnız istek üzerine yeniler. Yerel dosyada pilot kimliği ve 15 dakikalık sınırlı sonuç bulunur. Süresi dolan ve çelişkili yanıtlardan erişim veya ücret çıkarılmaz. API kimlik doğrulaması eksikse komut 2 döndürür.
- 25 çevrimdışı denetleyici ve bağlantı testi geçti. Hiçbir denetim üretim izni veya harcama yetkisi vermiyor.

## M3 · Studio ve istemcilerde sağlayıcı kapsamı

- İngilizce ve Türkçe pilot önizlemesi, API, CLI ve MCP aynı yerel denetimi okur. Bölüm açılınca son kayıt gösterilir. On beş dakika sonunda açık ekranda da fiyatlar ve erişim sonuçları kaybolur. Hesap teklifi ve genel tarife ayrı gösterilir.
- Yalıtılmış yerel oturumda üç sağlayıcının özetleri tarayıcıda görüntülendi. HTTP, CLI ve MCP yanıtları Mac'teki daraltılmış raporla aynıydı. Önizleme herhangi bir sağlayıcıyı çağırmadı. Kalıcı Docker hizmeti zaman aşımına uğradı.
- İlk tam turda 798 kural doğrulaması, 287 uygulama, 16 sözleşme, 15 QC, 8 istemci ve 61 sayısal test geçti. Son eklenen olumsuz durumları da içeren 28 hedefli Python ve 8 istemci testi geçti. Geçici kuyrukta üç alma isteği reddedildi. Canlı gönderim yok.

## M1 ve M3 · Aynı pilota bağlı iki salt okunur denetim

- Yetkili MCP istemcisine iki ayrı okuyucu eklendi. Okuma sırası, araç, model ve çalışma kodu sabit. M1 raporunda beklenen yerel kapsam ile gözlenen sonuç ayrıldı. Üç istek özeti taslakla, pilot kimliği sağlayıcı raporuyla eşleşti.
- İki okuyucu bağlı hizmetlerde denendi. Panelin iki durum sorgusu arasında filtreli listede pilot bulunmadı. Dış eşleme açık. Yeni kayıt oluşturulmadı. Ücretli hesapların programatik erişimi ve kesin teklifleri doğrulanmadı. Hesap bakiyeleri, tarayıcı görünümleri ve pilot sonuç dosyaları yalnız yerelde.
- Son tam turda 798 kural doğrulaması, 290 uygulama, 13 istemci, 16 sözleşme, 15 QC ve 61 sayısal test geçti. Arayüz derlemesi ve Compose yapılandırmaları geçti. M1 provasında üç olumlu ve dokuz olumsuz durum beklenen sonucu verdi. Üç kuyruk denemesinde canlı iş alma engellendi. Üretim ve harcama sıfır.

## M0 ve M3 · Docker erişimi ve rapor aktarımı

- Docker Desktop normal yeniden başlatma ile yanıt verdi. Var olan PostgreSQL birimi ve özel yapılandırma korundu. İki hizmet sağlıklı. Yerel proje sorgusu HTTP 200 döndü. Geçiş öncesi yedeğin içindekiler doğrulandı.
- Mac'teki daraltılmış erişim raporunu doğrudan uygulama belleğine aktarmak için tek yönlü komut eklendi. Üç aktarım testi ve iki Compose yapılandırması geçti. Yeni uygulama imajı ile kalıcı çalışma masası doğrulaması sırada.

## M1 · Pilot başvurusu ve çekim kararının ayrılması

- Sabit pilot için tek bir test kaydı açıldı. İlk değerlendirmedeki eksik uygulama kararları ve kaynak konumları ikinci sürümde tamamlandı. Belge sonucu olumlu, açık madde sayısı sıfır. İnsan incelemesi bekleniyor.
- İki bağımsız okumada imzasız belgenin tamamı, istem, sahne, plan, başvuru, baskı, kapsam, makbuz ve filtreli liste eşleşti. Kayıt eşlemesi tamamlandı. Canlı karar hâlâ kapalı. Yerel prova, arşiv ve pilot kararı birbirine taşınmadı.
- 13 hedefli test geçti. Başvuru içerikleri ve sorgu yanıtları depoya alınmadı.

## M3 · Hesaba bağlı tarife ve kalıcı çalışma masası

- Mac Anahtar Zinciri yardımcısı iki sabit salt okunur hesap sorgusuyla çalıştı. Brioi'de erişilen modelin grup tarifesi, Loopling'de hesap kademesi ve 480p model kartı karşılaştırıldı. Hesap tarifesi, genel tarife ve çekim teklifi ayrı tutuldu. Anahtarlar, tutarlar ve kişisel kayıtlar depoya alınmadı.
- Çevrimdışı imaj derlemesi ve sekizinci şema geçişi tamamlandı. İki konteyner sağlıklı. PostgreSQL birimi ve özel salt okunur bağlar korundu. Kalıcı Studio, HTTP, CLI ve MCP aynı zaman sınırlı sonuçları gösterdi.
- Çevrimdışı 798 kural doğrulaması, 308 uygulama, 16 sözleşme, 15 QC, 13 istemci ve 61 sayısal test geçti. 413 testin tamamı başarılı. Üç taslak için canlı alma talebi prova kuyruğunda reddedildi. Üretim, yükleme, harcama ve otomatik ödeme yapılmadı.

## M1 · Studio'da yerel pilot bağlantısı

- [Pilot başvurusu](http://127.0.0.1:8777/#work=demo-D01-S04) artık doğrudan Studio'da açılıyor. Proje listesinden ve örnek çalışma alanından erişilebilir. Başvuruya ait 70 karar ve kaynak yerel v2 belgesiyle tek tek eşleşti. Kapsam dışı 15 kural, açık madde yok. İnsan incelemesi bekleniyor ve çekim izni kapalı.
- [İsteğe bağlı yerel kopya](README.md#studioda-pilot-başvurusunu-açma) uygulamaya salt okunur bağlandı. Kopya yoksa, değişmişse veya çalışma kodu bilinmiyorsa farklı bir kayıt gösterilmez. Mevcut 68 kurallı prova, özel arşiv bağları ve PostgreSQL konteyneri korundu. Uzak panelde değişiklik, üretim ve harcama yapılmadı.
- Docker üzerinde bağlantı yönlendirmesiz HTTP 200 döndürdü. Masaüstü ve mobil görünüm, dil değişimi, arama, yenileme ve ana sayfaya dönüş doğrulandı. Çevrimdışı 798 kural doğrulaması, 312 uygulama, 16 sözleşme, 15 QC, 13 istemci ve 61 sayısal test geçti. TypeScript ve çevrimdışı imaj derlemeleri başarılı.

## M3 · Üç sağlayıcı için yerel pilot oynatma

- [Pilot videoları](http://127.0.0.1:8777/#pilot-videos) beş saniyelik tek planı üç sağlayıcı için ayrı gösterir. İki veya üç yerel videoyu aynı zaman çizgisinde birlikte oynatıp duraklatabilirsiniz. [Arşiv denemeleri](http://127.0.0.1:8777/#archived-takes) geçmiş çekimleri sağlayıcı, yapım ve sahneye göre süzer. İki görünüm de Studio ana sayfasından açılıyor.
- [Yerel kayıt aracı](docs/PILOT.md#bu-macte-mevcut-pilot-dosyasını-ekleme) yalnızca mevcut MP4'ü ve elle seçilen sağlayıcıyı kabul eder. Kopya, doğrulanan başvuru sürümü ve seçilen istek ayarlarıyla eşlenir. Bir dosya iki sağlayıcıya atanamaz. Çakışma, değişmiş belge ve bozuk dosya kontrolleri geçti. Bu kayıt sağlayıcı kökeni, kalite sonucu veya izin kanıtı değildir.
- Docker salt okunur klasörü kullanıyor. Önceki tüm bağlar ve PostgreSQL konteyneri korundu. [API, CLI ve MCP](docs/PROGRAMATIK_ERISIM.md) çalışan hizmette aynı üç boş denemeyi ve kapalı çekim durumunu döndürdü. Gerçek pilot videosu yok. Sağlayıcıya çağrı, üretim veya harcama yapılmadı.
- Çevrimdışı 798 kural doğrulaması, 320 uygulama, 16 sözleşme, 15 QC, 14 istemci ve 61 sayısal test geçti. Toplam 426 test başarılı. Yalıtılmış tarayıcı testinde üç renkli örnek doğru sağlayıcı sütunlarında çözüldü. Birlikte oynatma, duraklatma, dosya değişikliği, mobil görünüm ve başvuru kaybı sınandı. Ağsız Docker örneğinde üç dosya da okundu. Kalıcı arşivde her çalışmanın ilk ve son videosundan kısmi okuma başarılıydı. Özel içerik depoya eklenmedi.

## M3 · Pilot sonuçlarının otomatik eşlenmesi

- [Yerel olay arayüzü](docs/PROGRAMATIK_ERISIM.md#pilot-sonuç-olayları) Higgsfield, Brioi ve Loopling yanıtlarını mevcut PostgreSQL karşılaştırmasıyla eşler. Denemenin istek özeti, model, çalışma, başvuru, plan ve çekim kimliği doğrulanır. İlk kabulden sonra sonuç ile arşiv makbuzu herhangi bir sırayla gelebilir. İkisi de doğrulanınca doğru dosya otomatik bağlanır. Tekrarlar yeni kopya oluşturmaz.
- [Pilot videos](http://127.0.0.1:8777/#pilot-videos) eşleşen istemi gösterir. Bekleyen kayıtlar ile elle eklenmiş olanlar ayırt edilir. Dosya veya kanıt değişirse eski oynatma anahtarı geçersiz kalır. Deneme kayıtları ve arşiv kopyaları kod kökünün dışında tutulur. Ham sağlayıcı yanıtları, hesaplar, iş kimlikleri ve çıktı adresleri istemciye aktarılmaz.
- Geçici PostgreSQL üzerinde bir karşılaştırma ve üç ayrı iş kuruldu. Denemeler gönderime kapalı kaldı. Tarayıcıdaki üç renkli test videosunun çözülen kareleri doğru model ve istemle eşleşti. Sıra değişimi, bağımsız tekrar, çakışma, kesinti ve kurtarma denetlendi. Yanlış hesap, iş, plan kapsamı, model, istem, çıktı adresi ve medya eşleşmeleri reddedildi.
- 336 uygulama, 16 sözleşme, 15 QC, 16 istemci ve 61 sayısal test olmak üzere 444 test ve 798 kural doğrulaması geçti. TypeScript, imaj ve kod denetimleri başarılı. Ağsız Docker denemesinde üç video da salt okunur bağlandı. Geçici çalışma alanında API, CLI ve MCP üç eşleşme için aynı çıktıyı verdi. Kalıcı Studio'da aynı üç alan boş. Veritabanı konteyneri korundu.
- Bu sürüm sabit PILOT480 v2 provasına ve çevrimdışı hesaplara bağlıdır. Harici sonuç toplama, canlı çağrı, üretim, ödeme veya onay yapılmadı. Geçmiş kayıtlar otomatik olarak bu pilota taşınmadı.

## M3 · Tamamlanan işleri okuma

- [Brioi ve Loopling geçmişi](docs/REST_HISTORY.md) için ayrı bir Mac yardımcısı kuruldu. Yalnız kimliği bilinen işlerin durum ve dosya sorguları kullanılabilir. Uygulama anahtarı okuyamaz. Yeni iş, yönlendirme ve üretim çağrısı yok.
- İki Swift derlemesi denetlendi. Dokuz çevrimdışı test geçti. Gerçek bir iş kimliği bulunmadığı için iki hizmette sonuç indirme testi sentetik verilerle sınırlı. Hesap geçmişinin tamamı için bir listeleme ucu doğrulanamadı.
- Higgsfield tam geçmiş okuması ve arşiv eşlemesi tamamlandı. Brioi ve Loopling yalnızca kimliği bilinen işler üzerinden okunur.

## M3 · Mevcut sonuçları arşivleme ve planla eşleme

- [Toplanan videolar](http://127.0.0.1:8777/#collected) sağlayıcı, yapım, durum ve inceleme nedenine göre süzülebilir. [Çelişkili sonuçlar](http://127.0.0.1:8777/#collected/conflicts) için olası planlar gösterilir. Geçmiş sonuçlar pilot denemelerinden ayrıdır. Çekim izni kapalı kaldı.
- Sağlayıcı, iş, model, kaynak özeti, çalışma sürümü ve plan doğrulanır. İstem benzerliğiyle atama yapılmaz. Birden fazla plan, aynı yuvada farklı dosyalar, eksik veya çelişkili kayıtlar otomatik eşlenmez. Mevcut inceleme anahtarları korunur.
- Tamamlanan videolar için bağlı geçmiş son sayfaya kadar okundu. Taslak kopyaları tekrar indirilmedi. Yeni MP4 dosyaları çözümlendi ve yerel arşiv doğrulandı. Proje adları, sayılar, özel eşleme defterleri, hizmet kayıtları ve dosyalar Mac üzerinde kaldı. İki hizmette bilinen iş bulunmadı. Bu hizmetler için tüm geçmişi okuma ve gerçek video indirme doğrulanamadı.
- [Yerel API, CLI ve MCP](docs/PROGRAMATIK_ERISIM.md#toplanan-videolar) aynı raporu verdi. Kalıcı çalışma masasında plan bağlantıları, örnek aralık okumaları ve çelişki ekranı denetlendi. Veritabanı konteyneri ve eski katalog kimlikleri korundu.
- 357 uygulama, 16 sözleşme, 15 QC, 18 istemci ve 61 sayısal test olmak üzere 467 test ve 798 kural doğrulaması geçti. Ağsız Docker imajı, TypeScript ve Chromium denetimleri başarılı. Üç sağlayıcının sentetik videoları farklı renkli karelerle sınandı. Yerel yeniden denetim yeni dosya indirmedi.
- Sağlayıcıda üretim, yükseltme, ödeme, yazma ve gönderim yapılmadı. Daha önce kurulan günlük Higgsfield taslak denetimi ayrı kalır. Yerel yeniden eşleme, yeni taslak makbuzlarını sağlayıcıya bağlanmadan okuyabilir.

## Mimari kararlar

- Pictal tek operasyon platformudur. Masaüstü bağlamı en dar sentetik kapsamla sınırlıdır. Model gerektiren adım istemci yoksa bekler. Ücretli model geçişi kapalıdır. Mevcut izin paneli eşdeğerlik, veri mutabakatı, istemci geçişi ve geri dönüş sınanana kadar korunur. [Geçiş planı](docs/DESKTOP_MVP.md)

- Yapım, bölüm, çalışma, başvuru ve sürüm birlikte doğrulanır. Aynı S04 kodu iki yapımda farklı çalışmalara karşılık gelir. S04 ve S06 birbirinden bağımsızdır. Eski taslağa yazma girişimi HTTP 409 döndürür.
- PostgreSQL tek iş kaynağıdır. Bir iç işin farklı sağlayıcı denemeleri olabilir. Sağlayıcı başına tek etkin iş sınırı bütün işçilere uygulanır. Aynı istek ikinci kayıt oluşturmaz.
- Loopling tekrar anahtarı deneme ve hesap bağlamında sabittir. Brioi zaman aşımında otomatik gönderim yapılmaz. Kimlik veya ücret belirsizken yeniden gönderme ve otomatik rota değişimi kapalıdır. Bilinmeyen maliyet boş kalır.
- QC ayrı çalışır. Bayt sayısı, özet, MP4 biçimi, çözünürlük ve kapsam doğrulanır. Kimliği doğrulanmış bir kaynak bağlantısı olmadan panel için kayıt oluşmaz. Kalite kararı ve teslim ayrıdır.

## Teknik engeller ve sonraki adım

**Masaüstü** · Tek kullanımlık canlı inceleme izni tüketildi. Doğrulanmış öneri yok. Ham yanıt tutulmadığından kesin durma nedeni belirlenemedi. Yeni canlı inceleme için yeniden yönetmen izni gerekir. Video gönderimi ve ücretli API kapalı.

**Üretim döngüsü** · Üç işçi bağlantısı salt okunur doğrulandı. Brioi günlükleri operatör oturumunda erişilebilir. Gerçek ücret satırı yok. Görev kimliği ile kesin ücretin birlikte okunabildiği henüz kanıtlanmadı. Eksik kanıt ayrılan bütçeyi açık bırakır. Kısa Unlimited yanıtında ücret alanları yoksa ek makbuz gerekir. Her işlem öncesinde yeniden fiyat, kapasite, kota, yönetmen kararı ve tek kullanımlık işlem doğrulaması gerekli. Üretim ve harcama kapalı.

Docker ve veritabanı sağlıklı. Çevrimdışı derleme bu makinedeki önbellekle doğrulandı. Yeni bir makinede bağımlılıkların ve temel imajların ayrıca hazırlanması gerekir.

**M1 ve M3** · Pilotun belge eşlemesi tamamlandı. v3 kararı ve çekim izni panelde doğrulandı. Pilot sonuçlarının çevrimdışı eşlemesi tamamlandı. Geçmiş arşiv için salt okunur toplama ve plan eşleme tamamlandı. Bekleyen işler Brioi ve Loopling için gerçek iş kimliğiyle okuma doğrulaması ve çoklu plan seçimlerinin sürümlü kaydıdır. Canlı kullanım için güncel karar, hesap kapsamı, kapasite, işlem tarifesi ve harcama yetkisi ayrı ayrı doğrulanmalı.

## Geliştirme kaydı

Depo sahibinin tercihiyle herkese açıktır. Her anlamlı değişiklikte bu dosyayı ve zaman damgasını güncelleyin. Gönderilecek dosyaları inceleyin, ilgili testleri ve `python3 -B araclar/yayin_kontrolu.py` komutunu çalıştırın. Özel verileri dışarıda tutarak değişikliği bu kayıtla birlikte commit edin ve uzak dala gönderin.
