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
