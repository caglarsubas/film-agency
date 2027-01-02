# Pictal Studio · Yerel API, CLI ve MCP

Üç arayüz aynı FastAPI hizmetini ve PostgreSQL kayıtlarını kullanır. Üretim, ödeme ve yayın açılmaz. CLI ve MCP yalnız 127.0.0.1 adresine bağlanır. Standart port 8777’dir. Başka bir yerel port için istemci sürecine `PICTAL_PORT` verin. İstemciler oturum kimliğini kendileri oluşturur.

## ChatGPT Desktop ve Mac Codex

[Kurulum, veri sınırı, prova ve geçiş planı](DESKTOP_MVP.md). `node clients/mcp.mjs --desktop` yalnız sentetik güncel planı açar. CLI ile aynı görünüm `node clients/pictal.mjs desktop-context` komutundadır. Bağlantı yerel olsa da model yanıtları buluta taşıyabilir. Aşağıdaki genel profil özel arşivi okuyabildiği için masaüstü yapılandırmasında kullanılmaz.

## Studio içinde ChatGPT incelemesi

[Mac işçisi ve veri sınırı](CHATGPT_PLAN.md#studio-içinde-inceleme). `GET /api/v1/desktop/review` başlığında UUID olarak `X-Session-Id` kullanılır. Kapsam yalnız sentetik pilotun güncel sürümüdür. Sorgu parametresi kabul edilmez. `mode=offline` yerel hazırlığı, `unavailable` eksik katalog veya kapalı bağlantıyı gösterir.

Aynı adrese aynı başlıkla `POST` için yeni bir UUIDv4 `request_id`, okunan `context_id`, `revision`, `catalog_checked_at`, `base_version` olarak `proposal_version`, `model` olarak listedeki `slug` ve `focus` olarak `framing`, `continuity` veya `motion` gerekir. `POST /api/v1/desktop/review/cancel` yalnız `request_id` alır. `POST /api/v1/desktop/review/simulate` aynı gövdeyle sadece odak için sabit bir örnek üretir. İstek kimliği tek kullanımlıktır. Simülasyondan sonra aynı istekle modele gidilemez. Yanıt kaybolursa önce güncel durumu okuyun. `latest.source` alanı `simulation` veya `subscription` olabilir. `pending` insan kararı bekler. Son abonelik incelemesini `node clients/chatgpt-review.mjs --verify-subscription <istek-kimliği>` komutuyla [salt okunur doğrulayın](CHATGPT_PLAN.md#inceleme-sonucunu-doğrulama). Hazırlık uçları canlı çağrı yapamaz. Modeli çalıştırma yetkisi MCP’ye verilmez.

## İlk okuma

Depo kökünde Node.js 20 veya üstüyle çalıştırın. Düzeltme komutları ve MCP için `clients` paketindeki bağımlılıklar gerekir. Varsayılan çıktı JSON’dur.

```bash
node clients/pictal.mjs productions
node clients/pictal.mjs shot-checks --table
node clients/pictal.mjs shot-checks --project demo --work scene --clip cut
node clients/pictal.mjs rules --id 1.9
node clients/pictal.mjs routes
node clients/pictal.mjs routes --view draft
node clients/pictal.mjs routes --view access
node clients/pictal.mjs routes --view preparation
node clients/pictal.mjs pilot-videos
node clients/pictal.mjs pilot-rehearsal
node clients/pictal.mjs collected
node clients/pictal.mjs takes --project demo --work scene --provider brioi --limit 10
node clients/pictal.mjs comparisons --project demo --work scene
```

Örnekteki `demo`, `scene` ve `cut` kurgusaldır. İlk komutun döndürdüğü yapım, çalışma ve kurgu kimliklerini kullanın. Kurgunun güncel `review_key` değerini alıp tam aralıkları okuyun.

```bash
node clients/pictal.mjs shot-detail --project demo --work scene --clip cut --review-key "$REVIEW_KEY"
```

Çıktılar özel yapım başlıkları ve kimlikler içerebilir. Bu Mac’te ve depo dışında tutun. Eksik veya hatalı girdi çıkış kodu 2, hizmet, sürüm ve erişim hatası 1 döndürür. Hata kodu standart hata akışına yazılır. Zaman aşımından sonra önce geçmişi kontrol edin. Yeniden denemede aynı istek kimliğini ve içeriği kullanın.

## Üç sağlayıcı için sentetik önizleme

| İstemci | Salt okunur çağrı |
| --- | --- |
| HTTP | Geçerli oturum başlığıyla `GET /api/routes?view=draft` |
| CLI | `node clients/pictal.mjs routes --view draft` |
| MCP | `pictal_routes` ve `{"view":"draft"}` |

[İlk pilotun](PILOT.md) üç istek gövdesi, özetleri ve canlı üretim engelleri birlikte döner. Kimlik alanı `pilot_id` aynı sentetik ayarlar için kararlıdır. Sağlayıcı işi açılmaz. `view=pilot` beş adayın yapılandırma durumunu, parametresiz çağrı yerel kataloğu verir. Taslak görünümüne proje, metin, yetki veya canlı seçenek eklenemez.

## Toplanan videolar

[Geçmiş sonuçlar ve eşleme](SONUC_TOPLAMA.md) için `GET /api/collected`, `node clients/pictal.mjs collected` veya `pictal_collected` ve `{}` kullanılır. Tümü salt okunur. Sağlayıcıya gitmez ve özel dosya konumlarını, kimlikleri, URL’leri veya istemleri döndürmez. Her istek `allowed=false` ile yanıtlanır. İlk taramadan önce `checked_at=0` gelir.

- `providers` son taramanın kapsamını ve görülen, arşivlenen, alınamayan video sayılarını gösterir. `known_only` yalnızca defterdeki işlere aittir.
- `items` içinde `linked` doğrulanmış ilişkiyi, `review` inceleme gereksinimini belirtir. `candidates` olası planları taşır. Bağlantı türünü `reason` gösterir. Hiçbir ilişki çekim onayı vermez.
- `shared`, `edit_source` ve `alternate` için güncel çalışma kapsamındaki tüm kodlar `plans` dizisindedir. Çoklu kaynağa tekil plan veya deneme numarası verilmez.
- `historical` için `window` eski kurgunun kodunu, kare hızını ve `[start, stop)` aralığını verir. `rehearsal` ve `voice_test` için özgün kodlar yalnız `archive_plans` içindedir. Bu üç türde güncel çalışma, plan ve deneme boş kalır.
- `archive_record` doğrulanmış katalog dışı planı `archive_scope` ve `archive_plans` ile verir. `project`, `work`, `clip`, `plan` ve `take` boştur. `archive_scope` ayrıca eski prova ve ses testlerinde aynı numarayı taşıyan sürümleri ayırabilir. Güncel çekimleri sayarken yalnızca `linked` durumuna bakmayın, çalışma bilgisini de denetleyin.
- İsteğe bağlı `match_note` yalnızca [tanımlı inceleme kodlarından](SONUC_TOPLAMA.md#inceleme-notları) birini alır. Serbest metin ve özel kanıt dosyaları rapora aktarılmaz. Durumu belirlemek için `status` alanını kullanın. Not hem eşlenen hem de incelemede kalan bir kayıtta görülebilir.
- `GET /api/collected/clips/{id}/guide` doğrulanmış geçmiş kurgu dosyasını yerel olarak oynatır. İstemci başlangıç ve bitiş saniyelerini kare numaralarını `fps` değerine bölerek bulur.
- `GET /api/collected/clips/{id}` yerel oynatma için rapordaki görüntüleme kimliğini alır. Tek aralık ve HEAD desteklenir. İçerik özeti sunucuda doğrulanır.

## Kayıtlı planın üç metin isteği

`GET /api/v1/comparisons?project=demo&work=scene`, `node clients/pictal.mjs comparisons --project demo --work scene` ve `pictal_comparisons` içindeki `text_draft` alanı yalnız doğrulanabilen [üçlü ayar](PILOT.md#kendi-planınız-için-taslak-isteklerini-kontrol-etme) sürümlerinde bulunur. Üç sağlayıcı için model, işlem, istek özeti ve özel istem kullanılıp kullanılmadığı görülebilir. İstemler, gövdeler, notlar ve dosya yolları bu yanıtta yer almaz. Alan yoksa bu sürüm için doğrulanmış bir üçlü önizleme yoktur. Hiçbir sürüm gönderim yetkisi vermez.

Yerel Studio arayüzü, seçilen sürümün tam gövdelerini `GET /api/comparisons/{project}/{work}/{request_id}/draft` ile oturum başlığı kullanarak okur. Ek girdi kabul edilmez. Başka projedeki veya çalışmadaki sürümler için 404, değişmiş referans, revizyon veya desteklenmeyen ayar için 409 döner. Ham istemler içeren bu yerel görünümü günlük veya paylaşım için kullanmayın.

## Pilot videolarını bulma

[Studio'daki pilot videoları](http://127.0.0.1:8777/#pilot-videos) sayfası `demo-D01-S04` çalışmasının `PILOT480` planına ait üç yerel denemeyi gösterir. CLI ve MCP dosya indirmeden aynı durumu okur.

| Arayüz | Kullanım |
| --- | --- |
| HTTP | Geçerli oturum başlığıyla `GET /api/pilot/videos` |
| CLI | `node clients/pictal.mjs pilot-videos` |
| MCP | `pictal_pilot_videos` ve `{}` |

Prova galerisinin ayrı [kurulum adımından](PILOT.md#üç-sağlayıcıyı-birlikte-prova-etme) sonra `GET /api/pilot/rehearsal`, `node clients/pictal.mjs pilot-rehearsal` ve `pictal_pilot_rehearsal` aynı üç sentetik test kaydını okur. İstemciler `view=rehearsal`, `synthetic=true`, `network=false`, `submissions=0` ve her denemedeki istem ve istek özetlerini doğrular. Eksik veya değişmiş prova setinde normal galeriye geçilmez.

İstek parametre almaz. `pilot_id` değerini `routes --view draft` ile karşılaştırın. `submission` alanı yerel v2 başvuru kopyasının okunabilirliğini belirtir. `items` sırasıyla T01 Higgsfield, T02 Brioi ve T03 Loopling denemelerini döndürür.

- `ready` olduğunda `media` içinde oynatma anahtarı, genişlik, yükseklik, kare sayısı ve kare hızı bulunur. Diğer durumlarda `media` değeri `null` olur.
- `empty` ilgili deneme için kayıt olmadığını, `pending` isteğin eşleşmeyi beklediğini, `invalid` yerel kaydın doğrulamadan geçmediğini, `unavailable` ise başvuruya veya arşive erişilemediğini gösterir.

Yerel bir kopyanın varlığı videonun hangi sağlayıcıda üretildiğini kanıtlamaz ve onay sağlamaz. Bu okuma sağlayıcıya bağlanmaz, çekim başlatmaz ve her zaman `allowed=false` döndürür.

### Pilot sonuç olayları

Yerel bağdaştırıcı, her olay için bir kez `araclar.pilot_results.ingest(event)` çağırabilir. Aynı işlem, Mac üzerinde `.venv/bin/python -B -m araclar.pilot_results` komutunun standart girdisine en fazla 64 KiB uzunluğunda tek bir UTF-8 JSON nesnesi verilerek çalışır. [Eşleme akışı ve prova](PILOT.md#sonuçları-otomatik-eşleme). Komut satırı argümanlarına özel içerik koymayın.

| `kind` | Zorunlu ek alanlar | Kaynak |
| --- | --- | --- |
| `request` | `trial_id`, `request_sha256`, `response` | Kayıtlı kuyruk denemesi, üretim isteğinin tamamının özeti ve ilk iş kabul yanıtı |
| `completion` | `account_alias`, `response` | Aynı hesaptan gelen tek tamamlanmış video yanıtı |
| `archive` | `account_alias`, `provider_job`, `model_id`, `output_ref`, `bytes`, `sha256` | Bağımsız arşiv kaydı |

- `request` için önce üç denemenin ve karşılaştırmanın aynı geçici veritabanında kaydedilmiş olması gerekir. `request_sha256` tüm değişken ayarlarını içerir. `payload_sha256` veya yalnızca istem özeti bu alan yerine geçmez. Prova hesapları `fixture-higgsfield`, `fixture-brioi` ve `fixture-loopling` ile sınırlıdır.
- `response` alanı [olay testlerindeki](../backend/tests/test_result_events.py) sınırlı nesnedir. `output_ref`, tam çıktı adresinin değiştirilmemiş UTF-8 baytlarının SHA-256 özetidir. Sorgu parametreleri veya kodlama değişirse eşleşme reddedilir. Adres çağrılmaz ve kayıt dosyasına yazılmaz. `sha256` ise arşivdeki MP4 baytlarının özetidir. Küçük harfli onaltılık biçim kullanılır.
- Dosya arşivde henüz yoksa ilk istek kabulünden sonra ana bilgisayarda `.venv/bin/python -B -m araclar.pilot_results --accept-file` kullanılabilir. Standart girdide tam üç alan gerekir. `completion` ve `archive` yukarıdaki iki olay nesnesidir. `file` yerel MP4 dosyasının mutlak yoludur. İstek, iş, hesap, model, çıktı, bayt sayısı, SHA-256 ve video ölçüleri doğrulandıktan sonra kaynak kopyalanır. URL okunmaz. Özgün dosya taşınmaz. Aynı işlem güvenle yinelenebilir.
- Ayrı arşiv olayı yolunda kaynak dosya `FILM_DATA_DIR/projects/<project>/media/<sha256>/source.mp4` altında bulunmalıdır. Sunucuya dosya yolu verilmez. Bağlar ve oynatma kopyası `FILM_DATA_DIR/pilot/videos/` içinde kalır. Aynı sonuç ikinci kez gelirse dosyanın üzerine yazılmaz. Eski bir elle ekleme ile otomatik sonuç aynı alanı paylaşamaz.
- Yanıtın `result` değeri eksik kayıtlar için `pending`, yeni eşleme için `linked`, doğrulanmış tekrar için `verified` olur. Ret durumunda çıkış kodu sıfırdan farklıdır. Kesinti sonrasında `.venv/bin/python -B -m araclar.pilot_results --reconcile` yerel kayıtları T01, T02, T03 sırasıyla tekrar denetler. Bir denemedeki hata diğerlerinin kurtarılmasını engellemez.
- Eşleşen videonun `media.link` nesnesi `source=offline_result`, `prompt_sha256` ve `request_sha256` içerir. Elle eklenen videoda bu alan yoktur. Studio, CLI ve MCP eşleşmiş bir kayıt bulduğunda aynı yerel uygulamanın `GET /api/routes?view=draft` yanıtıyla karşılaştırır. Ham istemin UTF-8 özeti, model, deneme ve istek özeti uyuşmazsa sonuç kullanılmaz. Dosyalar, iş kimlikleri, hesap bilgileri ve çıktı adresleri istemci raporuna eklenmez.

## Geri bildirim ve düzeltme geçmişi

| Amaç | API | CLI | MCP |
| --- | --- | --- | --- |
| Yerel sahne listesi | GET `/api/v1/repair-plans` | `repair-plans` | `pictal_repair_plans` |
| Bir sahnenin aralıkları, düzeltmeleri ve kaynak dersleri | GET ile `?project=demo&work=scene` | `repair-plans --project demo --work scene` | Aynı araç, `project` ve `work` birlikte |
| Geri bildirim veya karşılaştırma sonucu | POST `/api/v1/repair-plans` | `record-repair --allow-local-writes` ve standart girdide JSON | Yazma seçeneğiyle `pictal_record_repair` |

HTTP oturum başlığı gerekir. Özel sahne ve karar metinlerini yalnız güvenilir yerel istemcilerde açın. Detay görünümünde `lesson_ids` geçmişteki gözlemi, düzeltmeyi, sonucu ve genellenen kuralı bağlar. Hedefteki işaretli aralık gerektiğinde daha kısa parçalara ayrılır. `start` dahildir, `end_exclusive` hariçtir. Eski kurgunun kareleri ile adayın kare numaraları birbirinden bağımsızdır.

Her değişiklikte `project`, `work`, `plan` (satırın `id` değeri), `key`, `base_version`, yeni UUID biçiminde `request_id`, kılavuz karesi `frame` ve 1–600 karakter `note` gönderilir. Aynı işlemin tekrarında bütün alanlar ve kimlik korunur. Çakışmada güncel raporu tekrar okuyun.

1. `kind=feedback` için `route` değerini seçin. Belirsizlikte `inspect`, kurgu müdahalesinde `edit`, eldeki alternatifte `alternate` kullanın. `regenerate` yalnız düzeltme önerisi hazırlar. Kılavuzda sürüm farkı veya açık senaryo kararı varsa `review_only` bu yolu kapatır.
2. `prompt_delta` yalnız yeni deneme önerisinde hedefe ait korunacak öğeleri, dar değişikliği, gözlemi, genel kuralları ve yeniden kontrol edilecekleri derler. Önceki başarısız karşılaştırmanın bulgusu sonraki öneride yeniden sınanır. Geçmiş yapımın ham istemi, dosyası ve oyuncu bilgisi şablona taşınmaz. Herhangi bir dış çağrı yapılmaz.
3. `kind=recheck` için açık geri bildirim ve `candidate_ids` içinden farklı bir aday gerekir. `take_id`, `take_key`, `take_frame`, `outcome`, `adjacent` ve `preserved` gönderin. `improved` yalnız komşu kesmeler ve korunan ayrıntılar açıkça doğrulanırsa kaydedilir. `regressed` ve `inconclusive` durumlarında önce yeni gözlem girilir. Sonucun iyileşmesi kabul değildir.
4. Aynı dosyanın takma adları, ses örnekleri ve önceki incelemeler yeni aday sayılamaz. Dosya, ders, karar, aralık veya kayıt sürümü değişirse eski doğrulamayı devralmayın. Yerel geçmiş PostgreSQL içinde yalnız eklemeli saklanır. İş kuyruğu ve izin kayıtları değişmez.

### Ajanlar düzeltmeyi nasıl seçer?

1. **Sahneyi doğrula.** Çalışma sürümünü, kılavuz kurgu kimliğini ve işaretli aralığı ayrı oku. Kılavuzda görülen bir kusuru başka bir sürüme taşımadan önce aynı eylemi bul. Kayıt eskiyse kaydetme. Belirsiz eşlemeyi incelemede bırak.
2. **Gözlemi sınırla.** Tam karede ne değiştiğini, hangi ayrıntının iyi çalıştığını ve neyin görünmediğini ayır. Ajanın gözlemini kendi adıyla yaz. Yönetmenin tercihi ile ölçülebilir devamlılık hatasını ayrı kaydet. Önceki örnekten yalnız ilgili kuralı kullan.
3. **En küçük düzeltmeyi dene.** Önce kesme noktasını, ardından arşivdeki başka açı ve denemeleri değerlendir. Örneğin bir nesnenin konumu sıçradığında sabit bir kenarı izle. Oyuncu hareketi doğruysa onu koru. Yeni deneme gerekiyorsa değişecek eylemi ve kontrol edilecek gölge, yansıma, ses ve geçişleri belirt. Öneriyi bir sağlayıcıya gönderme.
4. **Sonucu yeniden karşılaştır.** İkinci kaynağın kendi kare numarasını kullan. Giriş, sorunlu an, çıkış ve komşu kesmeleri kontrol et. İlk kusur düzelip bir başkası oluştuysa yeni kusuru sonraki gözleme ekle. Karar için görüntü yetmiyorsa sonucu belirsiz bırak. Onay ve teslim kararı yönetmene aittir.

[Studio](http://127.0.0.1:8777/#repairs) içinde sahne ve plan seçilince adres `#repairs/<project>/<work>/<plan>` biçimini alır. Son kayıt bir karşılaştırmaysa iki oynatıcı kendi kaydedilen karelerinde açılır. Bu adresler yerel inceleme içindir. Arşiv medya ve inceleme dizinlerini Compose uygulamasına salt okunur bağlayın. Veritabanı geçmişi ayrı saklanır.

Özel kayıt `PICTAL_LIBRARY/reviews/repair-lessons.json` konumunda, yalnız sahibi tarafından okunabilir olmalıdır. Şema [repairs.py](../backend/repairs.py) içindeki `Pack` modelidir. Her ders belirli bir kaynak kurgu ve kareye bağlanır. Karşılaştırma numarası kullanılıyorsa kayıtlı kabul, öneri ve kanıt kareleri doğrulanır. Etiketler yalnız ilgili kuralları hedef aralığa taşır. Yerel örnek için [yalıtılmış testi](../backend/tests/test_repairs.py) inceleyin. Özel dosya yoksa liste boştur.

### Senaryo ve kılavuzu eşleme

Yerel çalışma kaydındaki isteğe bağlı `edition`, sürümü doğrulanmış bir sahnenin anlık görüntüsüdür. Studio dışarıdan senaryo çekmez. Eşlemeyi hazırlarken Çekim Öncesi kaydının çalışma kodunu, sürümünü, başvuru numarasını ve sıralı planlarını okuma öncesi ve sonrasında karşılaştırın. Yalnız aynı başvurunun parçalarını kullanın. Her değişiklikte yeniden doğrulayın. Bu veri izin içermez.

Eşlemeyi değiştirmeden önce özel dosyayı ve veritabanını yedekleyin. Atomik dosya değişimi sonrasında yerel bağlamada eski dosya kimliği görünmeye devam ederse aynı Compose projesinde `docker compose up -d --no-deps --no-build --pull never --force-recreate --wait app` ile yalnız uygulamayı yeniden bağlayın. Yeniden okumada sürümü ve plan anahtarlarını doğrulayın.

- `revision` yerel çalışma sürümüyle aynı olmalıdır. `attempt` başvuru numarasıdır. `source_digest` özel kaynak özetinin SHA-256 değeridir ve API yanıtına konmaz.
- `fps`, `frames` ve `shots` senaryonun zaman çizelgesidir. Her planın kodu, ilk karesi, hariç tutulan bitiş karesi ve kısa eylemi bulunur. Sıralama sıfırdan başlar, boşluk veya çakışma içermez.
- `bindings` her inceleme kartını bir kez kapsar. Her eşlemenin `id` değeri kart kimliğidir. `codes` bir veya daha çok senaryo planını sırayla gösterir. Eylem başka bir kesmeye taşınabilir. Süre oranıyla kare eşlemesi yapmayın.
- Her kartta `brief.shots` senaryo aralıklarını döndürür. İsteğe bağlı `brief.assessment.points` ise **kılavuz** kareleridir. En az biri kart içindedir. Diğerleri önceki veya sonraki harekete kanıt sağlayabilir. Komşu kareyi izlemek o karta yazma hakkı vermez.

| `assessment.result` | Anlamı |
| --- | --- |
| `aligned` | Denetlenen özellik uyuşuyor. Diğer özellikler için kabul sayılmaz. |
| `different` | Kılavuz ile güncel eylem farklı. Önce kurgu ve arşiv seçeneklerini denetleyin. |
| `partial` | Görüntü eylemin yalnız bir bölümünü kanıtlıyor. |
| `decision` | Örneğin yönetmen tercihi ile çekim tarifi farklı. Önceki kararı koruyun. |
| `assessment=null` | Eşleme var, karşılaştırma kaydedilmemiş. |

`brief` varsa kaydetmek için `key` ve `base_version` yanında güncel `brief.key` değerini **`brief_key`** alanında gönderin. Anahtar kılavuza, kaynak özetine, planlara ve değerlendirmeye bağlıdır. Eksik veya eski anahtarda HTTP 409 döner. Listeyi yenileyin. `earlier=true` olan olaylar görünür kalır. Bunların sonucu, düzeltme istemi ve yeniden inceleme yeteneği yeni sürüme aktarılmaz. Karşılaştırılmış bir dosya tekrar yeni aday olmaz. Mevcut inceleme kilidi korunur. Uyuşma, kısmi eşleşme ve yönetmen kararı bekleyen kartlarda yeni deneme önerisi de kapalıdır.

### Arşiv kapsamını karşılaştırma

[Feedback & fixes](http://127.0.0.1:8777/#repairs) ekranında **Archive coverage** satırını açın. Kılavuz ve kaynak kendi karelerinde durur. Kaynak değiştirilebilir. İlk, işaretli ve son kareye ayrı ayrı gidilebilir. Bu görüntüleyiciler geri bildirim formunun konumunu, adayı ve sonucu değiştirmez.

Kapsam aynı sahne sorgusunda API, CLI ve MCP üzerinden okunur. `plans[].coverage` yalnız elle eşlenmiş kanıtı döndürür. Alanın olmaması arşivin tarandığı ya da çekimin eksik olduğu anlamına gelmez. Ajanlar her kaydı şu sırayla okumalıdır.

1. `shot` etkin senaryo planıdır. `guide_frame` inceleme kartı içindeki doğrulanmış kılavuz karesidir. `start`, `cue` ve `end_exclusive` yalnız kaynak video için geçerlidir. Son oynatılacak kare `end_exclusive - 1` değeridir.
2. `fit` kaynak ve senaryo sürelerinin kendi kare hızları üzerinden karşılaştırılmasıdır. `short`, `exact` ve `long` yalnız süreyi belirtir. Aynı uzunluktaki sabit bir kare, hareketin gerçekleştiğini kanıtlamaz. Farklı denemelerin sürelerini toplayarak eksik hareketi tamamlanmış saymayın.
3. `use` için `timing` yalnız zamanlama denetimi, `partial` eylemin bir kısmı, `reference` görsel başvuru, `exclude` kurgu dışında tutma önerisidir. `finding` gözlemi, `next_step` izlenecek yolu açıklar. Hiçbiri yönetmen kararı, aday ataması veya üretim yetkisi oluşturmaz.
4. `cut` aynı çalışmanın başka bir kurgusudur. `take` bu kartta daha önce incelenmiş denemedir. Kütüphane oynatıcısında kaynak anahtarını sırasıyla `version` veya `take_key` olarak kullanın. `historical` ve `rehearsal` için `GET /api/collected/clips/{id}?coverage_key={source_key}` kullanın. Tarihsel kaynağın kurguya girmemiş bir bölümü de incelemeye konu olabilir. Eski kurgu karesini ham denemeye sabit farkla taşımayın.
5. `coverage_unavailable=true` dönerse bu çalışmanın karşılaştırmalarını kullanmayın. Özel kayıt, sürüm, kaynak veya kurgu eşlemesini düzeltip tekrar okuyun. Asıl geri bildirim geçmişi erişilebilir kalır. Karşılaştırma kayıtları düzeltme istemine otomatik eklenmez.

Özel ve isteğe bağlı `PICTAL_LIBRARY/reviews/repair-coverage.json` dosyasının erişimini sahibiyle sınırlayın. [Şema](../backend/repair_coverage.py) ile [yalıtılmış örnekler](../backend/tests/test_repairs.py) aynı yapıyı kullanır. Çalışma başına `project`, `work` ve `review_key`, kart başına `id`, `key` ve `brief_key` gereklidir. Her kart 1–16 farklı kaynağa bağlanır. `frames`, `fps` ve `fit` sunucuda hesaplanır. Kütüphane anahtarları `review_key` veya `reference_key` ile hesaplanır. Eski çekimlerde [archive_key](../backend/collected.py) kaynak kimliğini, zaman çizelgesini ve özgün eşleme kararını birlikte doğrular. Eski kurgu veya prova kapsamı çalışma koduyla açıkça eşleşmelidir. Yalnız benzer bir görüntü veya istem yeterli değildir. Dosyayı Git ve uygulama imajının dışında tutun.

### Düzeltme planları ve inceleme rolleri

[Feedback & fixes](http://127.0.0.1:8777/#repairs) içinde **Correction plan** bölümünü açın. Bir senaryo planına en fazla bir düzeltme kartı bağlanır. Aynı eylemi gösteren diğer kartlarda ilgili plana bağlantı çıkar. Koşullu istemi, iki kareyi, gözlemleri ve gelecek denemenin kabul koşullarını birlikte okuyun. Yalnız belirtilen ayrıntıyı örnek alın.

Aynı bilgi `GET /api/v1/repair-plans?project=demo&work=scene`, `node clients/pictal.mjs repair-plans --project demo --work scene` ve `pictal_repair_plans` aracının sahne yanıtında isteğe bağlı `plans[].correction` alanında yer alır. Örnek kimliklerin yerine yerel listeden seçilen yapım ve çalışmayı kullanın. Bu yanıt özel çalışma metinleri içerir.

| İnceleme sorumluluğu | Alan | Aranacak kanıt |
| --- | --- | --- |
| Yönetim | `action → direction` | Niyet, bakış, oyuncu hareketi, eylem sırası |
| Devamlılık | `continuity → continuity` | Kişi, mekân, nesne, temas ve el değiştirme |
| Kurgu | `timing → editing` | Süre, ses, konuşma ve hareketin kesmeye göre konumu |
| Kalite kontrol | `joins → qc` | Önceki ve sonraki açı, kesme sınırları, yeni hatalar |

Her `checks[]` satırında `observation` var olan kılavuz veya arşiv gözlemidir. `test` bir sonraki görüntüde sınanacak koşuldur. Sunucu sorumluyu `kind` üzerinden belirler ve durumu `unchecked` olarak üretir. Roller daha önce hazırlanmış gözlemleri düzenler. Yerel ajan incelemesi ayrı çalıştırılır. Yapımcı özeti `rationale` gözlemleri bir araya getirir. Seçili dersler karttaki `lesson_ids` ile okunur. Yeni denemenin dosyası ve komşu kesmeler incelenmeden iyileşme kaydı oluşturmayın.

- `shot` etkin senaryodaki planı belirtir. `prompt` tam eylem için koşullu yönetim metnidir. Senaryo süresini `brief.shots` ve `brief.fps` üzerinden hesaplayın.
- `references` iki ile on iki farklı kare içerir. `keep` korunacak ayrıntı, `avoid` tekrarlanmaması gereken hata, `context` ise bağlamdır. Kılavuz için çalışma anahtarını, arşiv için ilgili `card` kaydının `coverage` kaynağını kullanın. Başka bir çalışmaya geçmeyin. Sadece süre için uygun görülen veya elenen bir arşiv parçası `keep` olamaz.
- `mode=preserve` mevcut kurguyu koruma veya sınama, `decision` yönetmen tercihini bekleme anlamına gelir. İkisinde de `probe=null` ve `variants=[]` döner. İnceleme kilitleri ve özgün geri bildirimler korunur.
- `mode=study` için yalnız `probe` alanındaki ayrı kısa metin üç çevrimdışı bağdaştırıcıya girer. Higgsfield Seedance 2.5, Brioi HappyWan ve Loopling Kling 4.5 aynı 5 saniyelik metni 480p ve 16:9 ayarıyla sınar. Tarayıcı, CLI ve MCP her `request_sha256` değerini yeniden hesaplar. İsteklere görüntü, geri bildirim geçmişi veya tam plan eklenmez. Deneme çekim izni, hesap erişimi, fiyat veya görsel başarı sağlamaz. Sağlayıcılar arasında otomatik geçiş yapılmaz.

Özel `PICTAL_LIBRARY/reviews/repair-corrections.json` dosyası yalnız sahibine açık tutulur. [Şemadaki](../backend/repair_corrections.py) `context_key` değerini, incelenmiş kartları içeren yerel hizmet yanıtı ve kaynak kareleri ile hesaplayın. [Yalıtılmış test örneği](../backend/tests/test_repairs.py) yeni gözlem, sürüm, arşiv kaynağı veya kabul koşulunun etkisini gösterir. İlgili kartların geçmişi, dersleri veya kapsamı değişince tüm çalışmanın düzeltme grubunu yeniden değerlendirin. `corrections_unavailable=true` olduğunda eski önerileri kullanmayın. Bu durum geçmişi silmez ve inceleme yazma yetkisini değiştirmez.

### Yerel ajan incelemesi

**Feedback & fixes → Local agent review** iki görüntü yorumunu, farklı karelerle ikinci turu ve varsa aynı plana ait bir arşiv karşılaştırmasını gösterir. Son karar yönetmendedir. Ajan çıktıları `repair_events` tablosuna yazılmaz. Düzeltme veya ön kontrol imzası oluşturmaz. Bu aşamada çekim hizmeti ve sağlayıcı ağı kapalıdır.

| Sorumlu | Yöntem ve sınır |
| --- | --- |
| Reji | Yerelde Qwen3-VL 8B ile hareket, bakış ve tepki sırası. Görüntü dışında kalan hareket doğrulanamaz. |
| Devamlılık | Yerelde Gemma 3 4B ile el, nesne, temas ve sabit noktalar. İki model yalnız görüntü örneklerini ve plan hedefini görür. |
| Kurgu | Kaynak aralığı ve senaryo süresi kendi hızlarında hesaplanır. Aralık birden fazla hareket içerebilir. |
| Kalite kontrol | Tam kare sayısı, kesme komşuları, en büyük değişim ve 4 × 4 bölgelerde tekrarlanan duraklama taranır. Hareket kusuru kararı verilmez. |
| Ses ve konuşma | İlk ses akışı mono 16 kHz olarak ölçülür. −45 dBFS üstü kareler, yüksek tepe ve üçer karede en az 9 dB seviye değişimi bildirilir. Konuşmacı, sözcükler, dudak uyumu ve ortam sesi ayrıca dinlenir. |
| Işık ve renk | 128 × 72 örnekte ortalama parlaklık ve kırmızı ile mavi farkı ölçülür. Dört ardışık karede en az on güçlü kırmızı örnek bir renk ipucudur. Malzeme, ışık yönü ve yansıma gözle doğrulanır. |
| Yapımcı | Kaynak ve kapsam anahtarlarını, dersleri, çekinceleri ve arşiv seçeneğini denetler. Kural tabanlı öneri üretir. Yönetmen kararı bekleyen veya korunacak kart için yeni istek hazırlamaz. |

Mac üzerinde [işçiyi](../araclar/review_agents.py) depo kökünden çalıştırın. Studio 8777, FFmpeg, FFprobe ve 11434 üzerinde iki kurulu yerel görsel model gerekir. Araç model indirmez. Aşağıdaki yapım ve çalışma örnek kimliklerdir.

```sh
.venv/bin/python -B -m araclar.review_agents --root "$HOME/FilmAgencyData" --project demo --work scene
```

`--work` tekrarlanabilir. Tek çalıştırma sonunda işlem durur. İsteğe bağlı `--watch` açık terminalde 90 saniyede bir değişen düzeltme anahtarlarını ve özel ayarları kontrol eder. Arşivde yeni bir çekim karşılaştırılacaksa kaynağı aynı plana bağlayıp kapsam ile düzeltme anahtarlarını yenileyin. Bu aşamada farklı çekim, yönetmen onayı ve çekim izni ayrı tutulur. Bir takvim veya sürekli hizmet kurulmaz.

`--windows` ile verilen özel JSON dosyasında çalışma adı altında kart kimliğine göre `correction_key`, `start`, `end_exclusive` kullanılır. En çok üç `anchors` karesi ikinci turda kontrol edilecek noktaları seçer. İsteğe bağlı `zone` soldan sağa ve yukarıdan aşağıya 0–15 arasındadır. Yalnız senaryoda kırmızı görünümü ertelenen planlara `defer_red=true` verin. Bu ayar ilk kurguya ait zamanları yeni bir sürüme taşımaz. İkinci tur ilkinden ayrık kareler kullanır. Yeni çekim değildir.

`--output` verilirse sonuç yalnız sahibinin eriştiği hazırlık dizinine yazılır. Varsayılan hedef `reviews/repair-agents.json` dosyasıdır. Önceki sürüm tutulur. Önbellek, görüntü özetiyle birlikte model, talimat ve örnek konumlarına bağlıdır. Özel gözlemler, ayarlar, geçmiş ve önbellek depo dışında kalır. Yanıt yalnız etkin düzeltmeyle eşleşirse `plans[].agent_review` alanında Studio, CLI, MCP ve API üzerinden okunur. Eşleme bozulursa `agents_unavailable=true` döner. Okuma isteği analiz başlatmaz.

İki turda da bir sorun oyu ve karşı oy yoksa veya planın ertelediği renk ölçülmüşse, uygun çalışmada bir metin değişikliği önerilebilir. Kararsızlık olumlu oy sayılmaz. İstekler yalnız kısa çalışma metni ve izin verilen genel düzeltme cümlelerinden türetilir. Modelin yazdığı serbest metin veya arşiv karesi isteğe girmez. Modelin gözlemi ayrı gösterilir. Her eleştirinin yanındaki `fix` alanı, etkin planın o sorumluya ait kabul koşuludur. Ham model önerisi özel kayıtla sınırlı kalır. Üç bağdaştırıcının istek özetleri yerel olarak yeniden hesaplanır. Sonuç `requires_director=true`, `allowed=false` olarak kalır.

### Kare ölçümleri

Planın hedefini görüntüleri değerlendirmeden önce seçin. İşçi, ölçümü o düzeltme anahtarı ve kaynak aralığı için bir kez hesaplar. İkinci turda aynı ölçüm gösterilir, ayrı bir oy sayılmaz. İşaretli kareler, el ile seçilen konumlardan sonra ikinci turun örneklerini yönlendirir. `follow_motion=true` ise konum verilmediğinde en belirgin iki yerel değişime bakılır. Ham ölçü veya ilk model oyları diğer modele verilmez. Hareketin en güçlü olduğu an, tek başına bir kusur kanıtı değildir.

[Denetimler](../araclar/agent_checks.py) için en fazla 600 karelik bir aralık seçin. `targets` listesinde aynı tür yalnız bir kez bulunabilir. Her bölgenin sol üstten ölçülen `left, top, right, bottom` sınırları 0–1 arasındadır. Zamanlar özgün kaynağın sıfırdan başlayan kare numaralarıdır. Bitiş karesi aralık dışındadır. Örnekte ilk görüş bitmeden başın kalkması bekleniyor.

```json
{
  "targets": [
    {
      "kind": "lift",
      "subject": {"left": 0.05, "top": 0.1, "right": 0.48, "bottom": 0.75},
      "direction": "up",
      "deadline": 81
    }
  ],
  "follow_motion": true
}
```

| Ölçüm | Gerekli alanlar ve sınırları |
| --- | --- |
| Bakış yönü · `eyeline` | `a` ve `b` bölgelerine `start, end_exclusive` eklenir. Ortak ekran ekseni doğrulanmadıysa `shared_axis=false` ile çekimser kalır. `relation=opposed` karşılıklı iki rolü, `hold` aynı kişinin ilk ve son yönünü karşılaştırır. Baş ve iki gözün göreli konumu kesin bakış hedefi vermez. |
| Tepki · `reaction` | Ayrı `lead` ve `listener` bölgelerinde ağız açıklığının başlangıç düzeyi, kalıcı artış sırası ve büyüklüğü ölçülür. Konuşma, gülümseme ve duygu için görüntüyü sesle kontrol edin. |
| Baş açısı · `lift` | `subject, deadline, direction` ile yukarı veya aşağı hareket beklenir. Yukarı harekette zaman sınırından sonraki yükseliş ayrıca belirtilir. Gövde değişimi ve yetersiz görünürlük yorumu sınırlayabilir. |
| Sabit nesne · `stability` | `subject` ile örtüşmeyen iki sabit `anchors` bölgesi gerekir. Kameraya göre art arda duran ve sıçrayan yerel hareket incelenir. Tekrarlı doku, çelişen yer işaretleri, örtülme ve ölçüm çözünürlüğünde yedi pikseli aşan adımlar güveni sınırlar. |
| Sabit kamera · `locked_view` | Yalnız sabit kadraj istendiğinde `{"kind":"locked_view"}` kullanın. Kenarlara dağıtılmış 12 alanın en az yedisinde, dört çeyreğe yayılan uyumlu kayma veya ölçek değişimi arar. Sonuç `stability` olduğu için aynı aralıkta nesne kararlılığıyla birlikte kullanılamaz. Hızlı büyüme, düşük doku, kesme ve çok yavaş kayma güvenilir biçimde ayrılamayabilir. |
| Korunan alan · `preservation` | Pencereye `lock` içinde `clip` ve piksel cinsinden `box=[x,y,genişlik,yükseklik]` eklenir. Yalnız aynı plana bağlı, eşit süre ve kare hızına sahip bir `reference` kesiti kabul edilir. Çift sayılı koordinatlarla her karenin 4:2:0 alanı karşılaştırılır. Kodlama değişse de fark çıkabilir. |

Açı ve ağız için Mac’teki Vision ve kurulu Swift araçları kullanılır. [Yardımcı](../araclar/agent_faces.py) geçici olarak derlenir. Kimlik tanıma yapılmaz. Birden fazla yüz, yetersiz görünürlük veya eksik ölçüm çekimserliğe yol açabilir. Hareket ve kesme ölçümü NumPy gerektirir. Aynı Python sürümü için hazırlanan QC ortamı varsa aşağıdaki komut özel ayarlarla çalışır.

```sh
PYTHONPATH="$PWD/../film-agency-qc/.venv/lib/python3.12/site-packages" .venv/bin/python -B -m araclar.review_agents \
  --root "$HOME/FilmAgencyData" --project demo --work scene --windows "$PRIVATE/windows.json"
```

Studio, API, CLI ve MCP yanıtında `rounds[].signals` her ölçüm için türü, kanıt karelerini, açıklamayı ve durumu taşır. `flag` ve `uncertain` yeni metin önerisini durdurur. Koruma ve yönetmen tercihi önceliklidir. `supported` yalnız ilgili ölçümü kapsar. Başarılı bir ölçüm eleştirmen çekincesini kaldıramaz. Ölçümsüz eski kayıtların anahtarı değişmez.

[Gözlem karşılaştırması](../backend/agent_evidence.py) İngilizce açıklamalarda hareket, kapanma, bakış, temas ve konuşmayla ilgili zıt ifadeleri arar. Farklı zamanlar veya farklı özneler de bu ifadeleri doğurabilir. Çelişki yalnızca çekimserliğe ve ilgili kareleri karşılaştırma isteğine yol açar. Ham model metni öneriye kopyalanmaz. Bağımsız renk ölçümü ve yönetmene ayrılmış kararlar kendi kurallarını korur. Tekrar sınamasında çelişki notunu `recheck` alanında bulabilirsiniz.

### Hareketin hedefini ve sırasını sınama

[Hareket denetimi](../araclar/agent_actions.py) için işçinin özel pencere ayarına veya tekrar sınamasındaki kayda `actions` ekleyin. Her denetim tek bir görünür eylemle ilgilidir. Aşağıdaki örnek bir fincanın kulpunu izler.

```json
{
  "actions": [{
    "kind": "reach",
    "question": "Which part of the cup do the fingertips reach?",
    "choices": ["The handle", "The rim", "No contact with the cup"],
    "required": 0,
    "region": {"left": 0.12, "top": 0.15, "right": 0.85, "bottom": 0.98},
    "start": 8,
    "end_exclusive": 48
  }]
}
```

- Türler `entry`, `recipient`, `contact`, `order`, `object`, `reach`, `gesture`, `handoff` ve `position`. Pencere başına en çok altı farklı tür kullanın. `required` senaryonun istediği seçeneğin sıfır tabanlı dizinidir. İki ila beş seçeneği gözlenebilir, birbirini dışlayan ifadelerle yazın. Soru, seçimi yönlendirmemeli. Denetimler kendiliğinden keşfedilmez.
- `region` isteğe bağlıdır. Sınırları görüntü genişliği ve yüksekliğine göre 0 ile 1 arasında verin. İki kare sınırını birlikte girin veya ikisini de atlayın. Aralık kaynak kare numarasıyla verilir, son sınır hariçtir ve pencere içinde 8–600 kareyi kapsar. Kısa bir temas için yaklaşmayı ve geri çekilmeyi gösteren bir aralık seçin. Bağımsız sınamada bölgeyi ve aralığı sonuçlara bakmadan sabitleyin.
- Yalnız bu seçenek için iki ilave yerel görsel model gerekir. `qwen3.8:27b` ve `gemma4:31b` farklı kareleri inceler ve seçenekleri ters sırada görür. Her biri en çok sekiz kare alır. Beklenen seçenek, senaryo ve diğer gözlem gizli kalır. İki gözlem aynı seçeneği gösterirse senaryoya göre `supported` veya `flag` döner. Ayrışma ya da eksik gözlem `uncertain` olur. Ham açıklama ve model sürümleri özel önbellekteki kanıta bağlanır. Studio yalnız kısa seçenekleri ve işaretli kareleri gösterir. İki model de aynı görünür ayrıntıyı yanlış okuyabilir.
- Önden çekilmiş araçlarda [biniş](../araclar/agent_entry.py) için `boarding` nesnesi `kind=boarding`, `side`, iki sabit `anchors` bölgesi, başın üst kısmı `crown`, açık kenar şeridi `door` ve tavan yüksekliği `roof_y` alır. İlk karedeki iki referansla kamera yaklaşmasını hesaba katar. Kapı izdüşümü daralırken baş hâlâ tavan çizgisinin üzerindeyse sıralamayı inceleyin.
- [Kapanış](../araclar/agent_doors.py) için `doors` nesnesi `kind=doors`, iki kapı şeridi `left` ve `right`, `driver_side`, baş ve omuz bölgesi `driver`, sabit gövde ayrıntısı `anchor` alır. Taraflar ekranın sol ve sağıdır. Her şerit ilk karede kapalı gövde çizgisinden açık kenarın ötesine uzanır. `door_gap` son açıklığı, `pull` kapı hareketi sırasındaki beden tepkisini inceler. Örtüşme, kilitlenme ve gizli el teması için sonuç çıkarılamaz. Geometri denetimleri yerel QC ortamını kullanır.
- Bu denetimler onay vermez. Ham kanıt, özel pencere, müşteri verisi ve kıyaslama dosyalarını Git ve hizmet bağlama dizininin dışında tutun. Tekrar sınamasında `actions` altında iki gözlem ve `signals` altında sonuç bulunur.

#### Araç hareketi için ek kanıtlar

İlk karede görülebilen ayrıntıları seçin. Konumlar 0–1 aralığındadır. İşçi ölçümleri gövdeye göre hizalanmış 800 × 450 görünümde yapar. Sonuçları karttaki `boarding`, `door_gap` ve `pull` alanlarından okuyun. Bu sinyaller ayrı birer inceleme gerekçesidir.

- `boarding.pillar` eğik ve açık renkli ön cam direğini çevreler. Köşegen, üstteki iç köşeden alttaki dış köşeye uzanır. `boarding.arm_sample` aynı ilk karedeki kolun küçük bir renk örneğidir. İkisini birlikte verin veya ikisini de atlayın. Kapı hareketi ile baş yüksekliği çelişirse işçi direğin altını izler. Üstteki kenarın kaybolup geri gelmesini, örnek renge benzeyen dar bir bandın dıştan içe hareketiyle karşılaştırır. Örtüşme tek başına nesnelerin fiziksel olarak iç içe geçtiğini göstermez.
- `doors.windows.left` ve `doors.windows.right` kapı paneli ölçümlerinin üstünde, aynalardan uzak iki yatay şerittir. İlk karede her koyu dış çerçeve kenarı, kendi şeridinin dıştaki dörtte birinde olmalıdır. Üst ve alt kenarların hareketi ayrı izlenir. İki iz uyuşuyor ve kesmeye kadar hareket sürüyorsa son duruş incelenir. Yalnız son karede gövde çizgisine ulaşmak yeterli değildir. Kilit durumu açık kalır.
- `doors.points` içindeki `driver_shoulder`, `passenger_shoulder` ve `wheel_hand` birbirinden ayrı, her kenarı en az 24 piksel olan dokulu bölgelerdir. Görünen el ve iki omuz, kapı hareketi boyunca ilk kareyle karşılaştırılır. Bir bölge kaybolduğunda veya el hareketi bedenin sabit kaldığı sonucuyla çeliştiğinde sonuç belirsizdir. Görünmeyen eli ve kapı kolunu ayrıca izleyin.

#### Başlangıç konumu ve tepkinin zamanı

Hedef seçimi, yaklaşma ve temas ayrı ölçütlerdir. Sıra sorusunda önce, aynı anda, sonra ve hareket yok seçeneklerini ayrı yazın. Konuşma sonundaki kısa duraklamayı ayırt etmek için yalnızca başlangıç ve son kareleri karşılaştırmak yetersizdir. Örneklenmiş görüntülerle ölçüm ayrışırsa her ikisini de koruyun. Herhangi bir `flag` veya `uncertain` yeni bir metin önerisini durdurur.

Aşağıdaki alanları işçinin özel pencere kaydına veya çevrimdışı tekrar örneğine ayrı ayrı ekleyebilirsiniz. Her iki denetim de yerel QC ortamında tüm kareleri okur. Bölgeler, kaynak aralığının ilk karesinde 0–1 ölçeğinde verilir. Ölçüm görünümü 800 × 450'dir.

- [Yaklaşma](../araclar/agent_approach.py) için `approach` içinde `kind=approach`, `tip` ve `target` gerekir. Başta ayrı ve görünür duran nesne ucu ile hedefin dokulu bölgelerini seçin. Aralık en az 12 kare olmalıdır. Bölge merkezlerinin ilk uzaklığı hem 40 pikseli hem de kutu köşegenleri toplamının yüzde 65'ini aşmalıdır. Daha yakın bir başlangıçta yaklaşma ölçülemez.
- Arama alanı her karede izlenen ayrıntıyla ilerler. Görüntü eşlemesi hep başlangıçtaki örneğe göre yapılır. İz kesilirse sonuç belirsizdir. İki merkez arasındaki uzaklıkta en fazla yüzde 5 veya 3 piksel (hangisi büyükse) azalma görülürse `flag` döner. Uzaklık en az üç ardışık karede başlangıca göre en az yüzde 35 kısalır ve nesne ucunun başlangıç eksenindeki hareketi kapanan aralığın en az yarısını karşılarsa `supported` döner. Sadece hedefin yaklaştığı veya kısmi hareket görülen durumlarda `uncertain` döner. Bu ölçüm yalnız görünür yaklaşmayı sınar. Teması ayrıca denetleyin.
- [Tepki zamanı](../araclar/agent_timing.py) için `timing` içinde `kind=timing`, ekran sol ve sağ göz bölgeleri `left`, `right`, göz ve dudaklar arasındaki sabit ayrıntı `anchor` ve dudak bölgesi `mouth` gerekir. Sabit yakın planda gözlerin son görünür ağız hareketiyle birlikte yukarı kalkması istendiğinde kullanın.
- Önce her iki gözde süren bir değişim aranır. Ardından yerel dalgalanma dikkate alınarak ilk görünür ortak hareket karesine geri gidilir. Başlangıç ve kalıcı değişim kareleri ayrı kaydedilir. Göz hareketi son belirgin ağız hareketinden en az yarım saniye sonra başlarsa `flag` döner. Ağız hareketinin sonu, göz hareketinin başlangıcı ile kalıcılık eşiği arasına 0,15 saniye toleransla düşüyorsa `supported` döner. Diğer durumlar `uncertain` kalır. Baş açısı, göz kapakları ve örtüşme ölçümü etkileyebilir. Koyu bir kenar göz ölçümünü yanıltıyorsa ancak her karede ayrışan, içeride kalan küçük bir koyu leke izlenebilir. Ağız hareketi önce geniş zaman aralığında aranır. Ardışık karelerde sabit yüz ayrıntısından farklı, yatay yayılan son değişimin ulaştığı kare kaydedilir. İlk duraklamadan sonra da planın tamamı taranır. Küçük bir ikinci dudak hareketi görülürse önceki bitiş işareti güncellenir. Son değişimden sonra en az dört kare ve yaklaşık çeyrek saniye durağanlık gerekir. Ağız belirgin biçimde açık kalırsa karar verilmez. Sabit bir kare kaydırması uygulanmaz. Bu işaret görünür hareketi ölçer, gerçek kapanma karesini her yüzde garanti etmez. Ses, sözler, bakış hedefi ve dudak eşlemesi ayrı incelenir.

Sözleşmeyi hazırlarken ilk karedeki işaretleri ve kaynak aralığını kaydedin. Sonuçları açtıktan sonra seçtiğiniz bölgeleri yalnız tekrar sınamasında kullanın. Aynı örneklerdeki iyileşmeyi bağımsız ölçüme eklemeyin. Başka bir kesit farklı sonuç veriyorsa ikisini de yönetmene gösterin.

### Bağımsız sınama

[Geçmişi yeniden değerlendirme](../araclar/agent_regression.py) için ayrı bir özel dizinde `--inputs`, `--output` ve `--cache` kullanın. Kayıtlar `id, path, sha256, start, end_exclusive, fps, brief` içerir. İsteğe bağlı `targets` ve `follow_motion` aynı kuralları izler. Geçmişteki korumayı yeniden sınamak için `patch.reference` içinde `path, sha256, start, end_exclusive, fps` ve `patch.box` içinde bölge gerekir.

Yeni çekim sınamasında `--exclude` ile önceki kaynakların SHA-256 dizisini verin. Aynı içeriğin farklı adları, yinelenen kaynaklar ve geçmiş başvurular reddedilir. Dosya özeti tek başına başka bir kodlamayı yakalamaz. Ayrıca iş kimliği, türevler, komşu kare dizileri, kırpma ve ayna görüntülerini denetleyin. Ortak kaynaklı kısa aralıkları yeni çekim sayılarından ayırın. Özel dizinlerdeki girdileri ve model sürümlerini sabitleyin. Beklenen kararları ayrı tutun. Her tahminin iki turunu ve kaynak özetini doğrulayıp çıktıları sabitledikten sonra bağımsız gözlemleri açın. Ölçüm, görsel oy birliği ve sonuç ayrı değerlendirilir. Yalnız doğru kişi, olay ve zamanla örtüşen bir bulgu isabet sayılır. Çekimser sonuçlar ve yanlış uyarılar ayrıca raporlanır.

Kısa denetim hedefini özgün istem ve geçerli sahne sürümüyle karşılaştırın. Görüntüyü izleyen bağımsız değerlendiriciye ilk oylamayı, proje geçmişini ve önceki kararı göstermeyin. Girdi metni yanlışsa özgün gözlemi saklayın ve ilgili ölçütü gerekçesiyle kapsam dışında tutun. Aynı çekimde başka bir ölçütün kusuru görünüyorsa o bulguyu koruyun. Tüm çekim, tekil kusur, yanıt verilmeyen kontrol ve aynı kaynaktan ayrılan ek aralık için paydaları karıştırmayın.

### Yeni çekimlerin otomatik sınanması

[Yerel izleyici](../araclar/agent_watch.py) Mac'teki sonuç dizinini okur. Sağlayıcıya bağlanmaz, indirme yapmaz ve üretim başlatmaz. Arşive aktarma ayrı çalışır. Sonuçlar proje veritabanına veya onay listesine yazılmaz.

1. [Dinleyici](../araclar/agent_watch_events.py) kullanıcı oturumunda başlar. Arşiv makbuzları, sonuç görünümü, özel bölge ve etiket dizinleri değişince kısa bir beklemeden sonra yeniden tarar. Değişiklik gelmese de 900 saniye sonra kontrol eder. Mac uyurken çalışması beklenmez. Dizin değişikliği için dosyayı geçici bir addan atomik olarak taşıyın. Aynı dosyaya yazılan güncellemeler bir sonraki taramaya kalabilir.
2. Yerel makbuz sonuç diziniyle eşleşmelidir. Salt günlük makbuz, birden çok plan veya çekim, uyuşmazlık, önceki inceleme, kurgu kaynağı, ses denemesi veya eksik istem özeti yeni ölçüme giremez. Aynı dosya özeti, iş veya aynı istemden kardeş üretim bağımsız sayılmaz. Kapsam yapım, çalışma ve planla belirlenir. Çalışması olmayan eski prova yalnız aynı kapsamdaki kuralla eşleşir.
3. Kaynağın tamamı doğrulanır. [Görüntü denetimi](../araclar/agent_novelty.py) özgün ve aynalanmış kareleri hem önceki arşivle hem de kaydedilmiş denemelerle karşılaştırır. Örtüşme veya yetersiz görsel ayrım varsa bağımsız ölçüm yapılmaz. Ağır kırpma veya baştan çizilmiş türevler kaçabilir. Bağımsız kaynak geçmişi ayrıca korunmalıdır.
4. [Ölçüm](../araclar/agent_watch_cases.py) önceden belirlenmiş yakın plan veya nesne yaklaşmasıyla sınırlıdır. Başlangıç yerleşimi korunmuşsa işaretler yeni ilk kareye aktarılır. Belirsiz eşleşme incelemeye ayrılır. Yeni çekimlerde yalnız 4–600 karelik tam kaynaklar alınır. Daha uzun çekimden kesit çıkarıp bağımsız örnek üretmeyin.
5. Tahmin, kaynak, iş, hız, aralık, yerleşim, kod özeti ve kaynak imzası birlikte yerel SQLite defterine kaydedilir. Tahmin kaydı sabitlenmeden etiket açılmaz. Eşleşme değişirse önceki tahminle puan verilmez. Yakın planın incelemesinde ve izleyicide aynı [zaman ölçümü](../araclar/agent_timing.py) kullanılır. Ağız açıklığı, görünür hareket ve durağan biçim ayrı kaydedilir.
6. Bağımsız gözlem gelince aynı tahminle otomatik karşılaştırılır. Etiketsiz sonuç başarı sayılmaz. Belirsiz etiketler, değişen etiketler ve çelişkiler doğrulanmış sonuç toplamından çıkarılır. İşaret, çekimserlik, kaçırma ve yanlış uyarı ayrıdır. Zaman farkı ölçüm eksi başvuru karesidir. Tam isabet, üç kare içinde kalma, daha büyük sapma ve ölçüm yokluğu ayrı tutulur. Son karar her zaman yönetmendedir.

#### Dudak hareketini okuma

Mac'teki [yüz ölçümü](../araclar/agent_faces.swift) dudakların iç açıklığını yüz genişliğine oranlar. Daralma anını belirlemek için açıklığın 10. ve 95. yüzdelikleri arasındaki fark en az 0,025 olmalıdır. Alt düzeyden bu farkın yüzde 40'ı kadar yukarıdaki eşiğin altına son kalıcı geçiş `low_aperture` alanıdır. Ağız bu sırada biçim değiştirmeyi sürdürebilir. Son bekleme aralığındaki 10. yüzdelik hâlâ 0,025 veya üstündeyse karar verilmez.

Dudaklar hafif aralıkken de hareket durabilir. Bu yüzden [açıklık denetimi](../araclar/agent_lip_rest.py) son çeyrek saniyeyi (en az dört kare) aynı çekimdeki daha dar bir aralıkla karşılaştırır. İki aralık eşit uzunluktadır ve örtüşmez. Önceki aralıklar arasında 90. yüzdeliği en düşük olan seçilir. Son aralığın 10. yüzdeliği bu değeri hem yüz genişliğinin en az %0,5'i kadar hem de ölçüm gürültüsünün en az üç katı kadar aşarsa sonuç `slight_opening` olur. Gürültü tahmini iki aralıktan daha değişken olanın ortanca mutlak sapmasının 1,4826 katıdır.

Bu durumda `signal.state` değeri `uncertain` olur. Hareketin bitişi ve gözlerin yükselişi için kare atanmaz. `opening_check.reference` ve `opening_check.ending` kaynakta sıfırdan başlayan, son karesi hariç aralıkları verir. Yerel rapor iki aralığın ilk ve son dahil karelerini gösterir. `reference_high`, `ending_low` ve `margin` yüz genişliğine oranlardır. Bu karşılaştırma için her karede ağız bölgesiyle tek bir yüz eşleşmelidir. Çekim boyunca aynı ölçüde aralık kalan bir ağzı daha dar bir örnek olmadan bu yöntemle ayırt etmek mümkün olmayabilir. Eşik altında kalmak kapanış kanıtı değildir.

| Alan | Yorum |
| --- | --- |
| `closure` | Ardışık karelerde görülen son belirgin dudak hareketinin ulaştığı kare. Konuşmanın bittiğini kanıtlamaz. |
| `shape_rest` | [Biçim denetiminde](../araclar/agent_lip_rest.py) son değişimin ardından durağan kalan ilk kare. Dudak bölgesinin takip eden karelerin ortanca görüntüsüyle benzerliği sabit yüz ayrıntısıyla karşılaştırılır. İki yöntem aynı hizalamayı kullanır. Birbirlerinin sonucuna göre zaman seçmezler. |
| `pause` | Doğrulanmış ikinci hareketten önceki duraklama. İlk kare dahil, son sınır hariçtir. Son sınır, yeniden açılmanın ilk karesidir. |
| `sensor_delta` | Eski kayıtlarla uyumlu hareket eksi daralma aralığı. Tek başına zamanlama hatası değildir. |
| `shape_delta` | Hareket eksi durağan biçim. Mutlak fark üç kareyi geçerse inceleme gerekir. |
| `settling`, `rise_gap_frames` | Hareket ve durağan biçim kareleri arasındaki aralık ile her iki uçtan gözlerin ilk ortak yükselişine kadar geçen en az ve en çok kare. Yarım saniye sınırı arada kalırsa karar verilmez. |
| `cross_check`, `mouth_reason` | Denetimin durumu ve nedeni. Daralmadan sonra değişim sürüyorsa iki işaret ayrılır. Belirgin ara, geç daralma, çözülemeyen biçim veya açık kalan ağız incelemeye gider. Eski sabit tahminler tekrar yazılmaz. |

**Duraklamadan sonra küçük bir hareket.** Dudaklar önce durup yeniden açıldığında gözlerin tepkisi son belirgin hareketten ölçülür. Biçim denetimi, son durağan görüntüyle eşleşen önceki beklemeyi ve aradaki değişimi sabit bir yüz ayrıntısıyla karşılaştırır. İlk ve son sabit kareler arasındaki süre 0,15 saniyeyi geçiyor ancak 0,40 saniyeye ulaşmıyorsa `short_hold` ile ek inceleme istenir. Bunlar görünür hareketi sınıflandıran mühendislik eşikleridir. Oyuncunun amaçladığı ritmi belirlemezler.

En az 0,40 saniye süren bir beklemeden sonra, açıklık gürültüyü aşarak artıp aynı düzeye dönüyorsa `resumed_motion` kaydedilir. Açıklık değişmeden de dudakların iki ucu karşıt yönlerde hareket edebilir (`resumed_width`) veya üst ve alt sınırlar birlikte yer değiştirebilir (`resumed_position`). Bu denetimlerde görüntü içinde sınırları seçilebilen koyu bir bant, iki kenarın birlikte hareketi ve başlangıç biçimine geri dönüş aranır. Tek taraflı bir sıçrama yeterli değildir. Belirsiz hareketler incelemede kalır. Doğrulanan duraklama ile hareketin yeniden başladığı kare yerel raporda görünür.

**İnce kenar hareketleri.** Yatay değişim çok az pikseli etkilediğinde iki köşenin birbirine yaklaşması veya uzaklaşması ayrıca izlenir. Hareketin ardından genişliğin sabit kalması gerekir. Gözde koyu bir ayrıntı bütün karelerde belirginse ilk dikey değişim için bu ayrıntının merkezi de kullanılır. Bu iki ölçüm birbirinin zamanına göre ayarlanmaz. Hareketin sonu ile durağan biçim arasında üç kareden fazla fark varsa veya gecikme kararı seçilen uca göre değişiyorsa inceleme sürer.

`within_3` iki hareket ölçümünün uyuştuğunu belirtir. Açıklığın sıfıra indiği, sesle eşleşme veya yönetmen onayı anlamına gelmez. Denetim için planın sonundaki sessiz bölüm ve ardından gelen tepki birlikte incelenmelidir.

#### Özel çalışma dizini

`$ROOT` Studio verilerini barındıran mutlak yerel dizindir. Yönetici bir kez `validation-watch/` altında yalnız hesap sahibine açık (0700) bir dizin, `labels/`, `scopes/`, `policy.json` ve başvuru dizilerini hazırlar. Medya ve bu dosyaların hiçbiri Git'e girmez.

- `policy.json` içindeki `banks` her yerel ad için `<ad>.npz` dosyasının SHA-256 değerini taşır. Dosyada `features` her kaynağın tüm karelerinin 18×32 gri ton özetlerini sırayla içerir (N×576 float32). `ends` her kaynağın hariç bitiş indislerini tutar (int64). `sources`, `jobs` ve `prompts` önceki tüm dosya, iş ve istem özetlerini kapsar. `templates` her biri korumalı başvuruya bağlı `Rule` kayıtlarıdır. İlk arşiv kapsanmıyorsa kurulum durur. Defter kaybolursa kurulu hizmet yeni defter açmaz.
- `scopes/<sha256>.json` bir ilk kareyi elle işaretlemek için isteğe bağlıdır. `project, work, plan, sha256, view` alanlarını kullanın. `view` yukarıdaki `timing` veya `approach` biçimindedir. Bir tahmini gördükten sonra aynı örneği başka bölgelerle tekrar puanlamayın.
- `labels/<sha256>.json` içinde `sha256, job_key, kind, independent, expected` gerekir. Tahmine bakmadan yapılan incelemede `independent=true` belirtilir. Bu bir gözlemci beyanıdır. Zaman için `delayed` veya `on_time` yanında sıfırdan başlayan `closure` ve `rise` kareleri gerekir. Yarım saniye ve üstü gecikmedir. Yaklaşma için `absent` veya `normal` seçilir. Karar verilemiyorsa her iki ölçümde de `unclear` seçin ve kare alanlarını boş bırakın. Etiket hiçbir yetki vermez.
- `Status.html` yerel özet, `status.json` makinece okunabilir rapor, `ledger.sqlite` asıl geçmiş kaydıdır. Arşiv dizini, etiketler, bölge ve defter yalnız bu Mac'te tutulur. Son tarama zamanı eskiyse dinleyiciyi ve tek tarama komutunu kontrol edin.

#### Mac hizmeti

Hazır Python ortamında NumPy ve uygulama bağımlılıkları, yerel FFmpeg ve ffprobe gerekir. İlk kurulumda doğrulanmış özel ilke özetini `PIN` olarak kullanın. `--initialize` yalnız boş kurulum içindir. Kurulu defterde bu seçeneği kullanmayın.

```sh
.venv/bin/python -B -m araclar.agent_watch --root "$ROOT" --pin "$PIN" --initialize
.venv/bin/python -B -m araclar.agent_watch --root "$ROOT" --pin "$PIN"
```

[Kurulum aracı](../araclar/agent_watch_service.py) yalnız gerekli kodu ve kurulu bağımlılıkları özel çalışma dizinine kopyalar. Kayıtlı ilkeyle bir tarama yapar ve hizmet tanımının yolunu döndürür. `PYTHON` Mac'teki uyumlu bağımsız Python yorumlayıcısının mutlak yoludur. Kod güncellenince aynı arşiv ve defterle yeni sürümü hazırlayın. Yalnız bu hizmetin önceden oluşturulmuş tanımını değiştirin.

```sh
NAME=com.pictal.studio.validation
DOMAIN="gui/$(id -u)"
FILE="$HOME/Library/LaunchAgents/$NAME.plist"
BUNDLE=$(.venv/bin/python -B -m araclar.agent_watch_service --root "$ROOT" --python "$PYTHON")
plutil -lint "$BUNDLE"
test ! -e "$FILE" && install -m 600 "$BUNDLE" "$FILE" && launchctl bootstrap "$DOMAIN" "$FILE"
launchctl print "$DOMAIN/$NAME"
```

Durdurmak için `launchctl bootout "$DOMAIN/$NAME"` kullanın. Sonraki oturumda da çalışmaması için yalnız ilgili plist dosyasını LaunchAgents dışına taşıyın. Defteri ve başvuru dosyalarını saklayın.

## Pilot onay listesi

[Bağlı paneli salt okunur doğrulama](PILOT.md#bağlı-paneli-salt-okunur-doğrulama) Mac üzerinde özel bir inceleme dosyası oluşturur. Studio'nun aşağıdaki görünümleri yalnızca yerel verileri okur. İnceleme dosyası çalışma anındaki panel denetiminin yerine geçmez.

| Arayüz | Yerel okuma |
| --- | --- |
| Studio | [Pre-production Review](http://127.0.0.1:8777/#work=demo-D01-S04) → **Pilot approval checklist** |
| HTTP | Geçerli oturum başlığıyla `GET /api/routes?view=preparation` |
| CLI | `node clients/pictal.mjs routes --view preparation` |
| MCP | `pictal_routes` ve `{"view":"preparation"}` |

İstemciler, PILOT480 v2 kimliğini ve sıralı istek özetlerini Studio'dan okunan aynı taslakla karşılaştırır. Teklif, anahtar limiti, bütçe veya onay alanlarını dışarıdan giremezsiniz. Yenileme ayrı bir [yerel denetimdir](PILOT.md#pilot-teklifleri-ve-insan-incelemesi).

- `review=awaiting_human_review` yalnız eşleşen yerel v2 kopyasının durumudur. 13.2 kapsamında etkin üretim ve harcama sıfırdır. 16.5 uyarınca bütçe değişirse yeni inceleme gerekir. `release=unverified` her zaman ayrı kalır. Rapor paneli sorgulamaz.
- `access` değeri `unlimited`, `model_list` veya `catalog_key` olabilir. Sonuncusu Loopling'in tüm modelleri kapsayan anahtar kuralı, doğrulanmış hesap ve erişilebilir model kartına dayanır. Kapasite ve limit ayrıca doğrulanmalıdır.
- `zero_credit_quote` tam istek için sıfır kredilik okumadır. `public_estimate` Brioi genel tahminiyle hesap tarifesinin eşleştiğini gösterir. `account_rate` yalnız hesap tarifesidir. Ücretli satırlar bağlayıcı bir işlem teklifi vermez.
- `required_headroom_usd` her anahtarda bulunması gereken tutarı ayrı ayrı yukarı tam sente yuvarlar. `limit=insufficient` son kontrolde kalan tutarın tarifeyi karşılamadığını gösterir. `unverified` yeterli limit anlamına gelmez. Limitler değişmez.
- `total_usd` ve `headroom_usd` yalnız ilk denemede sıfır kredi teklifi ve diğer iki denemede hesap tarifesi varsa döner. İlk toplam hesap tarifelerini, ikincisi anahtar bazında yuvarlanmış limit gereksinimlerini toplar. Güncel olmayan raporda tüm erişim ve fiyat iddiaları kaldırılır. Sayfa açıkken de süre dolunca bu bilgiler gizlenir.

## Pilotun son bağlantı denetimi

| Arayüz | Yerel okuma |
| --- | --- |
| HTTP | Geçerli oturum başlığıyla `GET /api/routes?view=access` |
| CLI | `node clients/pictal.mjs routes --view access` |
| MCP | `pictal_routes` ve `{"view":"access"}` |

Gövdede, sorguda veya araç girdisinde ek alan kabul edilmez. Bu çağrı dış bağlantı açmaz. [Yenileme](PILOT.md#salt-okunur-sağlayıcı-denetimi) aynı veri dizininde bağımsız bir komutla yapılır. Studio içindeki [pilot başvurusunda](http://127.0.0.1:8777/#work=demo-D01-S04) **Provider access and pricing** ve **Why live generation is blocked** bölümlerini açın. Güncel kaydı okumak için bölümü yeniden açabilirsiniz.

- `pilot_id` değerini taslakla karşılaştırın. `state=fresh` kaydın son 15 dakika içinde alındığını gösterir. Her sağlayıcının `access` ve `catalog` değerlerini ayrıca okuyun. `stale` ve `unavailable` durumunda fiyat ve yetki gösterilmez.
- CLI ve MCP, güncel kaydın kimliğini aynı Studio sunucusundan okudukları doğrulanmış taslakla karşılaştırır. Eşleşmeyen güncel rapor reddedilir.
- İsteğe bağlı `cap_blocked` alanı yalnız [limit karşılaştırmasında](PILOT.md#anahtar-limitlerini-ücretle-karşılaştırma) ücreti karşılayamadığı saptanan sağlayıcıları listeler. Alanın eksik olması yeterli limit veya izin anlamına gelmez. Kayıt süresi dolunca bu liste de kaldırılır.
- `verified` Higgsfield için tam pilotun Unlimited kapsamını, Brioi için hesabın model listesini belirtir. Loopling'de `authenticated` yalnız hesabı doğrular. `unverified` ve `denied` ayrı sonuçlardır.
- `price_scope=account_rate` seçilen Brioi grubu veya doğrulanmış Loopling hesap kademesi için hesaplanan tutardır. Hesaba özel tarife bile işlem teklifi ve harcama izni sağlamaz.
- `price_scope=public` yalnız beş saniyelik denemenin genel USD tarifesidir. `price_usd=null` ücretsiz demek değildir. Bu değerler taslaktaki sentetik tutarları, iş kuyruğunu ve kararları değiştirmez.

### Bağlı MCP istemcisinden okuma

Güvenilir yerel istemci her denetim için yeni bir [okuyucu](../clients/pilot-reads.mjs) oluşturur. Bu istemci, Studio'nun yerel MCP sunucusundan bağımsızdır. Mevcut yetkili bağlantılarını kullanır. Oturum açmaz, erişim bilgilerini taşımaz ve sağlayıcının ham yanıtını kaydetmez.

```js
import {createPilotReader} from './clients/pilot-reads.mjs'

const panelRead = createPilotReader('panel', request => panelClient.callTool(request))
const modelRead = createPilotReader('higgsfield', request => higgsfieldClient.callTool(request))
```

- `backend.pilot_mapping --report` sürecinin standart çıktısında `tool` içeren satırları sırayla ayrıştırıp `await panelRead(message)` çağrısına verin. Yalnız kapsamı sabit durum, çalışma listesi, durum dizisi kabul edilir.
- `backend.provider_checks --refresh --account --higgsfield-stdio` için aynı şekilde `await modelRead(message)` kullanın. Yalnız ilgili modeli ve ardından hesap kapsamını okur. Brioi ve Loopling sabit GET okumalarını Python tarafı yapar.
- Her dönüşü ilgili sürecin standart girdisine tek satır JSON olarak yazın. `tool` içermeyen son satır rapordur. Çıkış kodu 2 ise eksik denetimi koruyun. Kod 3 ise yetersiz limit engelini koruyun. Yanıtları tekrar oynatmayın. İki raporun `pilot_id` değerlerini ve `expected.takes` özetlerini geçerli `draft` ile karşılaştırın. Bir eşleşme yeni yetki oluşturmaz.

## HTTP API

Tüm örnekler çalışan yerel hizmeti kullanır. Her istemci geçerli bir UUID değerini `X-Session-Id` başlığıyla göndermelidir. Bu başlık kullanıcı kimlik doğrulaması sağlamaz. Hizmeti dış ağa açmayın.

```bash
base=http://127.0.0.1:8777
session_id=$(uuidgen)
curl --noproxy '*' -fsS -H "X-Session-Id: $session_id" "$base/api/v1/productions"
curl --noproxy '*' -fsS -H "X-Session-Id: $session_id" "$base/api/v1/shot-checks"
curl --noproxy '*' -fsS -H "X-Session-Id: $session_id" "$base/api/v1/openapi.json"
```

| CLI | MCP | HTTP |
| --- | --- | --- |
| `productions` | `pictal_productions` | GET `/api/v1/productions` |
| `shot-checks` | `pictal_shot_checks` | GET `/api/v1/shot-checks` |
| `shot-detail` | `pictal_shot_detail` | GET `/api/library/{project}/{work}/clips/{clip}/storyboard/preflight?review_key=…` |
| `takes` | `pictal_takes` | GET `/api/v1/takes?project=…&work=…` |
| `comparisons` | `pictal_comparisons` | GET `/api/v1/comparisons?project=…&work=…` |
| `rules` | `pictal_rules` | GET `/api/rules`. Kimlik filtresi istemcide uygulanır |
| `routes` | `pictal_routes` | GET `/api/routes`. Yalnız çevrimdışı seçenekler |
| `collected` | `pictal_collected` | GET `/api/collected` |
| `pilot-videos` | `pictal_pilot_videos` | GET `/api/pilot/videos` |
| `pilot-rehearsal` | `pictal_pilot_rehearsal` | GET `/api/pilot/rehearsal` |
| `save-brief` | `pictal_save_brief` | POST `/api/library/{project}/{work}/clips/{clip}/storyboard` |
| `add-finding` | `pictal_add_finding` | POST `/api/library/{project}/{work}/clips/{clip}/continuity` |

Sorgu sırası `project`, `work`, `clip` şeklindedir. Bir alt düzey için üst düzeyler zorunludur. Üçü de boşsa tüm yapımlar taranır. Katalog listesindeki `review_key` medya ve işaret sürümüne bağlıdır. Deneme sorgusu `provider`, `offset`, `limit` alır. `next_offset` boş olduğunda liste biter. Ayar özeti ortak istemi, özel istemi ve inceleme metnini döndürmez.

## Sonuçları yorumlama

- `basis=marker_ranges` her işaretten bir sonraki işarete veya klip sonuna kadar olan aralığı ifade eder. `frame` sıfır tabanlı başlangıçtır. `end_exclusive` aralığa girmez. İşaretler bir bölüm, geçiş veya inceleme noktası olabilir.
- `timing_group` yalnız aynı çalışmadaki kare hızı, uzunluk ve işaret konumlarını karşılaştırır. Bu sayı kalıcı kimlik değildir. Farklı kurgulardaki aralıkları benzersiz plan sayısı olarak toplamayın.
- `unmarked_edits` ikiden az işaretli, deneme olmayan kaynak sayısıdır. `unmarked_frames` ilk işaretten önceki kareleri belirtir. `state=unavailable` ve `checks=null` kaynağın kontrol edilemediğini gösterir.
- `missing_briefs` kaydı olmayan aralıkları, `partial_briefs` en son sürümünde eksik alan bulunan aralıkları sayar. `cuts` ardışık işaretler arasındaki bağlantı sayısıdır. `missing_handoffs` önceki kapanış veya sonraki açılış notu eksik olan bağlantıları sayar. `blockers` açık bulguların alt kümesidir. Boş bulgu listesi insan incelemesini kanıtlamaz.
- `panel=unchecked` panelin sorgulanmadığını gösterir. `allowed=false` kalır. Katalogdaki kabul veya prova durumu değiştirilmez.

## MCP kurulumu

Bu bölüm yalnız güvenilen yerel arşiv istemcisi içindir. ChatGPT için [sınırlı profili](DESKTOP_MVP.md#ilk-bağlantı) kullanın.

```bash
(cd clients && npm ci --offline --ignore-scripts --no-audit --no-fund)
node clients/mcp.mjs
```

İlk komut hazırlanmış npm önbelleği kullanır. İkinci komut stdio üzerinde bir MCP istemcisi bekler. Ayrı bir ağ dinleyicisi açmaz. Aşağıdaki örnekte mutlak yolları kendi kurulumunuza göre belirtin. Yalnız çıktıların bu Mac’te kalacağı güvenilir yerel bir istemci kullanın. Yerel sunucuyu bir bulut istemcisine bağlamak, dönen bilgilerin dışarı taşınmasına yol açabilir.

```json
{
  "mcpServers": {
    "pictal": {
      "command": "/absolute/path/to/node",
      "args": ["/absolute/path/to/film-agency-dev/clients/mcp.mjs"],
      "env": {"PICTAL_PORT": "8777"}
    }
  }
}
```

Varsayılan on bir araç salt okunurdur. Üç ek aracı açmak için MCP sürecine açıkça `--allow-local-writes` ekleyin. CLI bu seçeneği her yazma komutunda ayrıca ister. Sunucu gerçek medya taşımaya veya çekim başlatmaya izin vermez.

## İsteğe bağlı yerel kayıt

CLI özel içerikleri yalnız standart girdiden okur. Girdi, MCP araç parametreleriyle aynıdır. `project`, `work`, `clip` alanları HTTP yoluna yerleşir. Kalan alanlar JSON gövdesidir. `request_id` değişiklik başına yeni bir UUID olmalıdır.

- `save-brief` için `review_key`, `frame`, `base_version`, `intent`, `entry`, `exit`, `camera`, `lighting`, `continuity` gerekir. İlk kayıt için taban sürüm 0, değişiklikte mevcut sürüm numarasıdır. Bu işlem tam sürüm kaydeder. Boş metinler eksik alan olarak gösterilir. Referans kullanıyorsanız aynı çalışmadaki `take_id` ve `take_key` değerlerini birlikte verin.
- `add-finding` için `review_key`, `cut_frame`, `severity`, `owner` ve `observation` gerekir. Kare iki işaretli aralığı ayıran ikinci başlangıç olmalıdır. Önem seçenekleri `note`, `minor`, `major` ve `blocker` değerleridir. Kayda bir sorumlu yazmak bildirim göndermez.
- İstemciler yalnız işlem makbuzu döndürür. Aynı kimlikle değişik içerik, eski referans veya güncel olmayan taban sürümünde 409 sonucu alınır. Doğru sürümü yeniden inceleyin. Kaydı otomatik olarak yeni sürüm üzerine taşımayın.

```bash
node clients/pictal.mjs save-brief --allow-local-writes < "$BRIEF_JSON"
node clients/pictal.mjs add-finding --allow-local-writes < "$FINDING_JSON"
```

## Arşivden ilk plan sürümü ve çekim sonrası inceleme

Yalnızca yerel operatör, dışarıya açılmayan uygulama sürecinde özel bir JSON dosyasını standart girdiden okuyabilir. Varsayılan prova aynı işlemleri bir PostgreSQL işleminde dener ve geri alır. Uygulamadan önce yerel veritabanının yedeğini doğrulayın. Dosyayı ve medya yollarını kod dizininin dışında tutun.

```bash
docker compose exec -T app python -B -m backend.reconstruct < "$PRIVATE_MANIFEST"
docker compose exec -T app python -B -m backend.reconstruct --apply < "$PRIVATE_MANIFEST"
```

- `rows` dizisinde her satır bir `save-brief` girdisini, `end_exclusive` değerini ve `archive` nesnesini taşır. Yalnız `base_version=0` kabul edilir. İşaret ve bitiş, kurgu anahtarı, kaynak dosyası, seçili deneme ve adayların çalışma kapsamı denetlenir. Aynı UUID ile aynı kayıt tekrarlandığında kopya üretilmez. Tek satırda çakışma tüm işlemi geri alır. Yeni notlar panodan ayrı sürüm olarak kaydedilir.
- `archive.evidence` boş olmayan kaynak listesi, `feedback` yönetmen geri bildirimlerinden türetilen inceleme soruları, `review` açık sorular, `candidates` ise her biri `take_id` ve `take_key` içeren seçeneklerdir. Adaylar inceleme gerekçesi ister. Yalnız ses karşılaştırmaları için `purpose=voice` kullanılır. Varsayılan `picture` seçeneğidir. Otomatik olarak seçilmez. Kaynak eşleşmesi tek bir alt planı veya bir katmanı kapsıyorsa bunu kanıta yazın. Geçmiş kararlar güncel yetki vermez.
- `archive.signals` ölçüm yoksa null, aksi halde `kind`, `frame`, `through` içeren listedir. Son kare dahildir. İlk karenin ait olduğu aralıkta gösterilir. İşaretlenmeyen başlangıçlar aralıklara taşınmaz. Yerel makinede `backend.after_cut.scan(path, edit)` FFmpeg ile dosya özeti ve kare sayısını denetleyip ölçümleri üretir. Özel dosyayı hazırlayan kişi ölçümleri doğru kurgu anahtarı ile eşler. İçe aktarıcı yeniden görüntü çözmez.
- 160 × 90 gri görüntüde iki tarafta en az ikişer karanlık sütunun (≤10/255) on kare süren değişimi `framing`, ardışık örneklerin ortalama mutlak farkı yarım saniye boyunca ≤0,55 olduğunda `hold` işareti çıkar. En az 25 seviyelik iki sıçramanın arasında önceki görüntüye 6 seviyeden yakın dönüş `flash` işaretidir. 32 ve üzeri farklar, işaretten bir kareden uzaktaysa `internal_change`, araları 2 kare ile 0,6 saniye arasındaysa `short_interval` olarak incelenir. Efekt, kararma, ağır hareket ve geçişler de eşiklere ulaşabilir. Sonuçlar inceleme noktalarıdır.
- `shot-checks` ve `shot-detail` ile MCP karşılıklarında `after_cut` sayıları ve ayrıntıda ilk sürümün konu başlıkları ile kare ölçümleri bulunur. Konular geri bildirimdeki Türkçe ve İngilizce sözcüklerle seçilir. Eşleşme, anlamsal kusur veya kalite kararı vermez. Yerel panoda ilk kaydın kaynakları ve soruları sonradan değişen notlardan ayrı tutulur. Özel metinler programatik kontrol özetlerine girmez.

## Çekim sonrası ikinci tarama

Yerel makinede FFmpeg ve FFprobe ile çalışır. Tarayıcı dosya yolu kabul etmez. Yerel operatör yalnızca güvenilir kendi dosyalarını seçer. Özgün planlar ve ilk tarama korunur.

```bash
umask 077
.venv/bin/python -B -m backend.review_scan < "$PRIVATE_SPEC" > "$PRIVATE_RESULT"
```

- JSON girdisinde `catalog` ve `video` yerel dosya yollarıdır. `project`, `work`, `clip`, `review_key` ve `context` zorunludur. Anahtar, güncel katalog ve aralıkları bağlar. Kaynak boyutu, SHA-256 ve çözülen kare sayısı doğrulanır. `context` boş nesne ise yalnız görüntü ölçülür. Harici belgelerin ilgili sürüme ait olduğunu veri hazırlayan kişi doğrular.
- Çıktı yalnız başarılı komut sonrasında özel kitaplığın `reviews/analysis/<review_key>.json` konumuna atomik olarak taşınır. Aynı isimli eski raporu ayrı tutun. Uygulama bu dizini salt okunur açar. Geçersiz dosya veya değişmiş deneme varsa rapor kullanılamaz. Eksik rapor ve ölçülmemiş kanal olumlu sonuç sayılmaz.
- API, CLI ve MCP üzerinden `shot-checks` kurgu başına ikinci tarama sayısını, `shot-detail` ise `analysis` altında tüm kareleri ve karşılaştırma durumlarını döndürür. İlk işaret öncesi de ölçülür. Kaynak ve yönetmen notları yalnız yerel çekim panosunda gösterilir. İlk sürümdeki `after_cut` kaydı bağımsız kalır.
- 160 × 90 gri görüntüde değişim eşiği 8/255 ile iki taraftaki dört adımın daha hareketli olanının ortancasının 2,5 katından büyük olanıdır. Tek karelik parlaklık değişimi ve en az on kare süren dar simetrik kenarlar ayrıca incelenir. Geçiş, hızlı hareket ve kasıtlı efekt için insan yorumu gerekir.

`context` içindeki alanların hepsi isteğe bağlıdır. Kareler sıfırdan başlar. Girdi aralıklarının bitişi dışarıda, sonuçtaki `through` içeridedir. Eşikler yerel inceleme tercihidir.

| Alan | Kaynak ve kapsam |
| --- | --- |
| `plates` | Kaynak defterinden sıralı `frame, end_exclusive, height`. Birden fazla belirsiz katman varsa yükseklik null. Kısa kaynak yüksekliği tek başına netlik kusuru göstermez. |
| `captions` | Altyazı kayıtlarında `start, end` saniye ve `text`. Saniyede 17 karakter, satırda 42 karakter, örtüşme ve süre aşımı denetlenir. |
| `lower_edges` | Aynı görüntünün temiz ve yazılı kopyalarının karşılaştırılmasından her kare için son farklı satır. Görüntü yüksekliğinin %1’i kadar aşağı inen altyazılar incelemeye ayrılır. |
| `voice` | Ayrı konuşma kanalından, her altyazı için birden başlayan `cue`, kare cinsinden `start, end, first_active, end_active_exclusive` ve isteğe bağlı `margin_db`. Erken ses ve fonla 3 dB’den az fark dinleme gerektirir. Sözcük ve dudak eşleşmesi ölçülmez. |
| `audio_actions` | Görüntüden doğrulanan kare numaraları. Önceki ve sonraki çeyrek saniyede kare başına özgün kanal RMS düzeylerinin ortanca farkı alınır. Aynı başlangıç zamanı ve kare başına tam örnek sayısı gerekir. |
| `ramps` | Görülen `action_start, action_settled` ve kayıtlı otomasyonun `ramp_seconds` başlangıcı. Bitişten bir kareden daha geç başlangıç işaretlenir. Miksten otomasyon zamanı çıkarılmaz. |
| `rehearsals` | Her satırda `take_id, take_key, frame, guide_frames` ve isteğe bağlı ham deneme kareleri `speech_in, speech_out, action_out`. Eşit kare hızı gerekir. Baştan kırpma riski ve hiçbir konumda sığmayan replik ayrıdır. Planlı ses köprüleri korunur. |
| `comparisons` | Geçmiş geri bildirimle yapılan özel karşılaştırmalar için `frame, source, feedback, observed, status, next`. Durumlar `present`, `resolved`, `review`, `version_gap`. Kayıtlar uzman gözlemidir. Onay mekanizmasına aktarılmaz. |

## Yönetmen notlarıyla süreklilik

`shot-checks` içindeki kurguya bağlı `semantic` özeti ve `shot-detail` içindeki `semantic.summary` aynı sayıları verir. Yerel CLI, MCP ve API aynı okuma işlevini kullanır. Bir ek dosya yoksa ölçüm de yoktur. Bozuk dosya, eksik örnek, farklı işaret dizisi veya sürüm uyuşmazlığı `unavailable` döndürür. Metin, kişi adları ve gözlem değerleri yalnızca yerel çekim panosunda açılır. Bunlar başvuru, yaratıcı kabul veya çekim izni değildir.

1. Operatörün çevrimdışı ortamında uygulama bağımlılıkları, FFmpeg, NumPy ve ONNX Runtime gerekir. Denenen ek sürümler 2.2.6 ve 1.22.0. Model ve video indirilmez. Uygulama imajına model kurulmaz.
2. `python -B -m backend.semantic_scan` tek bir yerel JSON nesnesini standart girdiden alır. Önceki taramadaki `project`, `work`, `clip`, `review_key`, `catalog` ve `video` alanlarına `model` (yerel, ham çıkışlı 640 × 640 YOLOX-s ONNX) ve `model_sha256` ekleyin. İsteğe bağlı `analysis` aynı kurguya bağlı ikinci tarama dosyasının yoludur. `cases` ve `probes` bağımsız listelerdir. Komut çıktısını kod kökünün dışında, yalnızca sahibi okuyabilecek şekilde saklayın. Başarılı doğrulamadan sonra kitaplıktaki `reviews/semantic/<review_key>.json` dosyasını kullanın. Var olan dosyayı ezmeyin.
3. Her `cases` kaydı `subject`, `kind`, `source`, `feedback`, `points`, `observed`, `next` içerir. Türler `presence`, `count`, `identity`, `wardrobe`, `position`, `direction`, `gaze`, `contact`, `ownership`, `action`. Kaynak ve beklenen durum, yönetmenin ilgili sürümde geçerli yönlendirmesine göre elle işaretlenir. Örneğin aşağıdaki yön değişimi bilinçli bir el değiştirmedir.

```json
[
  {"frame":18,"expected":"courier","actual":"courier","visibility":"clear"},
  {"frame":30,"expected":"guest","actual":"guest","visibility":"clear"}
]
```

İki ile 24 gözlem sıralı, sıfır tabanlı ve aynı kurguya ait olmalıdır. Her noktada aynı anlam için aynı kısa değeri kullanın. `clear` doğrudan okunabilen değer ister. `offscreen`, `occluded`, `ambiguous` ve `version_gap` için `actual` daima `null` olmalıdır. Görüntüden anlaşılamayan bir kaydı yok saymayın. `version_gap` farklı sürüm, `conflict` beklenenden farklı gözlem, `review` eksik kanıt, `consistent` yalnız işaretli karelerde uyum demektir. Aynı sırayla öncelik uygulanır. Her noktanın bağımsız sonucu da korunur.

- Nesne algılaması her aralıkta baştan ve sondan üçer kare ile orta kareyi örnekler. `samples` benzersiz kare sayısıdır. `boundaries` işaretler ile bildirilen görüntü değişimlerinin birleşimidir. `tested` her iki yanında en az on kare bulunan sınırlardır. `changes` iki taraftaki medyan görünür sayının farklı olduğu sınıfları sayar. `candidates` sabit görsel dayanak, yeterli ortak doku ve tekrarlı algılama aranan adaylar ile bölge uyarılarını içerir. Kişi kimliği, bakış, konuşma ve niyet bu algılayıcıdan çıkarılamaz.
- `probes` içindeki her kayıt `kind`, `left` ve `right` alır. İki pencerenin de `x,y,w,h` değerleri özgün piksel koordinatlarıdır. `start` dahil, `stop` hariçtir. `bright_detail` parlak yüzey payını, `span_motion` parlak şeklin genişlik değişimini karşılaştırır. `anchor_shift` bitişik pencerelerin sınırındaki belirgin renk merkezini ölçer. İkisi aynı bölgeyi göstermeli, ayrıca `channel` (red, green, blue) ve çakışmayan bir sabit `background` bölgesi verilmelidir. Model dışındaki bu yerel ölçümler ışık, çekim açısı ve seçilen bölgeye duyarlıdır. Eşikler inceleme önerisidir.

### Görünürlük ve kadraj hedefleri

Bir kontrolün isteğe bağlı `target` alanı, işaretlenmiş rolü ve algılayıcı sınıfını ayırır. Örneğin `{"mode":"establish","label":"person","minimum":2}` ilk ve son gözlemi içeren ayrı planların ilk üç örneğini karşılaştırır. İlk gözlem plan sınırında olmalıdır. Sayı eşikten düşükse `unverified_count` gösterilir. Çok uzaktaki bir kişinin görüntüde olmadığı çıkarılamaz.

`{"mode":"full_width","label":"car"}` tek plandaki baskın bir nesnenin ilk üç örnekte yatay kenara iki kez yaklaşıp yaklaşmadığını sınar. Algılama birden çok nesne arasında belirsizse veya yeterli örnek yoksa ölçüm açık kalır. `edge_crop` gerçek kadrajı tekrar incelemek için kullanılır. Başka sürüme ait bir yönlendirmeden yeni bir algılayıcı uyarısı türetilmez. Bu hedefler görsel gözlemlerin sonucunu değiştirmez. `semantic.cues` içindeki `rule`, aynı yanıttaki sıfır tabanlı kontrol sırasıdır.

## Alternatif deneme incelemesi

`GET /api/v1/takes`, `takes` ve `pictal_takes` aynı sayfalı listeyi sunar. Denemede rapor yoksa `semantic` alanı yoktur. Geçersiz veride `state=unavailable`, geçerli raporda `state=measured` döner. `samples` nesne ölçümü yapılan kare sayısıdır. `cues` inceleme ipuçlarını, `uncertain` yetersiz gözlemleri sayar. `assessment` bağımsız gözlem durumudur. Boş değer karşılaştırma yapılmadığını gösterir. Ayrıntılar yerel oturumda `GET /api/library/{project}/{work}/clips/{clip}/take-review?take_key=…` ile açılır. Özel metinleri ve kareleri yalnızca yerel incelemede kullanın.

Ana makinede aynı FFmpeg, NumPy ve ONNX Runtime ortamını kullanın. Özel girdi nesnesinde `project`, `work`, `clip`, `take_key`, `catalog`, `video`, `model`, `model_sha256` gerekir. Varsayılan tarama kesmeler ile bölgesel ani değişimleri inceler. `brief` ile önceden belirlenmiş koşullar eklenebilir. Örnek bir koşul aşağıdadır.

```json
{"seated_reveal":true,"continuous_pullback":true}
```

- `whole_vehicle` açılış kadrajını, `track_passage` geçişteki ölçek değişimini, `passing_greeting` yaklaşma sonrası duraksamayı, `luggage` bagajın doğrulanabildiği aralığı inceler. `floor` için sabit açıya özgü 0–1 arası `left`, `right`, `limit` sınırlarını verin. `detail` yalnız aynı açıdaki bilinen bir sorunun tekrarı içindir. Farklı denemenin `reference` anahtarı ve 160 × 90 gri düzlemdeki `x,y,width,height,pixels` gereklidir. Özel pikseller depoya girmez.
- `background_plate` 24 fps sabit ve boş arka planda geçici ayrıntı kaybını arar. `motion` için 24 fps, macOS Vision ve yerel Swift araçları gerekir. Örneğin `{"motion":{"action":"walk","left":0.2,"right":0.6}}` ile gövde merkezi bu yatay aralıkta kalan tek kişide iki bileğin yükseklik farkı ölçülür. `head` boyna göre hızlı baş kalkışını inceler. Her üç karede bir örnek alınır. Kesişen kişiler ve eksik noktalar hareket kanıtı sayılmaz.
- Aşağıdaki komutlarda `REQUEST` özel dosyayı, `REPORT` yeni yerel çıktı yolunu gösterir. Hareket, kişi grubu veya ayak takibi koşulunda ikinci komutu kullanın. Çıktıyı ancak tüm komutlar başarıyla bittiğinde ve `TakeReport` doğrulaması geçtiğinde arşivdeki `reviews/takes/<take_key>.json` konumuna yerleştirin. Ana bilgisayarda görüntü testi `python3 -B -m unittest araclar.test_take_pixels araclar.test_take_geometry araclar.test_take_framing araclar.test_take_overlap araclar.test_take_stairs` komutudur.

```bash
umask 077
set -o pipefail
python3 -B -m backend.take_scan < "$REQUEST" > "$REPORT"
# motion, cast, shot.planted, shot.hold_from veya shot.bend_return varsa ilk komut yerine
python3 -B -m backend.take_pose < "$REQUEST" | python3 -B -m backend.take_scan > "$REPORT"
```

Her iki uç kare sıfır tabanlı ve dahildir. Her denemede nesne örnekleri kesmelerin iki yanını, orta kareyi ve her 15. kareyi kapsar. Karşılaştırma için ölçümleri önce sabitleyin. Ardından `assessment` içinde bağımsız `status` (`issue`, `clear`, `uncertain`), `kind`, sıralı `frames`, `feedback`, `source`, `observed`, `next` alanlarını ekleyebilirsiniz. Otomatik ipucunu aynı olayın kareleriyle karşılaştırın. Şüpheli kaynak eşleşmelerini ve örtüşen görüntüleri puanlamadan ayırın. Düzeltme sonrası aynı görüntüdeki başarı yeni bir kör sınama sayılmaz. İpucu yokluğu kabul veya yayın izni vermez.

### Yerleşim ve görünür alan

- Genişlemede iki dış kenardaki değişim iç kısımdan önce geliyorsa yeni kişilerin görünmesi tek başına uyarı üretmez. `floor_start` ilk üç ölçümde zemin çizgisinin yanlış tarafındaki özneyi, `floor_crossing` sonradan gerçekleşen geçişi işaretler.
- Sabit kamera için `"staging":{"anchor":0.5,"side":"left"}` gibi bir koşul, açılışta tek görünen kişinin merkezini elle işaretlenmiş sabit bir yatay konumla karşılaştırır. İşaretin ne olduğunu sistem belirlemez. `establish_pair_at_end` son görünümde ikinci kişi doğrulanamadığında belirsizlik bildirir.
- Ayak kadrajı için yerel çözünürlükte alt kenar taraması aynı açıdaki art arda karelerin değişimini ölçer. Sabit zemin çizgisini ve tek karelik parlamayı dışarıda tutar. Güçlü kesinti sürüyorsa ilk temas çevresini gösterir. Kenardaki nesnenin ayakkabı olduğu görüntüden doğrulanmalıdır.
- `"pickup_rows":[3,3]` sabit üst çekimde koyu zemin üstündeki açık dikdörtgenlerin başlangıç sıralarını ve son sıranın sağ ucundan tek alımı tanımlar. Sıralar üstten, sütunlar soldan sayılır. İlk ve son dört kare tutarlı olmalı. Kesme, kadraja taşma ya da yer değiştirmede `grid_unverified` döner. Başlangıç adedi, sıra düzeni, boşalan yer sayısı ve konumu ayrı incelenir. Geçici örtülmeyi alım saymaz. Örtülü uç kareleri kullanmayın. Sayım, el sayısını veya temas anını göstermez. Kaynak çözünürlüğüyle teyit edin.
- `"single_pull":{"x":0,"y":20,"mirror":false}` koşulunda 160 × 90 gri düzlemde 64 × 40 piksellik pencere incelenir. Solda aşağıda ve sağda yukarıda beş kare boyunca iki ayrı dikey parlama aranır. Ters açı için `mirror` kullanılır. Çıktı yalnızca olası ikinci tutamağın görsel incelemesine yönlendirir. Yansımalar da benzer izler bırakabilir.

### Çekim koşulları ve bağımsız sınama

- `"cast":{"minimum":3,"phase":"opening","min_height":0.3,"with_luggage":true}` örneği, ilk görünümde boyu görüntü yüksekliğinin en az yüzde 30’u olan kişileri arar. Kişi kutuları ile aynı çekime bağlı Vision boyun ve burun noktaları birlikte değerlendirilir. `opening` ve `end` uçlardaki dört örneğe, `wide` geniş plan adaylarına bakar. `with_luggage` ile birlikte belirgin eksiklik ipucu için aynı görünümde bagaj da saptanmamış olmalı. Bagaj saptanmışsa kalıcı kişi eksikliği ayrı bir grup ipucu olarak kalır. Ayrı bagaj kontrolü için `luggage` kullanılır.
- `"cast":{"minimum":2,"phase":"end","min_height":0.12,"bay":[0.2,0.55]}` örneğinde ikinci kişinin görünmesi gereken yatay bölge soldan ölçülür. Belirsiz konum, kapalı alan ve yetersiz kanıt, eksiklik sonucunu engeller. Kişi sayısı kimliği, yapılan işi veya ekipmanı kanıtlamaz.
- `roof_join` üst bölgede iki koyu desteğin arasındaki açık renkli kesintiyi üç örnekte arar. Şablon gerektirmez. Mimari açıklıklar benzer görünebilir. `stairs` için `descending_away` kameradan uzaklaşarak iniş, `descending_toward` kameraya yaklaşarak iniş anlamına gelir. Giderek genişleyen parlak basamak kenarları ve karanlık alınlar yalnızca ilk yönde inceleme ipucudur. Derinlik doğrulanmaz. `unbroken` açıkça kesintisiz olması gereken plandaki ilk görünüm değişimini işaretler.
- `backend.take_overlap.ReferenceBank` adlandırılmış referansların 90 × 160 gri kare dizilerini alır. `match` her iki yatay yönde ayrıntılı tek kare veya birden fazla farklı karede kuvvetli benzerlik arar. Eşleşme varsa kaynağı ve iki kare numarasını verir. Önce içerik özetlerini denetleyin. Önceki kurgulara ve incelenen denemelere ek olarak yeni adayları kendi içinde de karşılaştırın. Yoğun kırpma ile ayrıntısız görüntü ayrıca incelenmeli.
- İlk kez bulunan kaynaklar, yalnızca makine taramasından geçenler ve önceki hataları yeniden sınayanlar ayrı tutulur. Çekim koşullarını, dışlamaları, ölçüm sürümünü ve çıktıları bağımsız değerlendirmeyi açmadan sabitleyin. Aynı olay ve kare aralığına işaret etmeyen uyarıya isabet yazmayın. Belirsiz kayıtları ayrı verin. Aynı görüntü üzerinden yapılan düzeltmeler yalnızca geriye dönük sınamadır.
- `bay` yatay bölgesi için görünür olduğu bilinen `opening` veya `end` seçilir. Başka bölgedeki kalabalık eksik kişiyi karşılamaz. Beklenen alanı kesen bir kişi kutusu veya alandaki vücut noktası, boşluk uyarısını önler. Alanın görünürlüğünü seçilen plan üzerinde doğrulayın.
- `tight_opening` en az üç kişinin birlikte görünmesi gereken açılıştaki tek yakın portreye işaret eder. Serbest kadrajlı `wide` seçiminde yakın çekim tek başına ihlal sayılmaz. Kadrajdan kademeli olarak çıkan tek kişinin içinde kalan değişim, başka bir bölge değişmiyorsa ani sıçrama sayılmaz.
- `cast.view_frame` isteğe bağlı, sıfır tabanlı bir kare numarasıdır. Otomatik kesimlere göre bu kareyi içeren planı seçer. Örneğin `"cast":{"minimum":2,"phase":"end","min_height":0.18,"view_frame":48}` ile 48. kareyi içeren planın sonu kontrol edilir. Bu kareyi bağımsız sınama öncesi çekim planından belirleyin. İnceleme sonrasında değiştirilirse ilk ölçüm ayrı kalır.
- Araç içinde küçük bir kişi kutusu bulunursa `wide` eksik kişi uyarısını belirsizliğe çevirir. Yolcu kimliği ve koltuk konumu ayrıca incelenir. İşaretli bölgenin büyük kısmını kapatan bir nesne de boşluk çıkarımını engeller.

### Çekim amacını plana bağlama

Önce çekimin kendi talimatını ve varsa kullanılan kaynak aralığını doğrulayın. Bir geniş plan kuralını sonraki ayrıntı çekimine taşımayın. Örneğin aynı kişinin kısa bir planda ayak konumunu koruyarak eğilip doğrulmasını incelemek için özel tarama isteğine şu koşul eklenebilir.

```json
{"brief":{"shot":{"first":12,"stop":100,"count":1,"side":"left","continuous":true,"full_body":true,"planted":true,"bend_return":true}}}
```

- `shot` tek kaynak üzerindeki sıfır tabanlı aralıktır. `first` dahil, `stop` hariçtir. Varsayılan aralık çekimin tamamıdır. Eski üst düzey koşullar ve genel hareket ipuçları tüm kaynağı incelemeye devam eder. Aynı olayı iki farklı koşulla istemeyin.
- `count` bir kişi için tek özne, grupta aynı görünümde beklenen asgari sayı anlamına gelir. `throughout` grup görünmüş olsa bile uzun süren eksikliği arar. `side` tek kişinin kutu merkezini kadrajın ortasına göre karşılaştırır. `portrait` yakın kadrajı, `full_body` kadraj kenarında kesilen gövdeyi inceler. Kişi kimliği ölçülmez.
- `planted` ayak bileklerinin görüntüdeki yer değişimini, `bend_return` ise boynun alçalıp yükselmesini ölçer. Tek kişi, sabit kamera ve yeterli Vision verisi gerektirir. Basış kuvveti ve el teması görsel değerlendirmeye kalır.
- `flash_by` beklenen ilk kısa ışık artışı için son kabul edilebilir kaynak karesidir. Ayrıntısı korunan ve aynı görüntüye dönen kısa parlama `continuous` kontrolünde kesme sayılmaz. Öngörülen aralıktan sonraki hareketi aramak için tarama sonunu geniş tutun. Flaşın görülmemesi tek başına hata sayılmaz.
- Yerel ayrıntı yanıtındaki isteğe bağlı `observations` dizisi kare aralıklarıyla birlikte gözlemleri gösterir. `signals` olası hata ve belirsizlikler için kullanılır. İki dizi de bağımsız değerlendirmeden ayrıdır. Liste, API, MCP ve CLI uyarı toplamlarına gözlemler eklenmez. Sessiz sonuç ve görünür kişi sayısı onay anlamına gelmez.
- Bir kişi kutusu aracın üst bölümünde en az üç ardışık örnekte tutarlı bağıl konumda kalırsa grup kontrolü `cabin_figure` gözlemi verebilir. Kutu başka bir kişinin üzerine binmemelidir. Bu gözlem koltuk konumunu ve kimliği doğrulamaz. Tam boy koşulunda kullanılmaz.
- Kadraj kenarından çekilen bir kişinin yol açtığı değişim yalnızca aynı görünümdeki diğer kişi sabitse, kenardaki kutu kademeli küçülüyorsa ve değişim o bölgedeyse bastırılır. Diğer bölgelerdeki değişimler incelenmeye devam eder.

### Sabit kamera ve zamanlama

Aşağıdaki örnek yalnızca `brief` alanını gösterir. Koordinatlar kaynak kadrajın eni ve boyuna bölünmüş değerlerdir. İşaretleri değerlendirmeden önce aynı sabit görünümde ölçün.

```json
{
  "shot": {
    "first": 12,
    "stop": 120,
    "windows": {
      "left": 0.40, "pillar": 0.55, "right": 0.70,
      "top": 0.30, "bottom": 0.52, "nose": "left", "expected": "rear"
    },
    "hold_side": "left"
  }
}
```

- `windows` iki yan camın dış sınırlarını ve aralarındaki direği kullanır. `nose` aracın baktığı ekran yönüdür. `expected` ön veya arka açıklığı seçer. `window_mismatch` küçük kişinin diğer camda gözlendiğini belirtir. Kişinin kimliği, koltuğa teması ya da plan değişiminde yer değiştirdiği bu yolla kanıtlanamaz. Direk konumu bilinmiyorsa kontrolü atlayıp incelemeyi açık bırakın.
- `hold_side` sabit bir eşlikçi karşı tarafta kalırken seçilen taraftaki kişinin son örneklerde görünürlüğünü karşılaştırır. `side_loss` örtülme veya kadrajdan çıkma nedenini belirlemez. Kesmede sabit geometri geçersizdir.
- `cut_at` tek kesmenin beklendiği ilk yeni kareyi bildirir. Üç kare sapma kabul edilir. `continuous` ile birlikte kullanılamaz.
- `lead: true` ile `full_body: true` veya `side` kullanıldığında alanı diğerlerinden belirgin büyük kişi kutusu izlenir. Ekrandaki taraf, yürüme yönünden ayrı bir koşuldur. `count` bu durumda kullanılmaz. Sabit kamera ve 24 kare/sn kaynakta `hold_from` duruşun başlaması gereken karedir. İsteğe bağlı `lane_left` ve `lane_right` izlenecek yatay bölgeyi belirler. Bu kontrol eşleşen yerel poz verisi gerektirir. Üç kare toleranstan sonra süren ayak hareketi ile zemin sınırını geçme ayrı olaylardır. Zemin için bağımsız `floor` koşulu kullanılır.
- Ölçüm yapılamadığında belirsizlik işaretleri döner. Saptanamayan bir uyarı, koşulun sağlandığına dair kanıt değildir.
- `floor` ve `shot.hold_from` bir aradaysa son görünümdeki baskın kişinin işaretli çizginin ötesinde kalması aranır. Karşılaştırma için kadrajda açık bir zemin sınırı gerekir. Bu ipucu ayakkabının yüzeye değdiği ilk kareyi vermez. Poz örnekleri eksikken dahi kutu alt sınırı ölçülebilir.
- Hareketli kamerada kısa bir aydınlanma öncesi ve sonrasındaki benzer uzunlukta aralıkların değişimi karşılaştırılır. Konu ve ortam ayrıntıları korunmadığında kesme uyarısı bastırılmaz. Bu ayrım genel taramanın ham kesme adaylarını değiştirmez.

### Kısa hareket ve kısmi yan görünüm

- `shot.dense: true` ile `full_body` seçilen aralıktaki her karede kişi kutularını gözden geçirir. Aynı üst veya alt kenarda art arda temas kısa bir kesilmeyi gösterebilir. `hold_from` ile yerel poz çıkarımı her kareyi örnekler. Küçük bir hareket durma sınırında sürüyorsa `stop_boundary` ile inceleme açılır. Temas anını bu sinyalden çıkarmayın. Varsayılan seyrek örnekleme ve eski kayıtlar korunur.
- `shot.passenger` sabit bir yan görünümde tek küçük yolcu beklentisi içindir. Sol üst köşeden itibaren 0–1 aralığında `left`, `right`, `top` ve alt cam çizgisi `sill` gerekir. Yalnızca yanlış camın kesin görülen bölümünü biliyorsanız `exclude_left` ve `exclude_right` ekleyin. Kapalı direğin yerini tahmin etmeyin. İki tam pencere biliniyorsa ayrı `windows` seçeneği geçerlidir.
- `feet_below_window` boyun ve iki ayak bileğinin aynı kişi kutusuyla eşleştiğini ve ayakların cam çizgisinin belirgin altında göründüğünü bildirir. Oturma yeri veya kişi kimliği doğrulanmaz. İkinci bir yolcu, örtülme veya yetersiz kanıt varsa kareleri inceleyin.
- `passenger` ve `hold_from` için önce `backend.take_pose` sonra `backend.take_scan` çalıştırın. Poz verisini aynı çekim ve örnekleme aralığıyla tekrar çıkarın. `dense` yalnızca gövde veya duruş koşulunda geçerlidir.

```json
{"brief":{"shot":{"passenger":{"left":0.2,"right":0.8,"top":0.25,"sill":0.5,"exclude_left":0.22,"exclude_right":0.36}}}}
```

Kesme zamanında birden fazla aday varsa ölçüm, tek belirgin görüntü değişimini benzer dokudaki aydınlatma değişimlerinden ayırır. İki belirgin geçiş veya yetersiz doku varsa sayı uyarısı korunur. Ham kesme adayları, kesintisiz plan koşulu ve diğer kontroller bu süzgeci kullanmaz.

Kare sıklığında incelemede aynı kenara sürekli yaklaşan kutular, daha önceki zayıf temastan önceliklidir. Ana kişinin izi kaybolursa ya da iki karelik temas doğrulanamıyorsa gövde görünürlüğü incelemeye kalır. Ayaklar için yavaş yatay hareket kalçanın aynı yönde ilerlemesiyle desteklenmelidir. İki kare süren ani sıçrama ve dönüş tek başına yeni adım sayılmaz.

Sabit araçta `shot.passenger.road_y` yalnızca kapının altında açıkça görülen yolun başladığı yükseklik biliniyorsa işaretlenir. Değer, üstten itibaren görüntü yüksekliğinin kesridir. Yüz, boyun ve iki ayak aynı kişiye bağlanıyor ve iki bilek yolun üzerinde görünüyorsa `passenger_outside` inceleme işareti verilir. Bu sinyal oturma koşulunu değerlendirir. Camın hangisi olduğunu veya kişinin kimliğini belirlemez. Ayrı bir oturan kişi, örtülü zemin veya değişen açı varsa yol çizgisini varsaymayın. `window_mismatch` yalnızca belirgin yanlış açıklık içindir.

Kare sıklığında gövde denetiminde, kenara değen birden fazla aralık varsa kişi kutusunun içindeki yerel kenar karşıtlığı art arda ölçülür. İnceleme için seçilen aralık en erken temas veya kesilmenin toplam süresi anlamına gelmez.

`backend.take_scan`, `dense` ve `full_body` birlikte seçildiğinde kaynak çözünürlüğündeki son RGB satırını yerel olarak okur. Dosya özeti ve kare sayısı doğrulanır. Üç ardışık karede alt kenara değen kutuların içindeki renk farkı çevredeki zeminle karşılaştırılır. Ayrım zayıfsa `body_unverified` döner. Yalnızca geri çağrılan görüntüde bir ayakkabı tabanının yere teması veya tam kırpılma miktarı doğrulanabilir. Sıkıştırma, desenli zemin, koyu giysi ve benzer zemin rengi yanılmaya neden olabilir. Kaynak görüntü ya da piksel dizileri rapora kaydedilmez.
