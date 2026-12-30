# Pictal Studio · Yerel API, CLI ve MCP

Üç arayüz aynı FastAPI hizmetini ve PostgreSQL kayıtlarını kullanır. Üretim, ödeme ve yayın açılmaz. CLI ve MCP yalnız 127.0.0.1 adresine bağlanır. Standart port 8777’dir. Başka bir yerel port için istemci sürecine `PICTAL_PORT` verin. İstemciler oturum kimliğini kendileri oluşturur.

## İlk okuma

Depo kökünde Node.js 20 veya üstüyle çalıştırın. CLI ek paket gerektirmez. Varsayılan çıktı JSON’dur.

```bash
node clients/pictal.mjs productions
node clients/pictal.mjs shot-checks --table
node clients/pictal.mjs shot-checks --project demo --work scene --clip cut
node clients/pictal.mjs rules --id 1.9
node clients/pictal.mjs routes
node clients/pictal.mjs takes --project demo --work scene --provider brioi --limit 10
node clients/pictal.mjs comparisons --project demo --work scene
```

Örnekteki `demo`, `scene` ve `cut` kurgusaldır. İlk komutun döndürdüğü yapım, çalışma ve kurgu kimliklerini kullanın. Kurgunun güncel `review_key` değerini alıp tam aralıkları okuyun.

```bash
node clients/pictal.mjs shot-detail --project demo --work scene --clip cut --review-key "$REVIEW_KEY"
```

Çıktılar özel yapım başlıkları ve kimlikler içerebilir. Bu Mac’te ve depo dışında tutun. Eksik veya hatalı girdi çıkış kodu 2, hizmet, sürüm ve erişim hatası 1 döndürür. Hata kodu standart hata akışına yazılır. Zaman aşımından sonra önce geçmişi kontrol edin. Yeniden denemede aynı istek kimliğini ve içeriği kullanın.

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

Varsayılan yedi araç salt okunurdur. İki ek aracı açmak için MCP sürecine açıkça `--allow-local-writes` ekleyin. CLI bu seçeneği her yazma komutunda ayrıca ister. Sunucu gerçek medya taşımaya veya çekim başlatmaya izin vermez.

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
