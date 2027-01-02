# Taslak gönderimi, inceleme ve düzeltme

M3 işçisi Mac'te güvenilen bir süreçten çağrılabilen Python bileşenidir. Varsayılan kurulumda gönderim kapalıdır. Studio sunucusu, tarayıcı, CLI ve MCP okuma araçları işçiyi başlatmaz. İşçi klasör taramaz, arka planda çalışmaz ve ortamdan anahtar almaz. Prova, hiçbir gerçek başvuruya izin eklemez.

## Pilot sınırı

Üç rota da beş saniye, 16:9, 480p ve tek metin girdisi kullanır. Referans yükleme, krediye geçiş, model değişikliği veya kendiliğinden ikinci gönderim yoktur.

| Hedef | Gönderim ve durum | İşlem başına koşul |
| --- | --- | --- |
| Higgsfield Seedance 2.5 | MCP `generate_video` ve bilinen iş için `jobs_wait` | Tam ayarlarla Unlimited kapsamı ve sıfır USD. Kredi ve limit aşımı kapalı |
| Brioi HappyWan | `POST /v1/videos` ve işe özgü GET | T02 için güncel Budget tahmini, doğrulanmış tek grup ve ayrılmış tam kota. Diğer yollarda kesin fiyat gerekir. Video yalnızca aynı işin Brioi içerik yolundan alınır |
| Loopling Kling 4.5 · pilot | MCP `clip_models`, `clip_quote`, tek `clip_make`, bilinen iş için `clip_get` | Özel pilot anahtarı, süreli kesin tutar ve bağımsız yönetmen kararı |
| Loopling Kling 4.5 · ayrı REST rotası | `POST /v1/video/generations` ve işe özgü GET | Hesaba bağlı kesin fiyat ve yeterli limit. Deneme kimliği aynı anahtar kapsamında Idempotency-Key olarak ayrılır |

## v3 gönderim koşulları

[İşçi kapsamı](../backend/pilot_scope.py) üçüncü başvurunun tek planını ve 70 etkin kural kimliğini doğrular. Önceki v2 arşivinin, yerel 68 kurallı provanın ve bu başvuruya esas olan yaratıcı karar ile bütçe kayıtlarının kimlikleri korunur. Bir çalışma sürümünü yalnızca yeniden adlandırmak geçerli bir başvuru oluşturmaz.

1. T01 yalnız Unlimited, T02 yalnız bütçesi sınırlı HappyWan Budget anahtarı, T03 yalnız özel Kling MCP anahtarı kullanır. Özgün istem, plan, çekim sırası ve taşıma türü sabittir. Her çekim için en fazla bir istek vardır. Başarısız ya da iade edilmiş çekim de bu hakkı tüketir. Aynı istekle devam edilirse sonuç sorgulanır.
2. İşçi yeni istekte önce etkin yerel başvuruyu, yönlendirmeyi, özel v3 dosyasını, makbuzu ve eşlemeyi doğrular. Bu belgeler ilk başvurunun kimliğini gösterir. Güncel çekim iznini her defasında panelden okumak gerekir. Sıfır veya prova dönem kodu kabul edilmez. Geçerli panel kararı yoksa fiyat, anahtar ve yönetmen çağrılarından önce durur.
3. Panelin aynı çalışma için bildirdiği izin kimliği ve planlar fiyat kontrolünden işleme kadar korunur. Güncel fiyat ve yönetmen kararı sonrasında tam işlem özetiyle bir ön kontrol yapılır. Öncesinde ve sonrasında izin tekrar karşılaştırılır. Bağlantı kurulduktan sonra da yerel dosya, kapsam, kota ve izin doğrulanır. Değişiklikte gönderim durur. Kaydedilmiş bir deneme belirsizse otomatik tekrar yapılmaz.
4. Özel anahtarlar ve basılı kontrol listeleri işçi yetkisi vermez. Geçici PostgreSQL kümesindeki v3 uygulaması, sahte onaylar ve sentetik dosyalar yalnız çevrimdışı test içindir. Kalıcı başvuruyu güncellemek için doğrulanmış güncel kayıt ve gerçek dönem kodu gerekir.

## Güvenilen süreçte pilot işçisi

[Mac süreci](../araclar/pilot_host.py) üç ayrı aşama sunar. Kurucu ağ, veritabanı veya anahtar zinciri okuması yapmaz. Sunucu, komut satırı ve tarayıcı üzerinden gönderim açılamaz. Sürece önbelleksiz panel istemcisi, tek hesaba bağlı ve yeniden denemeyen Higgsfield istemcisi, her ücretli rota için ayrı ve sabit anahtar okuyucusu, Budget fiyat gözlemi, yönetmen kararı ve kesin hesap hareketi ayrı ayrı sağlanır. Bu bağımlılıkların herhangi biri eksikse süreç kurulmaz.

1. `bind()` yalnız doğrulanmış panel izninden sonra çalışmayı yeni sürüme bağlar. İzin kimliği veya sahte dönem üretmez.
2. `prepare(provider, request_id=...)` ayrı bir canlı okumayı yerel etkin sürüm ve dönemle karşılaştırır. Sağlayıcıdan çekim kodunu seçer. İstem, model ve yönlendirme sabittir. İstek kimlikleri birbirinden farklı olmalıdır. Bu aşama sağlayıcıya iş göndermez.
3. `step(request)` yalnız güvenilen süreçte açıkça çağrılabilir. İnsan kararı her güncel teklife ve tek isteğe aittir. Panel denetimi karardan sonra gelmelidir. Yeni deneme başlatmak için kayıtlı fiyat veya yönetmen raporu kullanılamaz. Aynı istek için belirsizlik varsa sadece takip ve mutabakat yapılır.

[Higgsfield bağlantısı](../araclar/pilot_higgsfield.py) model ve hesap kapsamını iki kez denetler. Kesirli kredi dahil sıfır maliyet, tam ayarlar ve tek kullanımlık teklif gerekir. Teklif için yerel geçerlilik süresi en çok bir dakikadır. Üretim isteği yalnız bu teklifin referansını taşır. Kuyruk hem özgün ayarların hem gönderilecek kesin gövdenin özetini doğrular. İşçi teklif kimliğini diske yazmaz. T01 için sıfır üzerindeki yönetmen tavanı da reddedilir.

[Ücretli bağlantılar](../araclar/pilot_paid.py) anahtarları ilk okumada sabitler. Brioi fiyat kanıtı o anda istenen denetim koduyla ve aynı anahtarla eşleşmelidir. Loopling yalnızca ayrılmış MCP rotasını kullanır. Genel REST yolu kullanılamaz. Devam eden bir kontrolde hesap veya anahtar değişirse işlem durur.

## Limitli Loopling MCP gönderimi

`ledger.prepare(..., account="loopling-pilot", loopling_mcp=True)` yalnız özgün pilot planını ve onaylı sentetik metni kabul eder. Özel anahtar takma adı başka plana veya REST'e taşınamaz. [İşçi](../araclar/submission_worker.py) için güvenilen Mac süreci `loopling=LooplingWire(key)` bağımlılığını sağlamalıdır. `key` yalnız o takma ada ayrılmış limitli anahtarı döndürür. İstemci anahtar değişirse durur. Canlı anahtar bağlantısı varsayılan olarak kapalıdır.

1. [Teklif](../araclar/loopling_dispatch.py) klip ayarları, zorunlu ses, tutar, kullanılabilirlik ve süreyi doğrular. Kod yalnız bellekte kalır. Yönetmen kararı bu teklife, panel işlemi kod dahil gönderilecek tüm argümanların özetine bağlanır. Rapor, tahmin veya Playground sonucu kullanılamaz.
2. İki ücretli sağlayıcıda ayrı ayrı, aynı yapım, iş ve plan için gerçekleşen harcamalar ile sonuçlanmamış tutarlar toplanır. Hesap, çekim, deneme veya taşıma değişimi toplamı sıfırlamaz. PostgreSQL kilidi altında hem ilk kayıtta hem bağlantı kurulduktan sonra özel yönetmen belgesindeki tavan denetlenir. Eksik tavan, aşım ve yinelenen teklif reddedilir. Belge yalnızca sınırı düşürebilir. Çekime yetki vermez.
3. [MCP taşıması](../araclar/loopling_wire.py) tek HTTPS isteği kullanır. Yanıt belirsizse yeni çekim açılmaz. REST'e otomatik geçiş yoktur. [İş sonucu](../araclar/loopling_result.py) bilinen kimlikle eşleşmelidir. Kesinleşen ücret kaydedilir. İndirme kesilirse aynı işin görüntüsü aranır. Doğrulanmış yerel dosya olmadan inceleme başlamaz. Düzeltme önerisi ikinci bir MCP çekimine çevrilmez.

## Brioi için kota önerisi

Varsayılan Brioi rotası bağlayıcı teklif ister. Yalnız T02 için [kota denetimi](../araclar/brioi_budget.py) ayrı bir yoldur. Canlı bağlantı kapalıdır. İşçi hem ilk denetimde hem bağlantı kurulduğunda [pilota özgü fiyat kararını](PILOT.md#pilota-özel-değişken-fiyat-kararı) yeniden okur. Eksik ya da değişmiş kararla gönderim yapmaz. Bu belge tek başına iş açamaz ve para ayıramaz.

- Yalnız özgün metin, pilot eşlemesi, v3 kapsamı, T02 ve özel `brioi-budget-pilot` takma adı kabul edilir. Güvenilen Mac bileşeni anahtarı bellekte doğrulamalıdır. Anahtarın SHA-256 değeri istek kimliğinin hesabına girer. Kuyruğa ayrıca yazılmaz. Gönderim, sorgulama ve medya indirme aynı anahtarı gerektirir.
- `budget_check(request, challenge)` her okumada aynı anahtar ve istek için yeni bir `Observation` döndürmelidir. Tek grup HappyWan Budget, yönlendirme özel, kalan kota tam ve aşım yürütme öncesi engellenmiş olmalıdır. Saniye fiyatı ile grup katsayısının çarpımı bağımsız klip tahminini doğrulamalıdır. İkinci okuma bağlantı kurulduğunda yapılır. Tarife, kota, anahtar veya süre değişirse gönderim durur.
- `BudgetHold` tahmini ayrıca tutar. Kuyrukta tavanın tamamı ayrılır. Sağlayıcıya para aktarılmaz. Fiyat politikası önceden kaydedilse bile yönetmen bu işin güncel tahmini ile tavanını ayrıca onaylamalıdır. Sıradan bir `Grant` veya kayıtlı fiyat özeti `BudgetGrant` yerine geçmez. Normal teklif yolunda da bu özel karar kabul edilmez. Panel kararı ve işlem ön kontrolü aynen korunur.
- Tahmin ile tavan arasındaki doğrulanmış tutar kayda geçebilir. Tavan aşılırsa işlem mutabakat bekler. Kayıp yanıt, iade ve sıfır tutarlı başarısızlık yeni bir denemeye izin vermez. Düzeltme yalnız öneridir. Desteklenen bir iş için çelişkili grup veya geçiş bilgisi gelirse inceleme durur.
- [Birleşik prova](../araclar/test_take_brioi_budget.py) ağ bağlantılarını engeller. Aynı geçici PostgreSQL üzerinde T01 için Unlimited, T02 için kota ve T03 için özel MCP teklifi kullanır. Üç ayrı yerel test görüntüsünün kaynak özeti, maliyet kaydı ve inceleme sonucu karşılaştırılır. Gerçek sağlayıcı koşullarını, fiyatlarını veya görüntü kalitesini doğrulamaz.

## İşlem sırasında anahtar denetimi

Ücretli pilot için [yerel bütçe kararı](PILOT.md#pilot-bütçe-değişikliği) gerekir. [Canlı kota doğrulaması](PILOT.md#canlı-kota-doğrulaması) ile özel raporda görülen sonuç, işçi için yetki veya yeniden kullanılabilir kota kanıtı oluşturmaz. İşçi iki ayrı okuma yapar. İlkini yönetmen kararı alınmadan önce, ikincisini gönderim bağlantısı kurulduğunda yapar. İkinci okumadan sonra tavanı, teklifi ve yönetmen kararının süresini yeniden doğrular.

- T02 için Brioi anahtarı istek özetine bağlıdır. Gerçek kota, operatörün rota ve fiyat denetiminden bağımsız okunur. Tek bir birim kullanılmışsa bile gönderim durur.
- T03 için Loopling anahtarı, hesap kimliği ve anahtar kimliği iki okumada da aynı olmalıdır. Aktif bloke, geçmiş kullanım, eksik bakiye veya farklı tavan gönderimi durdurur.
- Bağlantı sonrasında doğrulama yapılamazsa iş mutabakata ayrılır. Otomatik tekrar yapılmaz. Hesap ve anahtar bilgileri kayda geçmez.

## Bir isteğin yaşam döngüsü

1. [Kuyruk](../backend/submission_queue.py) içindeki `prepare` mevcut kapsamdan işi bulur veya açar. Aynı isteği kurtarmak için çağıran süreç özgün kapsamı, istemi, istek UUID'sini ve varsa üst denemeyi özel kayıtlarında tutar. Talep özeti işe, denemeye, sürümlere, hesaba, rotaya ve gövdeye bağlıdır. İş oluşturmak gönderime izin vermez.
2. [İşçi](../araclar/submission_worker.py) içindeki `step`, yeni bir istekte güncel fiyat ve yönetmen kararını ister. Karar kimliği tek kullanımlıktır. Fiyat, üst sınır ve kararın geçerlilik süresi ayrı denetlenir. Sıfır maliyetli işlem de yönetmen kararı gerektirir. Başka bir isteğin kararı taşınamaz.
3. Kuyruk, `010_submission_worker.sql` ile aynı PostgreSQL kayıtlarına gönderim bilgilerini ekler. Önceki provalar gerçek işe dönüştürülmez. İşçi etkin başvuruyu ve yerel eşlemeyi doğrular. [Pre-production Review](../araclar/submission_gate.py) için güncel durum, tam gövdenin SHA-256 özeti ve yeni ön kontrol kimliğiyle işlem izni, ardından tekrar güncel durum gerekir. Kural sayıları, sürüm, karar, plan veya işlem uyuşmazsa kayıt geri alınır.
4. İşçi, denemeyi gönderimden önce kalıcılaştırır. [Taşıma katmanı](../araclar/submission_transport.py) gönderimden hemen önce kaydı, kapsamı, çakışmaları ve süreleri tekrar denetletir. Bir sağlayıcı için aynı anda yalnız tek iş açılabilir. Yanıt kaybolursa aynı işlem yeniden gönderilmez.
5. Mevcut istekte `step` yalnızca takibe ve yerel incelemeye devam eder. Sadece durum takibi için `advance` kullanılır. Tamamlanan videonun tamamı çözülür. Boyutu, kare sayısı, çözünürlüğü, süresi ve özeti doğrulanır. Geçici bağlantı kaybolmadan yerel arşive alınabilir. Başarısız işler dahil gerçekleşen tutar doğrulanana kadar kapasite dolu kalır.
6. [İnceleme](../araclar/submission_review.py) dosyanın özetini tekrar denetler. Pilotun sabit kamera ölçümü kayma bulduğunda özgün isteme düzeltme önerisi ekler. Belirli kadrajlarda yaklaşma veya ağız ve bakış zamanlaması için ayrıca ölçüm alanı verilebilir. Belirsiz sonuç, yinelenen medya ve düzelmeyen aynı kusur insan incelemesine döner. Ölçüm, kimlik, nesne teması, oyunculuk, ses ve kurgu gibi diğer gereksinimler için onay vermez.
7. `correction` yalnızca `revise` bulgusunda, aynı sağlayıcı ve planda yeni bir çekim isteği hazırlar. Düzeltme metni üst denemenin önerisiyle birebir eşleşmelidir. Gönderim için yeni teklif, ayrı yönetmen kararı ve yeni ön kontrol gerekir. Her sonuçta `allowed=false` ve `requires_director=true` kalır. Nihai seçim, yayın ve teslim yönetmene aittir.

### Takip ve kurtarma

| İşlem sonucu | Sonraki adım |
| --- | --- |
| `poll` | Yalnızca kayıtlı hesap ve iş kimliğiyle durum oku |
| `reconcile` | Bilinen kimliği sorgula veya nihai tutarı doğrula. Kimlik yoksa `reconcile` bağımsız hesap kaydından gelen, denemeye ve istek özetine bağlı `JobReceipt` ile tek işi sorgular. Kanıt yoksa dur. Zaman ve istem benzerliği yeterli değildir |
| `reconcile_media` | Aynı işin çıktı bağlantısını ve baytlarını yeniden denetle. Yeni iş oluşturma |
| `stop` | Başarısız iş ve tutar kesinleşti |
| `inspect` | Belirsizliği veya tekrarlanan kaynağı yönetmene göster |
| `revise` | Öneriyi ve önceki çekimi birlikte incele |
| `director` | Ölçülen kusur görülmedi. Tam videoyu ve manuel kontrol listesini yönetmene sun |

Medya proje kökünde `media/<sha256>/source.mp4` altında kalır. Girdi metni, imzalı bağlantı, hesap anahtarı ve ham yanıtlar gönderim kayıtlarına yazılmaz. Sonuç makbuzu yerel işe, sağlayıcı işine, kaynak baytlarına ve inceleme özetine bağlıdır. Düzeltme metni ve ölçüm raporu yalnız güvenilen çağırana döner.

## Kalıcı kuyruk ve çekim izni

`docker compose exec -T app python -B -m backend.pilot_readiness` komutu tek bir salt okunur işlemde yerel şemayı, eşlemeyi, önceki denemeleri ve sağlayıcı yuvalarını denetler. Komutun başarıyla bitmesi yalnızca gözlemi doğrular. Etkin başvuruyu, görevleri ve izinleri değiştirmez. Dönem kimliği ancak bağımsız panel kanıtıyla karşılaştırılır.

- Çalışan Studio'da 010 geçişi öncesinde özel yedek alındı. Yedek geçici bir veritabanına geri yüklendi ve geçiş orada denendi. Uygulama güncellemesi sonrasında geçiş özetleri, kısıtlar ve kayıt sayıları doğrulandı. Önceki başvuru korunur.
- Güvenilen süreç `pilot_binding.bind(lambda: pilot_release.current_release(call))` ile aynı v3 belgesinin güncel kararını iki kez doğrular. Her okuma aynı çalışmanın iki durum yanıtını ve aradaki başvuru listesini karşılaştırır. Yalnız etkin, tam eşleşen ve değişmemiş izinle yeni yerel sürüm eklenebilir. Eski kayıtlar değiştirilmez. Bu bağlama çekim emri oluşturmaz.
- Karar yoksa, kapsam değişirse veya kuyrukta çakışma oluşursa etkin sürüm korunur. Çekim izni veritabanına kaydedilmez. Başarılı eşlemeden sonra bile işçi aynı izni ve tam işlemi yeniden denetler.

## İşçi bağlantıları ve kesin hesap

`PilotHost.mac` Mac'te çalışan işçiyi sabit hesaplara ve tek işlem için sağlanan istemcilere bağlar. Etkin sürüm veritabanından, izin ise yeniden panelden okunur. Güvenilen ana süreç panel ve Higgsfield araçlarını doğrudan çağırır. Anahtar Zinciri etkileşimi varsayılan olarak kapalıdır. Etkileşim açıkça istenirse macOS izin isteyebilir. Parolayı veya anahtarı başka bir araca vermeyin.

- `python -B -m araclar.pilot_connections --stdio higgsfield` yerel kaydı güncel izinle karşılaştırır. Model, kapasite ve maliyet araçlarından başka bir Higgsfield çağrısı yapamaz. Aynı arayüzde `brioi` ve `loopling` seçenekleri ayrılmış anahtarları kullanır. Bu okuma için geçici bir istek kimliği oluşturulur. Kuyruk kaydı açılmaz. Teklif sonraki bir gönderime taşınamaz.
- `PilotHost.reconcile(request)` yalnız mevcut işte takip ve mutabakat yapar. Eksik kayıt yeni gönderim başlatmaz. `PilotBilling` kesin tutarı aynı istek, hesap, sağlayıcı işi, model ve bitiş durumuyla karşılaştırır. Çelişki veya eksik kanıtta ayrılan tutar açık kalır. Yeni deneme ve otomatik ücretli düzeltme yoktur.
- Higgsfield için Unlimited ve açık sıfır kredi kanıtı gerekir. Kısa durum yanıtında ödeme alanları olmayabilir. Bu durumda yalnız aynı işe ait bağımsız ve doğrulanmış son hesap kaydı kullanılabilir. Loopling için terminal yanıtı ayrı bir `clip_get` okumasıyla denetlenir. Bekleyen bloke veya tavan aşımı mutabakatı durdurur.
- Brioi için [görev ve ücret eşleştirmesi](#brioi-için-görev-ve-ücret-eşleştirmesi) gerekir. Kaynak olmadan Mac işçisi yönetmen kararı istemez.

## Brioi için görev ve ücret eşleştirmesi

[Brioi MCP açıklaması](https://github.com/brioi-ai/brioi-mcp/blob/178051a51e3528530ab04337f5ae0faf0602ce95/README.md) kesin hesap için işlem geçmişine yönlendirir. İşçi, [görev](https://vip.brioi.com/usage-logs/task) ve [kullanım](https://vip.brioi.com/usage-logs/common) kayıtlarını güvenilen bir operatörün açık oturumuyla inceler. Sağlayıcıya ait belgelenmemiş yolları çağırmaz. İş durumu, fiyat tahmini ve anahtar bakiyesi tek başına fatura oluşturamaz.

- Mac sürecine `PilotHost.mac(..., brioi_console=BrioiConsole.pipe(source, sink))` verilir. İki ikili akış yalnızca aynı makinedeki güvenilen okuyucuyla iletişim içindir. Tarayıcı formu, kaydedilmiş rapor veya açık ağ girişi bağlanmaz. Doğrulanmış özel okuyucu kullanan eski `brioi_read` arabirimi korunur. İkisi aynı anda kullanılamaz.
- [Yerel iletişim biçimi](../araclar/brioi_console.py) her iletide tek JSON satırı kullanır. Güvenilen işlem yalnız özel dosya tanıtıcıları üzerinden konuşur. Her yanıt için en fazla 25 saniye ve 8192 bayt kabul edilir. Eksik satırda süre yeniden başlamaz. `access` işlemi, yönetmen kararından önce iki görünümün okunabildiğini ve oturumun ayrılmış anahtarla ilişkisini denetler. Bu kontrol ilerideki faturanın eksiksiz olacağını kanıtlamaz. `lookup` yalnızca kuyruğa bağlı görev kimliğini ekler. İstem, medya, anahtar, hesap bakiyesi veya oturum bilgisi kanala girmez.
- Operatör her isteği anlık olarak ilgili görünümde doğrular. Görevde tam kimliği, kullanımda tekil anahtar adıyla tam eşlemeyi kullanır. Zaman aralığı ve bütün sayfalar incelenir. İki kaydın ayrıntılarında da aynı görev kimliği açıkça okunmalıdır. Sorgu parametresini sonuca kopyalamak veya zamandan kimlik çıkarmak yasaktır. Bağlantı, model, grup, durum, kesin tutar ya da düzeltme bilgisi doğrulanamıyorsa okuyucu olumlu yanıt vermez. Yerel alanlar sağlayıcı yanıt şeması değildir.
- [Makbuz denetimi](../araclar/brioi_receipt.py) her kaynak için yalnızca tek, eksiksiz ve yeni sonuç kabul eder. İşçi aynı anahtarla görev durumunu tekrar okur. Ayrılmış anahtarın toplamı, kullanımı ve kalanı kayıtlı tavan ve kesin tutarla tam birim düzeyinde eşleşmelidir. Önceden ayrılmış tutar geçerlidir. Güncel tahminle değiştirilmez.
- Eksik kanıt, bir birim fark, iade, bloke, önbellek veya birden fazla kayıt mutabakatı açık bırakır. Kanıt tamamlanınca `host.reconcile(request)` yalnız mevcut işi tekrar inceler. Sonraki inceleme yeni üretim, yeniden gönderim veya harcama izni vermez.
- [Sentetik üçlü test](../araclar/test_take_brioi_budget.py) önce eksik belgeyi, sonra bir birim farkı ve sonunda tahminden farklı geçerli faturayı sınar. [Kanal testleri](../araclar/test_take_brioi_console.py) eski, çelişkili ve eksik yanıtları kapsar. Canlı oturumda iki görünüm okunabildi. Henüz sağlayıcıdan gerçek bir ücret satırı olmadığı için görev kimliği ile son ücretin hangi alanlarda birlikte yer aldığı doğrulanamadı.

## Canlı bağlantı için açık kalan işler

- Paneldeki etkin iznin ve durum şemasının eşleşmesi doğrulandı. Gerçek işlem öncesi tek kullanımlık yanıt ve sağlayıcı gönderimleri ancak yönetmenin açık işlem yetkisiyle sınanabilir.
- Ayrılmış anahtarla kota ve fiyat okuması, işçi sürecinin söz konusu anahtara erişiminden bağımsızdır. Her ikisi de güncel olmalıdır.
- İlk gerçek işe kadar sağlayıcıların kesin tutar alanları doğrulanamaz. Brioi hesap günlüklerinde henüz bir görev ve ücret çifti yok. Okuyucu sözleşmesi yerel ve sentetik verilerle sınandı. Tutarı veya kimliği eksik kayıtlara dayalı otomatik kapatma yapılmaz.

## Çevrimdışı kabul

Geliştirme kökünde kurulu PostgreSQL, FFmpeg, FFprobe ve aynı Python sürümüne ait yerel NumPy ortamı gerekir. Aşağıdaki komutlar yalnız geçici kümeler ve sentetik videolar kullanır.

```bash
.venv/bin/python -B -m backend.local test backend.tests.test_submission_queue
py_version=$(.venv/bin/python -B -c 'import sys; print("python%d.%d" % sys.version_info[:2])')
PYTHONPATH="$PWD:$PWD/../film-agency-qc/.venv/lib/$py_version/site-packages" \
  .venv/bin/python -B -m unittest -v araclar/test_take_submission_*.py araclar/test_take_loopling_*.py araclar/test_take_brioi_budget.py araclar/test_take_pilot_revision.py
```

[Üç sağlayıcılı v3 pilot testi](../araclar/test_take_brioi_budget.py) yerel v2 kaydını korur ve üçüncü başvuruyu yalıtılmış kümede oluşturur. Her sağlayıcı için 120 karelik farklı bir dosyanın arşiv makbuzunu ve inceleme kararını sınar. Düzeltme önerisi yeni çekim başlatamaz.

[Başka bir plan üzerindeki tam döngü testi](../araclar/test_take_submission_loop.py) gerçek soket açmayı engeller. Sahte panel ve sağlayıcı yanıtları, geçici PostgreSQL, gerçek MP4 dosyaları ve piksel ölçümleri kullanır. Her rotada ilk görüntüde kamera kayar. Yönetmen kararının yokluğu ve önceki kararın yeniden kullanımı reddedilir. Yeni sentetik kararla ayrı dosya incelenir. Üç ikinci çekim de yönetmen aşamasında durur. Aynı dosyanın başka sağlayıcı veya düzeltilmiş çekim gibi sunulması ayrı bir negatif kontroldür.

## Studio veritabanına yerel erişim

Mac işçisi yalnız `with pilot_socket.studio():` kapsamında Studio'nun var olan Compose soketine erişir. Docker Desktop bağlamı, uygulama kimliği, çalışır durumu ve proje dizini doğrulanır. Kısa ömürlü Unix soketi yalnız aynı süreçten bağlantı kabul eder. TCP bağlantısı açılmaz, PostgreSQL ayarları değişmez. Ortam değişkenleri ve sağlayıcı anahtarları kapsayıcıya iletilmez.

Yerel yedekten sonra güvenilen istemci `python -B -m araclar.pilot_activate --stdio` komutunun üç tur salt okunur panel sorusunu yanıtlar. İşlem içinde iki bağımsız karşılaştırma yapılır. İşlem tamamlanınca üçüncü okuma ile kalıcı sürüm ve dönem tekrar karşılaştırılır. Son adımın doğrulanamaması önceki işlemi geri almaz. Durum yeniden okunmalıdır. Aynı eşleşme yeni sürüm oluşturmaz. Komut hiçbir iş, teklif, harcama yetkisi veya çekim başlatmaz.

## Studio'da yerel pilot durumu

Yerel pilot ekranındaki v3 özeti `GET /api/pilot/worker` ile veritabanından okunur. Her sağlayıcı için iş kaydı, mutabakat gereksinimi veya tamamlanan hesap gösterilir. Deneme kaydı yoksa gönderim görünmez. Geçerli sürümle eşleşmeyen veya çelişkili veri durumunda özet gösterilmez. Sunucu kimlik, bakiye, özel kayıt ve fiyat döndürmez. Bu ekran yerel eşleme anını anlatır. Canlı izin, her işlemden önce yeniden denetlenir. Altında önceki v2 belgesi arşiv olarak durur.
