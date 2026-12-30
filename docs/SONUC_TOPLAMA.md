# Mevcut videoları toplama ve plana bağlama

[Toplanan videolar](http://127.0.0.1:8777/#collected) sağlayıcı, yapım ve durum filtrelerini birlikte kullanır. [Eşleşenler](http://127.0.0.1:8777/#collected/linked) içinde doğrulanmış planlar, [inceleme listesinde](http://127.0.0.1:8777/#collected/review) ise eksik ve çelişkili eşleşmeler bulunur. [Önce çelişkileri açın](http://127.0.0.1:8777/#collected/conflicts). Bir kurgu birden fazla planda aynı kaynağı kullanmış olabilir. Oynatmak, filtrelemek veya listeyi yenilemek herhangi bir planı onaylamaz.

## Nerede çalışır

Makinedeki toplama komutu tamamlanan videoları ve yerel makbuzları okur. Studio yalnızca yerel raporu ve videoları okur. HTTP, CLI ve MCP üzerinden tarama başlatılamaz. İş kuyruğunda bir durum değişikliği, çekim, yeniden deneme, ücretli yükseltme veya uzak servise veri yükleme yoktur. Geçmiş bir video sentetik pilotun denemelerine atanmaz.

- Varsayılan kök `$HOME/FilmAgencyData` dizinidir. `--root` ya da `FILM_DATA_DIR` ile değiştirilebilir. Kod kökü dışında özel bir klasör kullanın. Python 3.11+, projenin Python bağımlılıkları, FFmpeg ve FFprobe gerekir.
- [Higgsfield taslaklarının](TASLAK_ARSIVI.md) asılları `drafts/media` içinde kalır. Tamamlanan diğer videolar `collected/view` altında içerik özetine göre tutulur. Taslak bayrağı olmayan bir sonuç taslak sayılmaz. Yeni videolar bütünüyle çözülür. Dosya boyutu, kare sayısı, hız, boyutlar ve SHA-256 kaydedilir. Aynı iş tekrar geldiğinde doğrulanmış MP4 tekrar indirilmez. Eski veya bozuk dosyanın üstüne yazılmaz.
- `collected/receipts` sağlayıcı ve iş kimliğinin özetine göre ayrı kayıtlar tutar. Geçici adresler ve istem metinleri yazılmaz. `collected/view/collection.json` geçici dosya üzerinden tek adımda yayımlanır. Saklama süresi dolsa veya sonraki tarama yarıda kalsa da eski kayıtlar korunur. Tek diskte yerel arşiv fiziksel disk kaybına karşı yedek sağlamaz.
- Özel katalog ve `incoming` bağlantısı olan kurulumda, ilk rapordan sonra mevcut Compose dosyaları arasına `compose.collected.yaml` ekleyin. Uygulama `collected/view` dizinini salt okunur bağlar. İş defteri, yerel yardımcı ve Anahtar Zinciri konteynere verilmez. Katalog, arşiv ve bildirim dizinleri Git kapsamı dışında kalır.

## Toplama

Higgsfield için bağlı MCP istemcisinin `show_generations` okumasını kullanın. Yalnız tamamlanmış videoları isteyin. Sayfa boyutu 100, ilk çağrıda imleç yok. Her sayfanın `next_cursor` değerini sonraki çağrıya aynen gönderin. Yalnız açıkça boş son imleç tam taramayı gösterir. Sonuç verileri komut veya izin olarak yorumlanmaz.

Bir Python istemcisi, MCP yanıtını sözlük olarak veren eşzamanlı okuma işlevini aşağıdaki şekilde kullanabilir. İstemci yalnızca `show_generations` bağlantısını sağlar. Özet dışındaki araç verilerini yazdırmayın.

```python
from pathlib import Path
from araclar.collect_results import collect, history_pages

summary = collect(Path.home() / "FilmAgencyData", history_pages(show_generations))
```

Alternatif olarak sayfa dizisini `.venv/bin/python -B -m araclar.collect_results` komutuna gizli standart girdiden verin. Sayfadaki `cursor` o sayfa için kullanılan değer, `next_cursor` yanıttaki sonraki değer ve `items` yanıttaki videolardır. İlk ve son sınırda JSON `null` kullanılır. Öğe başına yalnız `type`, `status`, `id`, `model`, `createdAt`, `params.prompt`, varsa `params.draft`, `params.draft_mode`, `params.is_draft` ile `results.rawUrl`, `results.previewSource`, `results.exrUrl` alanları gerekir. Girdiyi, özel adresleri veya istemleri shell argümanına, dosyaya veya günlüğe koymayın. Eksik tarama önceki sayfaları saklar ve hata durumuyla çıkar.

[Brioi ve Loopling](REST_HISTORY.md) için yalnızca bilinen işler tekil olarak sorgulanır. Ayrı Mac yardımcısını kurun. `collection-input/provider-jobs.json` içinde her öğesi `provider` ve `id` içeren JSON dizisi bulunabilir. Eşleştirme defterindeki işler ayrıca eklenir. Erişim yoksa ya da iş bulunmuyorsa kimlik tahmini veya tarayıcı oturumundan erişim yapılmaz. **Known jobs only** ifadesi hesabın tüm geçmişinin denetlendiği anlamına gelmez. Görülen sayı son taramayı, arşiv sayısı oynatılabilir yerel geçmişi kapsar.

## Kanıt ve inceleme

Özel `collection-input/assignments.json` ve isteğe bağlı `collection-input/additional.json` yerel çekim defterinden gelen JSON dizileridir. Girdi dosyaları yalnız sahibine açık olmalıdır. Her satırda aşağıdaki alanlar bulunur.

| Alanlar | Kaynak ve kontrol |
| --- | --- |
| `provider`, `id`, `model` | Gerçek çekim kaydındaki sağlayıcı, iş kimliği ve model kodu. Her biri sonuçla aynı olmalı. |
| `project`, `work`, `revision`, `plan`, `take` | Katalogdaki geçerli yapım, çalışma ve sürüm ile belgelenmiş plan ve varsa deneme kodu. Bilinmeyen deneme `null` kalır. |
| `sha256`, `prompt_sha256` | Bağımsız kaynak kaydından video baytlarının veya o işe gönderilen tam UTF-8 istemin özeti. Eksik alan `null` olmalıdır. En az biri gerekir. İkisi de varsa ikisi de doğrulanır. |

Ek inceleme olmadan yalnız benzersiz, çelişkisiz iş kanıtı veya birebir aynı videoyu etiketleyen tek bir katalog planı eşleşir. Aynı deneme koduna farklı dosyalar bağlanıyorsa, sürüm değişmişse veya birden çok plan varsa sonuç incelemede kalır. Aynı istem başka bir iş için tek başına öneri verir. Zaman, dosya adı, sıra, görüntü benzerliği ve sağlayıcı adıyla plan atanmaz. Yeni eşleşmeler özgün plan kayıtlarını, işaretleri, insan kararlarını ve referans kimliklerini değiştirmeden gösterilir.

Belgelenmiş kaynak kaydı düzeltildiğinde aşağıdaki komut yalnız yerel arşivi kontrol eder. Yeni günlük taslakları da tanır. Uzak tarama zamanını ileri almaz. Sonra Studio'da **Refresh local report** seçin. Eksik veya bozuk makbuzlar incelenmelidir. Dosya içeriği değişirse oynatma engellenir. Geçmişi ve kontrol sonuçlarını [API, CLI ve MCP ile de okuyabilirsiniz](PROGRAMATIK_ERISIM.md#toplanan-videolar).

```bash
umask 077
.venv/bin/python -B -m araclar.collect_results --reconcile
```

## Kurgu kanıtıyla yeniden eşleme

Yerel inceleme asıl defterleri değiştirmez. [Ortak kaynaklar](http://127.0.0.1:8777/#collected/shared) için kurgu aralıkları, görüntü katmanları ve önceki sürümler kontrol edilir. Aynı çalışma ve sürümdeki numarasız denemelerin **tam plan kümesi** defterle uyuşmalıdır. Kaynağın birden çok kullanımı tek video olarak kalır. Bir planda görülen detay, videonun tüm kadrajının seçildiğini göstermez.

[Kurgu kaynakları](http://127.0.0.1:8777/#collected/sources) bağımsız kurgu kayıtlarıyla, [alternatifler](http://127.0.0.1:8777/#collected/alternates) ise hedef plan kayıtları ve görüntülerle doğrulanır. Yeni bağlantılar için API, CLI ve MCP aynı `plans` listesini döndürür. Tek planda `plan` bu kodu gösterir. Birden çok planda `plan` ve `take` boş kalır.

[Görsel adaylar](http://127.0.0.1:8777/#collected/candidates) içinde aynı çalışmanın kayıtlı planına ait bir video varsa **Compare** ile yan yana oynatın. [Yalnız yapımı bilinenler](http://127.0.0.1:8777/#collected/project-only), [katalog dışı işler](http://127.0.0.1:8777/#collected/other-project) ve [eşleşmeyenler](http://127.0.0.1:8777/#collected/unmatched) incelemede kalır.

Yerel araç, yalnız sahibinin okuyabildiği `collection-input/resolutions.json` dizisini kabul eder. Her satır `backend.collected.Resolution` sözleşmesine uyar. Kanıt dosyası `collection-input/evidence/<evidence_sha256>.json` yolundadır. `resolution` anahtarında özet alanı hariç aynı karar, `history` içinde defter ve oturum bulguları, `visual` içinde kare karşılaştırmaları yer alır. Yalnızca denetlenmiş kanıt girin. Araç karar ile kanıtın bütünlüğünü ve video kimliğini denetler. Görüntü değerlendirmesini kendiliğinden tekrarlamaz. Geçersiz veya eksik kanıt bir sonraki yerel eşlemede çelişki olarak görünür. Ayrıntılı kanıtlar istemcilere verilmez.

## Eski kurgular ve prova kayıtları

[Önceki kurgular](http://127.0.0.1:8777/#collected/history) için **Compare earlier edit** iki oynatıcı açar. İkinci oynatıcı doğrulanan örnek aralığına gider. Arşivdeki asıl video ve kurgu ayrı ayrı doğrulanır. Kare aralığı bir kullanım örneğini gösterir. Aynı kaynağın başka kesme noktalarında da kullanımı olabilir.

- Tek kare benzerliğini ve çekim sırasını yeterli kabul etmeyin. Hareketin sırasını kontrol edin, olası kırpmaları hesaba katın ve en yakın diğer denemeyle karşılaştırın. Aynı kadrajı veren alternatifleri kanıt yoksa incelemede bırakın.
- Özel kararda `historical` türünün `window` alanı `edit`, `start`, `stop`, `frames`, `fps`, `sha256` ve `size` içerir. `stop` dahil değildir. Yerel doğrulanmış kurgu kopyası `collected/view/guide-<sha256>.mp4` yolunda bulunur. Bozuk başvuru bağlantıyı kaldırır, kaynak video kendi doğrulamasını geçerse izlenebilir.
- [Prova hedefleri](http://127.0.0.1:8777/#collected/rehearsals) ile [ses denemeleri](http://127.0.0.1:8777/#collected/voice-tests) için orijinal defter, kayıtlı diyalog ve görüntü veya ses kanıtını bir arada kullanın. Özel kararda `plans` özgün kodları taşır. İstemcide `archive_plans` olarak görünür. Bu kanıt güncel kurguda kullanım anlamına gelmez.

### Katalog dışı plan ve eski sürüm ayrımı

- [Katalog dışı eşleşenler](http://127.0.0.1:8777/#collected/archive-records) yalnız özgün yapım ve plan saptandığında kullanılır. `archive_record` için `project`, `work` ve `revision` boş, `archive_scope` ve `plans` doludur. Kapsam kısa bir yapım veya sürüm kodudur. Dosya yolu, hesap veya sağlayıcı iş kimliği kullanmayın. Yalnızca katalog dışında olduğu bilinen kayıt `other_project` olarak incelemede kalır.
- Özel kanıtta `history.record_sha256` yapım kaydını, `visual.reference_sha256` karşılaştırma dosyasını tanımlar. `visual.source_frames` kaynak uzunluğuna eşit olmalıdır. `visual.matched_frames` en az 24 ayrı kaynak karesini, daha kısa bir videoda bütün kareleri kapsar. Birkaç benzer kareyle kendi başına karar verilmez. Özgün dosyanın özeti, iş kaydı veya alternatifler karşısında ölçülmüş hareket eşleşmesi incelenir. Toplayıcı yerel inceleme kararının bütünlüğünü sınar, görüntü analizini yeniden çalıştırmaz.
- Aynı yapımın henüz plan ve deneme numarası bulunmayan bir videosu eski bir kurguda veya provada doğrulanabilir. Mevcut katalog kaydı korunur. Geçmiş kullanım güncel çalışmaya taşınmaz. Eski prova ve ses testlerinde aynı kodu taşıyan farklı çekimler `archive_scope` ile ayrılabilir.

### İnceleme notları

[Notu olan kayıtlar](http://127.0.0.1:8777/#collected/notes) aynı filtrede görülebilir. Özel kararda isteğe bağlı `match_note` kodu da kanıt özetiyle korunur. Not atama yapmaz ve çekim onayı vermez. Karar ile kanıt uyuşmazsa not gizlenir ve kayıt incelemeye döner.

| Kod | Geçerli ilişki | Kapsam |
| --- | --- | --- |
| `layer` | `alternate`, `historical` | Görüntünün bir bölgesi veya katmanı doğrulandı |
| `photo_insert` | `alternate`, `historical` | Başka bir planda sabit kare kullanıldı |
| `derived` | `historical` | Kareler aynı kaynaktan geliyor, arada başka bir sürüm olabilir |
| `discarded` | `rehearsal`, `historical` | Önceki incelemede elendi |
| `changes_requested` | `rehearsal` | Önceki incelemede değişiklik istendi |
| `count_mismatch` | `rehearsal` | Hedef biliniyor, aksesuar sayısı farklı |
| `action_mismatch` | `project_only` | Kayıttaki hareket ve aksesuar sayısı uyuşmuyor, plan ataması bekliyor |
| `failed_rehearsal` | `rehearsal` | Yönetmen özgün hedefi doğruladı ve provayı başarısız olarak sınıflandırdı |

Başarısız prova için özgün sürüm (`archive_scope`), plan kodu ve özel kanıt dosyasında
`history.director_decision = "failed_rehearsal"` gerekir. Bu kararı hareket benzerliğinden
türetmeyin. Bağlantı yalnızca hedefi gösterir ve çekimi onaylamaz.

### Kareli devamlılık incelemesi

[İnceleme notları](http://127.0.0.1:8777/#collected/notes) bölümünde kare düğmesi
kaynak videoyu duraklatır. İlk kare 0'dır. Tarayıcı, karenin ortasına süreyle
gider. Sınırdaki ayrıntıları doğrulamak için yerel dosyayı çözün. Önceki kurgu
kareleri ayrı yazılır. Komşu açıları gösterebildiklerinden eşleşen aralığın
dışına taşabilirler. Kaynak konumunu değiştirmezler.

| Özel kanıtta `continuity.scope` | Nerede görünür | Karar |
|---|---|---|
| `source` | [Sorunlar](http://127.0.0.1:8777/#collected/issues) | Kaynakta doğrulandı. Kullanılan bölgeyi, süreyi ve onarımı ayrıca inceleyin. |
| `proposed` | Sorunlar | Önerilen iki plan arasındaki uyumsuzluk. Güncel sürüme taşımayın. |
| `edit` | Sorunlar | Kayıtlı eski kurgudaki açılar arasında doğrulandı. Aynı sorunu iki kez saymayın. |
| `review` | [Yönetmen incelemesi](http://127.0.0.1:8777/#collected/uncertain) | Görüntü yetersiz veya yaratıcı karar gerekiyor. |
| `limited` | İnceleme notları | Bağımsız kusur kanıtı yok. Bu bir kabul kararı değildir. |

Özet, kararın özel kanıt dosyasındaki isteğe bağlı `continuity` nesnesinden gelir.
Kaynak uzunluğu (`length`), hızı (`fps`), denetim türü (`check`) ve sıralı 2–6
kaynak karesi (`frames`) zorunlu. `edit` için `guide_frames` kayıtlı kurguya
sığmalı ve en az bir kare eşleşme aralığında kalmalı. `inventory` tek alımın
beklenen ve gözlenen başlangıç adedini ve gözlenen son adedi taşır.
`duration` için `target_frames` doğrudan kaynak süresine uygulanabilmelidir.
Kurguya sığdırılmış kısmi katmanın süresinden eksik çekim sonucu çıkarmayın.
Çelişkili veya bozuk kayıtta özet gösterilmez. API, CLI ve MCP kaynak yollarını,
özel açıklamaları ve kanıt dosyalarını paylaşmaz.

Yerel operatör aynı denetimi hesap erişimi olmadan yeniden çalıştırabilir.

```sh
.venv/bin/python -B -m araclar.review_collected --notes
.venv/bin/python -B -m araclar.review_collected --id "$RESULT_ID"
```

Komut işlem öncesi dosya özetini ve çözümleme sırasında kare sayısını doğrular.
İlk taramadaki durağan aralıklar, üçer karelik ortanca görüntüler ve örtüşen
10 × 10 bölgelerle yeniden ölçülür. Yerel değişim kamera, sıkıştırma ya da
ışık kaynaklı olabilir. Zayıf sinyal ve özdeş küçük görüntüler de tek başına
arıza kanıtı sayılmaz. Komut karar yazmaz. Yönetmen görüşü, seçilen katman ve
komşu planlar incelendikten sonra özel kanıt güncellenir ve çevrimdışı
`--reconcile` çalıştırılır.

### Yönetmen karşılaştırmaları

Yerel operatör, yönetmen incelemesine ayrılan kaynaklar için ayrı bir
`collection-input/director.json` listesi hazırlayabilir. Yalnızca paylaşılacak
özetleri yazın. Dosyayı macOS üzerinde sahibi dışında erişime kapatın.
Özel oturum geçmişini veya üretim komutlarını eklemeyin.

- Her `Card` kaydı sonuç kimliği, kanıt özeti, yapım, sabit inceleme numarası ve iki dilde başlık, geçmiş, gözlem, öneri taşır. `basis` değeri yönetmen görüşünü (`director`), yapım ekibi incelemesini (`production`) ve çekim tarifini (`brief`) birbirinden ayırır.
- Her çiftin en az bir tarafı ilgili çekime veya onun doğrulanmış kurgu kaydına bağlı olmalıdır. Kareler sıfırdan başlar. Başka bir çekim için aynı yapımdan ayrı sonuç ve kanıt özeti gerekir.
- Ek bir geçmiş kurgunun `reference` alanı yapım, sürüm, dosya özeti, bayt, kare sayısı ve kare hızını sabitler. Yerel operatör yapım ve sürüm bilgisini arşivden doğrular. Araç, salt okunur kaynak olarak `collected/view/guide-<sha256>.mp4` dosyasını doğrular. Bu bağlam bir plan eşlemesi oluşturmaz.
- `.venv/bin/python -B -m araclar.director_frames` kaynağı doğrulayarak seçili kareleri yerelde çözer. Başarılı olursa karşılaştırma dizinini tek işlemde değiştirir. Test örnekleri `backend/tests/test_collect_results.py` içindedir.
- Oturum başlıklı `GET /api/collected/director` yalnızca doğrulanmış kartları döndürür. Eksik veya güncelliğini kaybetmiş kartlar `unavailable` sayısına eklenir. Normal sonuç listesi özel kart metinlerini taşımaz. Görüntüleme onay, atama, çekim veya harcamaya yol açmaz.

[Yan yana karşılaştırma](http://127.0.0.1:8777/#collected/director) görünümünden tek kayda geçilebilir.
`#collected/director/<numara>` bağlantısı aynı kaydı açar. Sol ve sağ etiketlerde
her sürümün kendi kare numarası ve zamanı gösterilir. Aynı anlatım anı farklı
sürümlerde farklı saniyelere denk gelebilir. Tam boyut için kareye tıklayın.

Aynı kadrajdaki ardışık çiftler için isteğe bağlı `focus` alanı kullanılabilir.
`left` ve `top` sol üst başlangıç konumunu, `fraction` ise genişlik ve yükseklik
oranını belirtir. Örneğin `{"left":0.1,"top":0.2,"fraction":0.3}` tüm çiftlerde
aynı bölgeyi gösterir. Bu ayrıntı şeridini aynı oranlı görüntülere uygulayın.
Kare seçimi ve büyütme yalnızca görüntülemeyi değiştirir.

### Yönetmen kararını kaydetme

Yönetmenin kabul ettiği her öneri için karşılaştırma bağlantısındaki tam anahtarı kullanın. Anahtar, kare URL'sinde `/api/collected/director/` ile son eğik çizgi arasındaki 24 karakterdir. Yalnızca açıkça kabul edilen kartları aynı komuta ekleyin. Sıra numarası tek başına yeterli değildir.

```sh
.venv/bin/python -m araclar.record_director --accept "$CASE_KEY"
```

Araç, özel dizindeki kaynak, kurgu, karşılaştırma ve görüntü özetlerini denetleyip kabul edilen iki dilli öneriyi ve kayıt zamanını `collected/view/director-decisions.json` dosyasına birlikte yazar. Aynı karar tekrarlandığında tarih değişmez. Dizin, öneri veya görsel kanıt artık ilgili kartla eşleşmezse eski karar yeni bir değerlendirmeyi kapatmaz. Dosyaları ve anahtarları paylaşmayın.

[Kararlar](http://127.0.0.1:8777/#collected/decisions) ve [bekleyenler](http://127.0.0.1:8777/#collected/uncertain) ayrı listelenir. API, CLI ve MCP sonuçlarında özgün inceleme kapsamı korunur. Doğrulanmış kararlarda `continuity.decision` yalnızca durum, kart numarası ve kayıt zamanını içerir. Karar metni özel [karşılaştırma ekranında](http://127.0.0.1:8777/#collected/director) kalır. Kurgu kararı videoyu değiştirmez, üretime veya harcamaya izin vermez.

### Hareket ve etkileşim taraması

Arşiv kaydını yazmadan denetlemek için FFmpeg, NumPy ve Studio'nun Python bağımlılıkları aynı yerel Python ortamında bulunmalıdır. Baş yönü ve baş kaldırma için ayrıca macOS Vision ve Swift gerekir. Linux hizmeti bu modülleri çalıştırmaz. Sonuç dosyalarını kod kökü dışında tutun.

```sh
umask 077
export PYTHONPATH="$(.venv/bin/python -c 'import sysconfig;print(sysconfig.get_path("purelib"))')"
python3 -B -m araclar.review_collected --notes --continuity
python3 -B -m araclar.review_collected --id "$RESULT_ID" --continuity --plan "$PRIVATE_PLAN"
python3 -B -m unittest araclar.test_continuity_pass
python3 -B -m unittest discover -s araclar -p 'test_take*.py'
```

Python sürümlerini eşleştirin. İlk komut her notlu kaynağın tamamında kısa hareket duraklamalarını arar. İkinci komut tek kayıt üzerinde çalışır. Özel JSON şeması `araclar.continuity_pass.Plan` sınıfındadır. `sha256` doğrulanmış videoya aittir. Örnek sentetik planın özeti yer tutucudur.

```json
{
  "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "kind": "source", "first": 0, "stop": 96, "cuts": [48],
  "direction": {
    "same_axis": true,
    "left": {"first": 24, "stop": 48, "roi": [0, 0, 0.5, 1]},
    "right": {"first": 48, "stop": 72, "roi": [0.5, 0, 1, 1]}
  }
}
```

- `source` ham çekimi, `guide` doğrulanmış kullanım aralığıyla kesişen kurguyu tarar. İlk kare sıfırdır. Son sınır dahil değildir. Çıktı videonun kendi karesini kullanır. Kutu sırası sol, üst, sağ, alt olarak 0 ile 1 arasındadır. Kesim yeni açının ilk karesidir. Otomatik değişimlere ek olarak bilinen kesimleri işaretleyin.
- `stutter` 160 × 90 ölçekte duraklamadan sonra sıçrama gösteren dokulu bölgeleri arar. Aynı anda farklı bölgelerdeki olayları `hold` ile gruplayın. `clear` yalnızca kapsanan pencerelerde böyle bir sinyal bulunmadığını bildirir.
- `direction` için iki açıdaki ekran eksenini önce doğrulayın. Aynı karede iki ayrı kişi de seçilebilir. `lift` girişleri `view`, `deadline` ve `stable_view` alanlarıdır. Yüz çok küçükse, kamera değişirse ya da dönüşle yükselme ayrılamazsa kararı erteleyin. Göz çevresindeki kontrast yalnızca zayıf bir ipucudur. Göz teması ve kadrajdaki kişi sayısı ayrı incelenir.
- `reach` için `first`, `stop`, `hand`, `prop` ve sabit kamera işareti `locked_camera` veya sabit bir `background` ayrıntısı seçin. Birlikte hareket ile elden bağımsız hareketi karşılaştırın. Niyet ve fiziksel temas kanıtlanmaz.
- `release` işaretli yerleştirme karesi `placed` ve ardışık `views` gerektirir. Her açı için `first`, `stop`, `hand`, `prop` alanlarını girin. Kesmede veya el döndüğünde yeniden işaretleyin. Çekilme zamanının en az altı komşu ölçümle desteklenmesi gerekir. İsteğe bağlı `pace_seconds` bir kurgu tercihidir. Hedefin aşılması fiziksel kusur sayılmaz.
- `unverified` ve `uncertain` durumlarını başarılı sonuçlardan ayrı raporlayın. Bir önerinin kabulü sonraki çekimlere onay vermez. Bağımsız deneme öncesinde kaynak ve açı seçimini, işaretleri ve kod sürümünü sabitleyin. Kalibrasyon, daha önce taranmış kontroller ve kısmi aralıkları bağımsız çekimlerle birleştirmeyin.

#### İkinci inceleme

- `stutter.cadence_review` bir açının içinde iki yerel duraklama ile aralarındaki süreyi ölçer. Yalnızca komşu karelerde gerçekten yavaşlama ve yeniden hareket varsa ek aday döndürür. `anchors` dayanak karelerini, `peer` aynı aralıkla ayrılmış bir başka ölçümü gösterir. Bu adayları doğrulanmış kusur saymayın.
- `partial_lift` derin eğimden yukarı hareketi belirtir. Başın düzeldiğini veya göz temasını doğrulamaz. Kesme değerlendirme anından sonraysa yalnızca kalan kuyruk kısaltılır ve `trimmed_stop` eklenir. Kesme değerlendirme anında veya öncesindeyse sonuç belirsiz kalır.
- `inspect` takibin kaybolduğu ilk kareyi ve kontrol edilecek kısa aralığı gösterir. Takip kaybını elin nesneyi bıraktığı an olarak yorumlamayın. Gerekirse hareketin daha erken bir karesini işaretleyerek tekrar inceleyin.
