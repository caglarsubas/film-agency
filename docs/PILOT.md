# İlk taslak pilotu

[Gönderim, inceleme ve düzeltme işçisi](SUBMISSION_WORKER.md) üç rotayı çevrimdışı sınar. Panel önizlemesi işçiyi tetiklemez.

## Tek plan, üç bağımsız deneme

Aynı beş saniyelik İngilizce istem 480p ve 16:9 için üç ayrı gövdeye dönüştürülür. Yalnızca metin kullanılır. Dışarıdan dosya, kullanıcı istemi, anahtar veya adres kabul edilmez. Provanın kendi sentetik yapım ve bölüm kaydı vardır. Çalışma `D01-S04`, başvuru 2, plan `PILOT480`. Hesap başına kapasite doğrulanmadığından her sağlayıcı için en fazla bir iş planlanır.

| Çekim | Hedef | Yerel bağdaştırıcı | Canlı denemeden önce doğrulanacak |
| --- | --- | --- | --- |
| T01 | Higgsfield · Seedance 2.5 | MCP `generate_video` parametreleri. Model kodu `seedance_2_5`. `use_unlim=true`, `use_credits=false` | Güncel model, metin modu ve bu hesapta tam ayarların Unlimited kapsamında olması. Ücretli geçiş yok |
| T02 | Brioi · HappyWan | [İstek](https://docs.brioi.com/english/2556109m0) ve [durum](https://docs.brioi.com/english/2552252m0) için `happywan` | Hesabın erişimi, fiyat teklifi ve harcama izni. Zaman aşımında otomatik tekrar yok |
| T03 | Loopling · Kling 4.5 | [İstek](https://loopling.ai/developers/docs/create-video-generation), [durum](https://loopling.ai/developers/docs/get-video-generation) ve [tekrar anahtarı](https://loopling.ai/developers/docs/idempotency) için `kling-4.5` | Hesabın erişimi, fiyat teklifi ve harcama izni. Tekrar anahtarı aynı hesap ve denemeyle sınırlı |

Ortak metinde iskelede bekleyen yolcu sağ elindeki kırmızı bileti kaldırıp indirir. İki ayakkabı görünür kalmalı, yolcu sarı çizginin gerisinde durmalı, vapur soldan sağa ilerlemeli ve kamera sabit kalmalı. Sonradan izinli görüntü edinilirse bunları ayrı ayrı ilk, orta ve son karelerde ve hareket boyunca inceleyin. Kimlik, el teması, ayak kayması, nesne sürekliliği ve kamera hareketini zaman damgasıyla kaydedin. Görüntüsü olmayan denemelerde kalite sonucu bilinmiyor. Modeller farklı olduğu için gözlenen farklar tek başına sağlayıcıya yüklenemez.

### Pilot videolarını izleme

[Pilot videos](http://127.0.0.1:8777/#pilot-videos) tek plandaki T01, T02 ve T03 denemelerini yan yana gösterir. Liste yalnızca Mac'teki dosyaları kontrol eder. Boş bir kutu için görüntü veya kalite sonucu yoktur. Tek videoda oynatıcıyı, iki veya üç video hazır olduğunda **Play all** ve ortak zaman çizgisini kullanabilirsiniz. Bir videonun kendi denetimine geçtiğinizde diğerleri durur.

[Archived takes](http://127.0.0.1:8777/#archived-takes) geçmiş projelerin sağlayıcısı bilinen denemelerini ayrı gösterir. Sağlayıcıyı ve yapımı seçin. İki sahnesi olan bir yapımda sahne seçimi de aynı listededir. Arama için model, plan veya deneme adını kullanabilirsiniz. Kimliği doğrulanmamış gelen kutusu kayıtları ve eski çekimler pilot sonuçlarına eklenmez.

### Kendi planınız için taslak isteklerini kontrol etme

1. Studio arşivinden veya sahne panosundan karşılaştırmayı açın. Plan ve denemeyi seçin. Ortak istemi yazın. Gerekirse bir sağlayıcıya özel istem girin.
2. **Three-provider pilot preset** düğmesi 5 saniye, 16:9 ve 480p için Higgsfield Seedance 2.5 Unlimited, Brioi HappyWan ve Loopling Kling 4.5 rotalarını birlikte seçer. Plan, deneme, notlar, istemler ve seçili referanslar korunur. Bir rota eksikse veya bir tohum değeri kaldıysa ayar uygulanmaz.
3. Yerel sürümü kaydedip **Check request previews** ile açın. Üç satırın her birinde etkin istemi, işlem adını, gövdeyi ve SHA-256 özetini inceleyin. Arşiv videosu ve notlar yalnız karşılaştırma içindir. Metin isteklerine eklenmez. Eski maliyet provası örnek referanslar kullanır. Ücret veya üyelik doğrulaması sağlamaz.
4. Farklı ayarları yeni sürüme kaydedin. Sürüm değişirse açık önizlemeler kapanır. Kaynak veya revizyon değişmişse önce güncel sürümü denetleyin.

Bu inceleme sağlayıcılara, iş kuyruğuna veya sonuç galerisine veri göndermez. Sonuç eşleme ve teslim provası aşağıdaki sentetik PILOT480 planına ayrılmıştır.

### Üç sağlayıcıyı birlikte prova etme

Mac üzerinde `.venv/bin/python -B -m araclar.pilot_rehearsal` çalıştırın. Mevcut kurulumdaki yerel PostgreSQL, FFmpeg ve Python bağımlılıklarını kullanır. Geçici veritabanı ve medya alanı çıkışta temizlenir. Yalnızca sentetik PILOT480 kullanılır.

- Tek planda üç deneme açılır. Her sağlayıcıya özgü istek gövdesi ve durum sorgusu hazırlanır. Canlı kuyruğa geçişlerin üçü de reddedilmelidir.
- Bağdaştırıcılar sentetik iş kabulünü, sürmekte olan işi ve biten işi okur. Yanıtlar farklı sırada gelir. Üç ayrı zamanlama videosu yerel makbuzla arşivlenir ve özgün isteğine eşlenir.
- İlk turda `linked=3`, tekrarda `verified=3`, ayrıca `blocked_claims=3`, `failed=0`, `submissions=0` ve `network=false` beklenir. Hesap erişimi, fiyatlar, model kalitesi veya gerçek hizmet yanıtları bu denemede sınanmaz.

Örnekleri Studio'da saklamak için mevcut pilot video klasörüyle Mac üzerinde `.venv/bin/python -B -m araclar.publish_rehearsal` çalıştırın. Bu komut üç yerel zamanlama videosunu ve doğrulama kayıtlarını özel bir alt dizine ekler. Ağ bağlantısı veya sağlayıcı gönderimi yoktur. Tekrar çalıştırma mevcut seti doğrular. Değişmiş bir setin üzerine yazmaz. Docker uygulaması aynı dizini salt okunur bağlar.

[Offline rehearsal](http://127.0.0.1:8777/#pilot-rehearsal) ekranında bir, iki ve üç beyaz çubuk sırasıyla Higgsfield, Brioi ve Loopling yuvalarını gösterir. **Together** ile ortak çizgide oynatın, duraklatın veya bir kare ilerleyin. **Individual** ile ayrı denetimlere geçin. Bu hareketli desenler zamanlamayı sınar. [Pilot videos](http://127.0.0.1:8777/#pilot-videos) ekranında gerçek sonuç yuvaları ayrı kalır.

### Sonuçları otomatik eşleme

**PILOT480 için çevrimdışı akış.** Ana bilgisayardaki bağdaştırıcı bir istek kabulü, bir tamamlanma olayı ve bir arşiv makbuzu iletir. Her teslimde eşleştirici kendiliğinden çalışır. Sağlayıcı seçimi, dosya adı, sıra, çekim zamanı veya metin benzerliği ile eşleme yapılmaz.

1. **İstek kabulü.** Kimliği verilen deneme mevcut PostgreSQL kuyruğundaki üçlü karşılaştırmanın bir üyesi olmalıdır. Yapım, bölüm, sahne, çalışma, başvuru, karar sürümü, plan, deneme, sağlayıcı ve istek gövdesi kontrol edilir. Sağlayıcının ilk iş kimliği hesap ve denemeyle sabitlenir. Aynı denemeye ikinci iş bağlanamaz.
2. **Sonuç.** Higgsfield tek video yanıtı veya tek işlik bekleme yanıtı, Brioi tamamlanan video yanıtı ve Loopling başarılı üretim yanıtı ayrı doğrulanır. Birden fazla çıktı, farklı iş, değişmiş model, çelişen istem veya belirsiz durum eşleşmez. Kısa yanıtın içermediği bilgiler kayıtlı istekten gelir.
3. **Arşiv.** Ayrı arşiv makbuzu aynı hesap, iş, model ve çıktı işaretini taşımalıdır. MP4, proje içinde içerik özetine göre bulunur. Dosyanın boyutu, SHA-256 özeti, çözünürlüğü, kare sayısı ve süresi denetlenir. Arşiv ve tamamlanma kayıtları ilk kabulden sonra iki sırada da gelebilir.
4. **Oynatma.** [Pilot videos](http://127.0.0.1:8777/#pilot-videos) üzerinde **Check local files** ile yenileyin. **Awaiting match** bekleyen denemeyi, **Matched offline** üç kaydı eşleşen yerel videoyu, **Manual import** elle eklenen dosyayı gösterir. Yalnızca eşleşmiş denemeler için özgün istem gösterilir. Eksik veya bozulmuş bağlar oynatma anahtarını geçersiz kılar.

Bağdaştırıcının [yerel olay arayüzü](PROGRAMATIK_ERISIM.md#pilot-sonuç-olayları) yalnızca çevrimdışı prova hesaplarını ve mevcut pilotu kabul eder. Sunucu klasörü salt okunur bağlar. Gerçek hesap sorgulaması, dinleme, indirme, yeni iş, canlı maliyet kaydı, QC kabulü veya çekim izni yoktur. Geçmiş arşiv, prova sonucuna dönüştürülmez. Eski bir MP4'ün varlığı tek başına hangi isteğe ait olduğunu göstermez.

Çevrimdışı uçtan uca prova için aşağıdaki komutlar hazırlanmış yerel bağımlılıklarla çalışır. Testler geçici PostgreSQL kümeleri ve üç farklı renkte beş saniyelik video kullanır. Geçici içerik ana galeride görünmez.

```bash
(cd frontend && npm --offline run build)
(cd clients && npm --offline test)
.venv/bin/python -B -m backend.local test backend.tests.test_result_events backend.tests.test_pilot_results backend.tests.test_linked_results_browser
```

### Bu Mac'te mevcut pilot dosyasını ekleme

[Doğrulanmış v2 kopyasını](../README.md#studioda-pilot-başvurusunu-açma) hazırladıktan sonra Docker için aşağıdaki klasörü oluşturun. Klasör zaten varsa değiştirmeden önce sahibi ve izinlerini denetleyin.

```bash
mkdir -m 700 "$HOME/FilmAgencyData/pilot/videos"
```

Yerel `.env` içinde `COMPOSE_FILE` listesindeki `compose.pilot.yaml` öğesinin sonuna `:compose.videos.yaml` ekleyin. Özel katalog bağlarını koruyun. Güncel imajla `docker compose up -d --no-deps --no-build --pull never --wait app` çalıştırın. Ek klasör yalnızca okunabilir. Önceden edinilmiş, bu pilotun ilgili modeline ait MP4 varsa depo kökünde şu komutla kayıt açabilirsiniz.

```bash
.venv/bin/python -B -m araclar.pilot_video --provider higgsfield --interactive
```

- Sağlayıcıyı `higgsfield`, `brioi` veya `loopling` olarak belirtin. Gizli girişte mutlak dosya yolunu yazın. Otomasyon için `--interactive` olmadan standart girdiden tek alanlı `{"file":"..."}` nesnesi kabul edilir. HTTP ve MCP üzerinden dosya yüklenmez.
- Araç MP4'ü yerel olarak çözer. Yükseklik 480 piksel, genişlik 848–860 piksel olmalıdır. Kare sayısının beş saniyeden farkı en fazla bir kare ve en fazla 50 ms olabilir. Video, başvuru, istem ayarları ve seçilen sağlayıcı birlikte kaydedilir. Bir sağlayıcıya bir dosya eklenir. Aynı baytlarla aynı işlem güvenle tekrarlanabilir. Farklı dosya var olanın üzerine yazılmaz.
- **Check local files** ile listeyi yenileyin. Dosyası veya başvuru bağlantısı değişen video oynatılmaz. Aynı video iki sağlayıcıya atanamaz. Sağlayıcı ve model bilgisi elle seçilir. Dosya kontrolü, sağlayıcı kökeni veya çekim onayı kanıtı vermez.
- [API, CLI ve MCP](PROGRAMATIK_ERISIM.md) üzerinden liste ve oynatma durumu okunabilir. Canlı indirme, üretim, ücretlendirme ve otomatik onay yoktur.

### Çevrimdışı çalıştırma

```bash
.venv/bin/python -B -m backend.panel_rehearsal
.venv/bin/python -B -m backend.pilot_queue
```

İki komut da geçici PostgreSQL kümesi kullanır. İkinci komut başvuru, kural, karar, panel kodu ve planı sentetik kaynakla karşılaştırır. Bir karşılaştırma, üç iş, üç deneme, üç reddedilen alma işlemi, `idempotent=true` ve `failed=0` beklenir. Geçici küme kapanınca prova kayıtları kaldırılır. Kullanıcının kalıcı kuyruğunda iş açılmaz. İş parmak izi ile gönderim gövdesinin SHA-256 özeti ayrıdır. İkisi de canlı işlem doğrulaması yerine geçmez.

Çalışan yerel hizmette `node clients/pictal.mjs routes --view draft` istekleri JSON olarak döndürür. [API ve MCP](PROGRAMATIK_ERISIM.md) aynı çıktıyı sağlar. `estimate` alanları yalnızca `fixture-text-v1` test tarifesindendir. Gerçek fiyat `live_estimate_usd=null` kalır. Harcama tavanı 0 USD. Taslak gövdelerini gönderen bir ağ bağlantısı yoktur. Çalışan bir gönderim komutu yoktur.

İmzasız pilotun ikinci başvurusu [bağlı panelle eşleşti](../README.md#pilot-başvurusunun-eşlenmesi). Belge değerlendirmesi geçti. İnsan incelemesi bekleniyor. Çekim kararı açılmadı. Arşiv çalışmaları ayrı kapsamda kalır. Önce hesap, katalog ve teklif kontrol edilir. Her gerçek üretim işlemi ayrıca güncel karar, o isteğe özel ön kontrol ve açık yetki gerektirir. Bunlardan biri eksikse deneme başlamaz.

### Salt okunur sağlayıcı denetimi

Bu işlem kuyruğa bağlı değildir. Varsayılan komut yalnızca bu Mac'teki sonucu okur. Yenileme seçenekleri bağımsız komutla verilir. Her yenileme tam bir kayıt oluşturur. Eksik kalan sağlayıcı için önceki doğrulama korunmaz.

```bash
.venv/bin/python -B -m backend.provider_checks
.venv/bin/python -B -m backend.provider_checks --refresh
.venv/bin/python -B -m backend.provider_checks --refresh --account --higgsfield-stdio
```

- İkinci komut yalnızca [Brioi genel fiyatları](https://brioi.com/en/pricing/data.json) ve [Loopling model kartını](https://loopling.ai/v1/models/kling-4.5) okur. Brioi için standart 480p saniye tutarı beşle çarpılır. Loopling için saniye fiyatı beşle çarpılıp üst sente yuvarlanır ve yayımlanan beş saniye tutarıyla karşılaştırılır. Hesap tarifesi ve kapasite ayrı doğrulama gerektirir.
- `--account` yalnız komuta ayrılmış ortamda varsa `BRIOI_API_KEY` ile [model listesini](https://docs.brioi.com/english/2552252m0), `LOOPLING_API_KEY` ile [hesap kimlik doğrulamasını](https://loopling.ai/developers/docs/get-account) denetler. Biri HappyWan erişimini, diğeri yalnız hesap erişimini gösterebilir. Açık tarayıcı oturumu API erişimi sağlamaz. Anahtarları dosyaya, komut satırına veya Studio'ya girmeyin.
- `--higgsfield-stdio` tek başına bir MCP istemcisi başlatmaz. Güvenilen bağlantı istemcisi, standart çıktıdaki her JSON satırını denetler ve yalnız aşağıdaki iki okumayı sırayla yapar. Her yanıt tek satır UTF-8 JSON olmalıdır. Başarısız bir okuma için `{"isError":true}` döner. Son satır yerel rapordur.
  1. `models_get` için yalnız `{"model_id":"seedance_2_5"}`. Yanıtta `id`, `output_type`, `supports_unlim`, `aspect_ratios` ve `parameters` bulunur. Yalnız `mode`, `duration`, `resolution` satırlarının `name`, varsa `default`, `options`, `min`, `max` alanlarını iletin.
  2. Uyumlu model için `balance` ve boş nesne. Yalnız `free_trial` altındaki `unlim_available`, `unlim_remaining`, `unlim_expires_at` ile `unlimited_line` alanı olarak tek `Unlimited generations:` satırını iletin. Model, metin modu, süre, 16:9, çözünürlük, hesap kapsamı ve geçerlilik birlikte sınanır. Genel Unlimited bayrağı yeterli değildir.

HTTPS okuması beş sabit GET ile sınırlıdır. Yönlendirme, otomatik tekrar ve özel girdi aktarımı yoktur. Denetleyici yalnız pilot kimliğine bağlı özeti `FILM_DATA_DIR/provider-checks/access.json` içinde 0600 izniyle saklar. Ham yanıt, kullanıcı, anahtar, bakiye ve istem saklanmaz. Zamanı ileride olan, bozuk veya başka pilota ait kayıt kullanılamaz. 15 dakika sonunda fiyatlar ve erişim bilgileri kaldırılır. Mac'teki dizin varsayılan Compose kurulumuyla paylaşılmaz.

Çıkış kodu 0 için üç okuma, tam Unlimited kapsamı ve iki hesap tarifesi gerekir. Kayıtlı raporu okurken de salt genel fiyat yeterli sayılmaz. 2 eksik veya geçersiz denetim, 3 en az bir yetersiz anahtar limiti demektir. 3 döndüğünde diğer kontroller de eksik olabilir. 0 dönmesi yeterli bakiye, işlem teklifi, model kapasitesi veya çekim onayı sağlamaz. Her durumda `allowed=false`, harcama sınırı 0 USD. Kayıtta `network=false` yerel raporu okuma davranışıdır. Yenileme ağa çıkar. Test fiyatları, genel tarifeler ve hesaba özel teklifler ayrı tutulur.

### macOS Anahtar Zinciri ile hesap tarifesi

İlk kurulumda `sh araclar/install_access.sh` ile yerel Swift kaynağından **Pictal Access** derlenir. Uygulama Mac'te FilmAgencyData içinde yer alır. Yüklüyse veya anahtar önceden varsa üzerine yazılmaz. Kurulu uygulamayı yeniden derlemek mevcut anahtarların erişim onayını etkileyebilir.

Kurulum penceresinde yalnız bu pilot için ayrılmış, düşük limitli anahtarlar kullanılmalıdır. Brioi için tek grup **HappyWan | Budget** olmalıdır. Loopling'de yalnız hesap bilgisi okunur. Anahtarın iptali için sağlayıcı konsolunu, yerel kopyasının yönetimi için Anahtar Zinciri Erişimi'ni kullanın. API anahtarlarını Docker'a, ortama, kaynak dosyalarına veya sohbetlere taşımayın.

Bağlı MCP istemcisi üzerinden üçlü denetim için aşağıdaki komutu kullanın. Brioi grubunu konsolda tekrar kontrol edin. Grup değişmişse veya otomatik yönlendirme açıksa `--brioi-budget-confirmed` seçeneğini kaldırın. `--account` ile `--keychain` birlikte kullanılamaz.

```bash
.venv/bin/python -B -m backend.provider_checks --refresh --keychain --brioi-budget-confirmed --higgsfield-stdio
```

- Yerel yardımcı program, giriş anahtar zincirinden yalnız seçilen hesabın kaydını alır ve o hesaba ait tek sabit HTTPS GET çağrısı yapar. Komut satırına anahtar döndürmez. Uygulama anahtarının limitiyle stüdyo harcama izni ayrı denetlenir.
- Brioi için anahtarla erişilebilir model listesi ve elle doğrulanmış tek grup, [güncel grup katsayılarıyla](https://vip.brioi.com/api/pricing) ve [genel katalogla](https://brioi.com/en/pricing/data.json) karşılaştırılır. Grup bilgisi model listesinden türetilmez. Hesap tarifesi bu gruptaki standart metin girdisi içindir.
- Loopling için [hesap kademesi](https://loopling.ai/developers/docs/get-account) ve katsayısı, [model kartındaki](https://loopling.ai/v1/models/kling-4.5) beş saniye ve saniye başı 480p değerleriyle çapraz doğrulanır. Katsayı ikinci kez uygulanmaz. Bu okuma hesap kimliğini ve tarifeyi doğrular. Tek başına modele iş gönderilebileceğini göstermez.
- Doğrulanmamış grup veya kademede yalnız kamuya açık tarife gösterilebilir. Yeni teklif, yeterli limit ve işlem yetkisi olmadan üretim kapalıdır.

### Anahtar limitlerini ücretle karşılaştırma

İki sağlayıcıda da pilota ayrılmış anahtarın kalan harcama limitini salt okunur konsolda kontrol edin. Hesap bakiyesi veya planın toplam kredisi bu alanın yerine geçmez. İki tutar ve tahsis edilen grup güncel değilse bu adımı doğrulanmış saymayın. Özel değerleri komut satırına veya depoya eklemeyin.

Güvenilir bağlantı istemcisi `--refresh --keychain` ile birlikte `--caps-stdin` kullanabilir. Bu durumda Higgsfield köprüsünden önce standart girdiye en fazla 512 baytlık tek satır JSON gönderir. Aşağıdaki dört alan zorunludur.

| Alan | Anlamı |
| --- | --- |
| `pilot_id` | Yerel `routes --view draft` yanıtındaki değişmeyen kimlik |
| `observed_at` | İki konsol gözleminin en erken zamanı, UTC saniye duyarlığında ve `+00:00` ile |
| `brioi` | Anahtarda kalan USD, negatif olmayan ondalık metin |
| `loopling` | Anahtarda kalan USD, negatif olmayan ondalık metin |

İşlem yalnızca doğrulanmış hesap tarifeleriyle karşılaştırır. Kalan tutarlar kalıcı rapora veya Docker'a girmez. Yalnız limiti yetersiz sağlayıcıların adları `cap_blocked` dizisinde görünür. Dizi yoksa yeterlilik varsaymayın. 15 dakikalık süre ilk gözlemden başlar. Bu kontrol hiçbir limiti değiştirmez. Süre dolunca engelin kalktığını varsaymak yerine hesapları yeniden kontrol edin.

### Compose içinde güncel raporu okuma

Mac'te başarılı bir yerel yenileme sonrasında yalnız denetlenmiş raporu çalışan uygulamaya aktarın. Kısmi kapsam sonuçları da gösterilebilir.

```bash
set -o pipefail
.venv/bin/python -B -m backend.provider_projection --export | docker compose exec -T app python -B -m backend.provider_projection
```

İki süreç de güncel pilot ve şemayı doğrular. Uygulamada yalnız 0700 izinli geçici bellekteki 0600 dosyası kullanılır. Yeniden başlatılırsa aktarım tekrarlanmalıdır. Daha eski sonuç güncel olanın yerini alamaz. Kontrolün özgün 15 dakikalık süresi aktarımda değişmez. Hesap bilgilerini veya Mac veri kökünü konteynere bağlamayın.

### Yönetmen inceleme dosyası

Mac üzerinde `araclar.pilot_decision` etkin panel durumunu, kayıtlı v2 belgesini ve üç güncel fiyat kontrolünü karşılaştırır. Güvenilen istemci ilk okuma saatini UTC olarak kaydeder. Yalnız pilot için sırasıyla durum, kayıt listesi, eksikler, imzasız taslağın bütün parçaları, kayıt listesi ve durum okunur. Okuma sırasında yeni işlem kaydı açan `film_agency_preflight` çağrılmaz.

Yerel kayıt, makbuz, Studio kopyası, 70 yanıt ve 15 kapsam dışı kural aynı olmalıdır. Her iki durum okumasında da `NO_RELEASE` ve izin yokluğu beklenir. Bu denetim yalnızca panelde insan incelemesi bekleyen dosyayı hazırlar. Panelde karar değişirse durur. 68 etkin kural içeren yerel prova bu denetim için kullanılamaz.

İşçi ve Studio sunucusundan ayrı çalışan komut standart girdiden tek JSON satırı alır. Dosya, Mac veri kökünde `pilot/approval/<brief_sha256>.html` yoluna yalnız kullanıcı tarafından okunabilir şekilde yazılır. İlk gözlemden 15 dakika sonra fiyatlar ve erişim yeniden denetlenmelidir. Dosya otomatik yenilenmez. İçerik özeti bir yönetmen kararı değildir. Değerlendirme, yeni anahtar limiti, gerçek çekim ve harcama ayrı işlemlerdir. Kaynak verileri ve HTML dosyasını özel alanda tutun.

#### Yaratıcı onay ve anahtar limitleri

Yönetmenin yaratıcı kararı yalnız bu Mac'teki imzalanmamış pilot belgesi için kaydedilir. `pilot/approval/<pilot_id>.creative.json` güvenilen yerel istemcinin yönetmen mesajından oluşturduğu özel kayıttır. Kayıt yönetmenin gördüğü özgün HTML dosyasına, üç istek özetine, inceleme içeriğine ve seçtiği iki limite bağlıdır. İlk sürümde iki öneri, özgün dosyanın ücretli rotalar için gösterdiği gerekli tutarlardır. Onay zamanı, tutarlar veya belge değiştiğinde doğrulama tekrarlanır. Bu kayıt bir kimlik doğrulama yöntemi değildir ve işçiye aktarılamaz.

Kullanılmamış pilot anahtarlarında toplam limit ve kullanılabilir tutar aynıysa, konsollardan doğrulanan değerleri erişim denetiminde kullanılan aynı `--caps-stdin` satırıyla `.venv/bin/python -B -m araclar.pilot_approval --observe-limits` komutuna iletin. Anahtar, bakiye ve konsol görüntülerini rapora eklemeyin. Yerel eşleşme kaydı yalnız güncel tarife, zaman ve yönetmen kaydıyla geçerlidir. Çelişkili yeni okuma önceki eşleşmeyi kaldırır. Fiyat artarsa yeni tutarın yönetmenin seçtiği sınırı aşıp aşmadığı ayrıca gösterilir. Studio API'si, CLI ve MCP bu özel kaydı almaz. Yalnız Mac'te oluşturulan yeni HTML raporu iki konsoldaki eşleşmeyi gösterir.

[Brioi hesaplayıcısı](https://brioi.com/en/mcp/) genel maliyet tahmini sağlar. [Loopling MCP](https://loopling.ai/developers/guides/seedance-mcp-claude) kendi üretim aracı için süreli teklif verir. Bu teklif REST işçisine taşınamaz. [REST gönderimi](https://loopling.ai/developers/docs/billing) bakiyeye bloke koyabilir. Bu yüzden fiyat doğrulamak için gönderim yapılmaz. Özel MCP teklifinin, Brioi için seçilen fiyat koşulunun, panel izninin ve ayrı yönetmen kararının güncel olması gerekir.

#### Loopling MCP ile tek klip fiyatı

[Loopling MCP](https://loopling.ai/developers/guides/seedance-mcp-claude) aracılığıyla hesap fiyatı doğrulanabilir. Bu bağlantı yalnızca Mac üzerinde çalışır. Playground bağlantısı yalnız okuma içindir. OAuth profili proje ve depo dışında tutulur. Kurulumda kullanıcıya özel veri kökünde ayrı bir Codex profili açılır. Kod var olan farklı ayarları değiştirmez.

```bash
.venv/bin/python -B -m araclar.loopling_mcp --configure
profile_dir="$(.venv/bin/python -B -c 'from araclar.loopling_reader import profile; print(profile())')"
(cd "$profile_dir" && CODEX_HOME="$profile_dir" codex mcp login loopling --scopes production:read)
```

İlk kurulumdan sonra yalnız oturum gerektiğinde yeniden giriş yapılır. OAuth bilgisini Codex, macOS anahtar zincirinde yönetir. [Yayımlanan yetkilerden](https://loopling.ai/.well-known/oauth-protected-resource/mcp) yalnız okuma istenir. Yerel istemci `clip_models` ve `clip_quote` dışındaki araçları kabul etmez. Codex uygulama sunucusunun geçici oturumunda model turu veya çekim başlatılmaz.

1. Yaratıcı karar, taze hesap denetimi ve iki anahtarın doğrulaması hazır olduğunda `.venv/bin/python -B -m araclar.loopling_mcp --quote` çalıştırılır. Yalnız özgün sentetik pilotun metni ve ayarları gider. İlk okuma için model listesi, ikinci okuma için tek ücretsiz klip teklifi kullanılır.
2. Hesaba özel saniye fiyatı tam klip için yukarı yuvarlanır. Tutar, süre, model, en boy oranı, çözünürlük, zorunlu ses, yeterlilik yanıtı ve teklif süresi sınanır. Panel için hazırlanan yerel HTML güncel teklif özetini REST tarifesinden ayrı gösterir. Ham yanıt, kullanılabilir bakiye ve işlem yapılabilen teklif kodu saklanmaz.
3. Bu teklif yalnız MCP üzerinde bir klip ve Playground anahtarı için geçerlidir. Fiyat değişirse veya en geç 30 dakika sonra yeniden alınır. Saklanan özetle çekim yapılamaz. Uygulamanın 15 dakikalık kontrol süresi ayrıca geçerlidir. REST anahtarı için seçilen limit Playground sınırını belirlemez. [REST sözleşmesinde](https://loopling.ai/v1/openapi.json) MCP teklifini kullanacak bir alan yoktur.
4. [Brioi maliyet denetimi](https://brioi.com/en/mcp/) genel tahmini sınar. [HappyWan grup tarifesi](https://brioi.com/en/docs/happywan/) hesaplamayı destekler. Bunlar işlem fiyatını sabitlemez. Sağlayıcıdan açık bir fiyat garantisi gelmeden tahmin, anahtar limiti veya süreli MCP özeti işçinin beklediği bağlayıcı teklif yerine kullanılamaz.

#### Özel pilot anahtarıyla MCP teklifi

[Resmî MCP istemcisi](https://github.com/loopling-ai/loopling-plugins/blob/main/mcp/README.md) için özel anahtar ile OAuth profili ayrı tutulur. Mac'te önceden ayrılmış pilot anahtarı için ilk kurulumda `sh araclar/install_loopling_price.sh` yerel Pictal Quote uygulamasını derler, çevrimdışı sınar ve imzasını denetler. Mevcut kurulumu değiştirmez. Anahtar oluşturmaz, yetki veya limit ayarlamaz.

Güncel hesap denetiminden sonra `.venv/bin/python -B -m araclar.loopling_mcp --pilot-quote` yalnız onaylanan sentetik metinle iki okuma yapar. Anahtar zincirine erişimi macOS yönetir. Uygulama fiyatı ve ayarları döndürür. Anahtar ve kullanılabilir teklif kodu dışarı çıkmaz. Panel raporu aynı hesap denetimine ait geçerli özel teklifi öncelikli gösterir. Fiyat farklıysa toplam gizlenir. Limit uyuşmazlığı ve süre sonu çekimi engeller. [Gönderim işçisi](SUBMISSION_WORKER.md#limitli-loopling-mcp-gönderimi) yeni bir teklif ve o işleme özel karar ister.

#### Brioi fiyat ve rota denetimi

[HappyWan](https://brioi.com/en/docs/happywan/) için T02 fiyatı, taban saniye fiyatı × grup çarpanı × klip süresidir. [MCP tahmin sınırı](https://brioi.com/en/mcp/) işlem tutarını sabitlemez. Sağlayıcının bildirdiği anahtar kotası ayrı bir korumadır. Kalan kotayı aşan işin yürütme öncesi reddedilmesi, teklifin sabit olduğu veya bloke yapılmayacağı anlamına gelmez.

Mac üzerinde, sağlayıcının koşulları ve anahtar konsolu denetlendikten sonra `.venv/bin/python -B -m araclar.brioi_pricing --record` standart girdiden tek satır alır. [Gözlem şeması](../araclar/brioi_pricing.py) pilot kimliği, UTC gözlem zamanı, saniye fiyatı, grup çarpanı, özel yönlendirme, seçili gruplar, kota, kalan kota ve fiyat koşullarını denetler. Özel rota yalnız HappyWan Budget grubunu içermelidir. Resmî gruba geçiş, kullanılmış kota veya tutar farkı önceki doğrulamayı düşürür. Hesap yenilendiğinde yeni gözlem gerekir. Saklanan özette anahtar, ham yazışma veya bakiye yoktur.

Gözlem yalnız yönetmen dosyasında gösterilir. Normal gönderim için bağlayıcı teklif gereklidir. [Genel fiyat aracı](https://brioi.com/en/mcp/) için anahtarsız `https://mcp.brioi.com/public` adresinde yalnız `estimate_cost` kullanılır. Bu araç işlem fiyatını sabitlemez.

#### Pilota özel değişken fiyat kararı

Yönetmen, tek bir HappyWan Budget çekimi için değişken fiyatı özel bir üst sınırla kabul edebilir. Güvenilen Mac istemcisi, açık kararı `.venv/bin/python -B -m araclar.brioi_policy --record` komutuna standart girdiden tek satır JSON olarak aktarır. [Karar şeması](../araclar/brioi_policy.py) özgün yaratıcı onay, çalışma, başvuru, sürüm, plan, T02 isteği, grup, adet ve Brioi tavanını karşılaştırır. Özel dosya bir kez oluşturulur. İçeriği veya yetkisi değişen belge reddedilir. Gözlem yenilenince aynı kapsamdaki fiyat kararı korunur. Yeni bir sürüme, başka anahtar tavanına, yedek rotaya veya tekrara taşınmaz.

Özel yönetmen dosyası fiyat kararı ile son işlem iznini ayrı gösterir. v2 eşlemesinde 12.3 ve 13.2 maddelerine göre aktarım, çekim ve harcama yetkisi sıfırdır. 16.5 gereği bütçe değişikliği yeniden incelenir. Dosyada üç ayrı tavanı, rotaları ve ayar özetlerini bağlayan yerel bir öneri hazırlanır. Öneri panele gönderilmez. Sürüm değişirse isteklerin ve kararların kapsamı yeniden doğrulanmalıdır. 16.2 için panel izni ve her bir işleme özgü yönetmen kararı gerekir. Tavanlar arasında aktarım yapılamaz. Özel Loopling anahtarına ait güncel MCP teklifi yoksa yalnız hesap tarifesi gösterilir. Otomatik REST geçişi kapalıdır.

#### Pilot bütçe değişikliği

Güvenilen Mac istemcisi, yönetmenin açıkça kabul ettiği bütçe değişikliğini `.venv/bin/python -B -m araclar.pilot_amendment --record` ile kaydeder. Standart girdide tek JSON satırı gerekir. `brief_sha256` fiyat içermeyen önceki inceleme belgesine aittir. `combined_cap_usd` toplamı iki ondalıklı metindir. `recorded_at` saniye duyarlığında UTC zamanıdır. `budget_approved` doğru olmalıdır. [Yerel doğrulama](../araclar/pilot_amendment.py) eski belgeyi ve öneriyi yeniden oluşturur. İlk kayıtta HTML de bire bir eşleşmelidir. Kayıt değiştirilemez, başka bir pilot için kullanılamaz.

Karar yalnız bütçe kapsamını belirtir. Önceki panel gözlemini, kota okumasını veya süresi dolan fiyatı yenilemez. Ayrı bir insan incelemesi, güncel panel izni ve nihai yönetmen kararı gerekir. Belgeyi kaydetmek panele hiçbir şey göndermez.

#### Yeni panel incelemesi için yerel taslak

Yaratıcı kayıt ve bütçe değişikliği doğrulandığında [taslak aracı](../araclar/pilot_revision.py) v2 metni, planı ve kadrajı korunarak v3 önerisi hazırlar.

```bash
.venv/bin/python -B -m araclar.pilot_revision --check
.venv/bin/python -B -m araclar.pilot_revision --write
```

İlk komut bellekte çalışır. İkinci komut Mac veri kökündeki `pilot/approval` dizininde `<özet>.v3.json` ile iki sürümü karşılaştıran `<özet>.v3.html` dosyalarını oluşturur. Var olan dosya farklıysa işlem durur. HTML yerel bir okuma kopyasıdır. Taslakta fiyat teklifi veya güncel kota saklanmaz. Değişen maddeler iki sütunda, korunan yanıtlar ayrı bir listede görünür.

`BLOCKED` bu imzasız dosya için beklenen sonuçtur. Araç eksik müşteri alanı, kural uyuşmazlığı veya beklenmeyen engel varsa taslağı yazmaz. Önceki başvurudaki incelemeler, beyan ve izinler taşınmaz. Araç paneli çağırmaz. Yerel v2 arşivi değişmez. Taslağın hazırlanması ile panele gönderimi ayrı adımlardır.

#### v3 başvurusunu doğrulama

Onaylanan imzasız taslak panele bir kez gönderildi. Tekrar göndermeyin. Studio içindeki v2 görüntüsü başvuru geçmişini gösterir. Etkin insan incelemesi Pre-production Review panelindedir. Yerel rapor için güvenilen istemci şu iki komuttan birinin istediği salt okunur yanıtları iletir.

```bash
.venv/bin/python -B -m araclar.pilot_review --stdio --review-only
.venv/bin/python -B -m araclar.pilot_review --stdio
```

İlk komut fiyat ve kota kanıtı gerektirmez. İkinci komut güncel erişim ve fiyatlarla çalışır. Her iki modda da Mac üzerinde `pilot/approval` altında onaylanan taslak ve aynı özete ait `.v3.receipt.json` makbuzu gerekir. [Okuyucu](../araclar/pilot_review.py) üçüncü başvurunun açık maddelerini ve taslağın bütün parçalarını okur. İlk ve son kayıt listesini, iki durum yanıtını, bütçe onayının zamanını ve belge içeriğinin tamamını karşılaştırır. Sürüm, kapsam, cevaplar veya panel durumu değişmişse rapor yenilenmez. Değişen kararı ayrıca inceleyin.

Doğrulanan `.v3.mapping.json` ve HTML raporu Mac'te kullanıcıya özel tutulur. Özgün yaratıcı karar ve bütçe kaydının bağlı olduğu v2 kopyası korunur. v3 panel kaydının kabulü, 70 önerinin insan tarafından onaylandığı anlamına gelmez. Bu okuyucu gönderim, işlem öncesi izin, üretim veya ödeme çağrısı yapamaz. İşçiyi açmadan önce aynı sürüm için insan kararı, etkin çekim izni, güncel sağlayıcı kanıtları ve ayrı bir nihai yönetmen kararı gerekir.

#### v3 yönetmen kontrol listesi

`pilot_review` HTML raporuyla aynı özete bağlı bir `<özet>.review.json` dosyası oluşturur. Bu özel dosyada onaylanan metnin kendisi, anahtar, hesap kimliği, ham teklif ve çalıştırılabilir istek yoktur. Her satırdaki çekim numarası, sağlayıcı, model, bağlantı türü, ayar özeti ve tavan özgün öneriye göre doğrulanır. Her çekim ayrı yönetmen kararı gerektirir.

- `provider_check` yalnız rapor zamanındaki kanıtı gösterir. Fiyatsız görünümde üçü de kapalıdır. Ücretli rotalarda anahtara ait güncel kota zorunludur. Loopling için aynı anahtarın tek klip teklifini, Brioi için yalnız Budget grubunu kontrol edin.
- `panel_checked_at` son inceleme okumasıdır. `expires_at` en eski sağlayıcı veya panel gözleminin süresini ve varsa daha erken teklif sonunu hesaba katar. Fiyat değiştiğinde veya süre dolduğunda dosyayı yenileyin.
- `budget_revision_matches` [v3 işçisinin](SUBMISSION_WORKER.md#v3-gönderim-koşulları) başvuru numarası, sürüm ve üç çekim için tanımlı sağlayıcılarla eşleşmesini gösterir. Bu alanın doğru olması etkin bir çekim izni sağlamaz. İşlem anındaki çalışma, kural kümesi, dönem ve panel izni ayrıca denetlenir.

#### v3 onay rehberi

`pilot_review --stdio --review-only` ile oluşturulan yerel HTML, üçüncü başvurudaki her yanıtın kaynak alanlarını, önceki sürümden değişen metinleri ve kapsam dışı kuralların gerekçelerini gösterir. Metinler ve karşılaştırmalar bu Mac’te kalır. JSON kontrol listesine aktarılmaz. Raporu açmak, katlanmış bölümleri okumak veya dosyayı yenilemek kararı değiştirmez.

1. Pre-production Review panelinde **Oturum başvuruları** altında çalışma kodunu, **3. başvuru · v3** etiketini ve planı doğrulayın. **Yerel form** ayrı bir taslaktır.
2. **Tek seferde onay** bölümünde **Kararları ve kaynakları incele (70)** listesini açın. **Proje beyanı ve planlar** içindeki tek planı, 16 bölümdeki bütün önerileri, kaynaklarını ve **Kapsam dışı gerekçeleri (15)** listesini inceleyin.
3. Özellikle dış hizmetlere iletim ve kullanım koşullarını, ses sınırını, arşiv kararını ve deneme başına tavanları kontrol edin. Açık risk, eksik izin veya soru varsa imzalamadan **Soru bırak** ile belirtin. Yalnızca onay yetkisi olan ve beyanın tümünü doğrulayan kişi **70 maddeyi onayla ve oturumlara aç** seçeneğini kullanabilir. Bu işlem teslim, üretim veya harcama başlatmaz.

Çekim iznini ayrıca [salt okunur panel istemcisiyle](#bağlı-paneli-salt-okunur-doğrulama) gözlemleyin. Komut, aynı çalışmaya filtrelenmiş `status → inbox (works) → status` isteklerini JSON satırlarıyla iletir. İstemci her adımda panelin güncel yanıtını döndürür.

```bash
.venv/bin/python -B -m araclar.pilot_release --stdio
```

- `no_release` iki durum okumasında da izin bulunmadığını ve başvurunun insan incelemesinde olduğunu gösterir.
- `release_observed` için iki okumadaki etkin kararın, dönemin, kural sürümünün, planın ve iznin aynı başvuru ve panel kaydıyla eşleşmesi gerekir. Bu dal yalnızca sentetik olumlu yanıtlarla sınandı.
- `unverified` eksik, değişen, çelişkili veya tanınmayan yanıtları belirtir. Güncel kaydı yeniden inceleyin.

Üç durumda da araç izin saklamaz ve işçiyi açmaz. Her çekim öncesinde ayrı yönetmen onayı, güncel sağlayıcı kanıtları ve işlemle eşleşen canlı izin denetimi gerekir.

#### Canlı kota doğrulaması

`sh araclar/install_loopling_price.sh --quota` Mac'te ayrı **Pictal Quota** aracını kurar. Önce çevrimdışı örnekleri sınar. Mevcut Pictal Quote uygulamasını değiştirmez. Anahtar Zinciri, ilk okumada her sağlayıcı için yerel onay isteyebilir. Anahtarı kopyalamayın. Yalnız Mac üzerinde, güncel erişim raporundan, iki konsolun limit kontrolünden, Brioi rota denetiminden ve yerel bütçe kararından sonra çalıştırın.

Yeni Swift derlemesi önbellekten gelen yaşlı yanıtları, çelişkili Brioi kota zarflarını, boş Loopling hesap ve anahtar kimliklerini ve gönderilen anahtardan farklı bir öneki reddeder. Kurulu uygulamaların yerini kendiliğinden almaz. Ağ ve Anahtar Zinciri kullanmadan her iki yapılandırmayı da sınamak için `swift -D PRICE_TEST araclar/loopling_price.swift` ve `swift -D PRICE_TEST -D QUOTA_VERIFY araclar/loopling_price.swift` çalıştırılabilir.

```bash
.venv/bin/python -B -m araclar.pilot_quota --loopling
.venv/bin/python -B -m araclar.pilot_quota --brioi
.venv/bin/python -B -m araclar.pilot_review --stdio
```

Son komut [salt okunur panel istemcisini](#bağlı-paneli-salt-okunur-doğrulama) gerektirir. Her sorguda yeni bir doğrulama kodu kullanılır. Hatalı veya yarıda kalan okuma eski doğrulamayı düşürür. Yalnız sınırlı, bütçeyle bire bir eşleşen ve tamamen kullanılmamış anahtarı kabul edin.

- [Brioi resmî istemcisi](https://github.com/brioi-ai/brioi-mcp/blob/178051a51e3528530ab04337f5ae0faf0602ce95/src/brioi-client.mjs#L255-L283) ile aynı `GET /api/usage/token/` yolu kullanılır. USD başına 500.000 birim üzerinden tam sayılar karşılaştırılır. Grup seçimi ayrıca konsolda kontrol edilir.
- [Loopling hesap okuması](https://loopling.ai/developers/docs/get-account) `GET /v1/me` üzerinden sınırı, kullanımı, açık blokeleri ve kullanılabilir tutarı sent olarak denetler. Aynı anahtarla yalnız `clip_models` ve `clip_quote` çağrılır. Klip için geçerli ayarlar ve kesin fiyat eşleştirilir. Teklif kodu, hesap kimliği ve bakiye araçtan çıkmaz.
- Studio ortak görünümünde yalnız tarife bilgisi bulunur. Anahtar doğrulamasının sonucu Mac'teki özel yönetmen dosyasındadır. Teklif, tarife, kapsam veya süre değiştiğinde yeniden okuyun. Dosya gönderim yetkisi vermez.

#### Teklif süresi dolduğunda yönetmen incelemesi

`.venv/bin/python -B -m araclar.pilot_decision --stdio --review-only` aynı salt okunur panel akışını ve özgün yaratıcı onayı gerektirir. Fiyat kaynaklarına başvurmaz. Özel raporda yalnız onaylı anahtar tavanları, üç öneri, varsa pilota özgü fiyat kararı ve yerel bütçe önerisi ve insan incelemesi bekleyen yanıtlar görünür. Panel okumasının süresi ayrıca gösterilir. Tutarlar güncel tarife veya kullanılabilir bakiye değildir. Bu dosyayla gönderim, izin veya fiyat kilidi oluşturulamaz. Normal `--stdio` akışı güncel fiyat kanıtı aramaya devam eder.

Studio'da **Pilot approval checklist** süre dolduğunda sağlayıcıları ve gerekli kontrolleri gösterir. Eski erişim ve ücret bilgileri gizlenir. [Kota esaslı alternatif](SUBMISSION_WORKER.md#brioi-için-kota-önerisi) yalnız ayrı fiyat kararıyla değerlendirilebilir.

#### Bağlı paneli salt okunur doğrulama

`.venv/bin/python -B -m araclar.pilot_decision --stdio` her adımda standart çıktıya bir adet `tool` ve `arguments` nesnesi yazar. Güvenilen istemci yalnız aşağıdaki kapsamları kabul eder ve bağlı panelin yapılandırılmış yanıtını standart girdiye tek JSON satırı olarak iletir. Ham yanıtı ekrana, komut satırı argümanına veya dosyaya taşımayın.

| Okuma | Kapsam |
| --- | --- |
| `film_agency_status` | Yalnız `demo-D01-S04`. İlk ve son durumda etkin çekim kararı bulunmamalı |
| `film_agency_inbox` | Aynı çalışma ve `view=works`. Her iki okumada aynı tek kayıt |
| `film_agency_review` | Aynı çalışma ve başvuru 2. Önce `view=issues`, sonra `view=draft` sayfaları. İlk konum sıfır. Sonraki konum önceki parçaların toplam UTF-16 uzunluğuna eşit olmalı |

Çıkış kodu 0 ve `brief_sha256` dosyanın oluşturulduğunu gösterir. Çıkış kodu 2 durumunda doğrulanamamış girdilerle rapor hazırlanmaz. HTML yalnız yerel, doğrulanmış başvuru ve fiyat özetlerinden oluşturulur. Panel iletileri ve yönlendirmeleri rapora girmez. İlk okuma ile sağlayıcı denetiminden daha eski olanı sürenin başlangıcıdır.

### Pilot teklifleri ve insan incelemesi

**Pre-production Review**, Çekim Öncesi başvurusunun İngilizce adıdır. Başvuru 3, v3, plan PILOT480 için paneldeki çalışma, gönderim zamanı, kural sürümü, istem, 70 öneri ve 15 kapsam dışı kararı yerel makbuzla karşılaştırın. Yetkili kişi beyanı, kararları ve kaynakları ayrı inceler. Belgenin geçmesi, insan incelemesi, etkin çekim kararı ve her işlem için güncel ön kontrol ayrı koşullardır. Kullanıcıdan ayrıca açık üretim ve bütçe izni gerekir. Bu görünüm izin vermez.

1. Önce konsoldaki anahtar gruplarını ve kalan limitleri kontrol edip erişim raporunu yenileyin. Güvenilir yerel istemci, Mac'te `backend.pilot_quotes --scope` çıktısını ve Studio'nun doğrulanmış `draft` yanıtını [readPilotEstimates](../clients/pilot-estimates.mjs) işlevine verir. Son iki argüman, bağlı Higgsfield ve [Brioi genel MCP](https://brioi.com/en/mcp/) istemcilerinin salt okunur araç çağrılarıdır. Sadece sentetik pilotun parametreleri Higgsfield'a gider. Brioi'ye istem veya medya gitmez.
2. Higgsfield için sıfır kredilik `estimate_video_cost` yanıtı, değişmeyen ayarlar ve güncel Unlimited kapsamı gerekir. Teklif kimliği tutulmaz. Brioi için `estimate_cost` yalnız genel tahmin verir. Birim ve toplam tutarın ikisi de seçilen hesap tarifesiyle eşleşmelidir. Budget grubunda kaynak doğrulaması varsayılmaz.
3. [Loopling erişim kuralı](https://loopling.ai/developers/guides/kling-4.5-api-access) uyarınca geçerli anahtarı desteklenen ve erişilebilir model kartıyla birlikte değerlendirin. Bu kanıt güncel kapasiteyi garanti etmez. [Model kartı](https://loopling.ai/developers/models/kling-4.5?tab=api) ve hesap kademesi bir hesap tarifesi sağlar. Başka bir aracın fiyatını REST işlemi için kullanmayın. Teklif almak için iş oluşturmayın. Kling sesi açık üretir. Görüntüyü sessiz inceleyin, ses izini kaydedin ve ayrıca izin verilmeden kullanmayın veya teslim etmeyin.
4. İşlevin süzülmüş JSON sonucunu standart girdiden Mac'teki `.venv/bin/python -B -m backend.pilot_quotes --record` komutuna verin. Ham yanıtı, anahtarı veya teklif kimliğini iletmeyin. Süre ilk gözlemden itibaren 15 dakikadır. Tarife, pilot, istek özeti veya erişim kaydı değişirse eşleşme geçersiz olur. Geçerli bir teklif kontrolü olmadan da hesap tarifeleri ayrı görülebilir.

```bash
set -o pipefail
.venv/bin/python -B -m backend.pilot_quotes --scope
# Erişim raporunu ve süzülmüş teklif denetimini ayrı aktarmak için
.venv/bin/python -B -m backend.provider_projection --export | docker compose exec -T app python -B -m backend.provider_projection
.venv/bin/python -B -m backend.pilot_quotes --export | docker compose exec -T app python -B -m backend.pilot_quotes --import
```

Her ücretli anahtar için tek denemenin hesap tarifesi yukarıya tam sente yuvarlanır. Önerilen tutar anahtarda **kalan** gerekli tutardır. Mevcut limite eklenecek tutar, toplam bütçe veya ödeme izni değildir. [Loopling toplam sınırında](https://loopling.ai/developers/docs/billing) önceki harcamalar ve açık blokeler ayrıca hesaba katılır. Okuma komutları anahtar limitlerini değiştirmez. Seçilen yolun fiyat koşulu, gerçek taşıma ve izinler doğrulanana kadar çekim kapalı kalır. Otomatik tekrar ve ücretli geçiş yoktur.

### Yanıt kesilirse

Sağlayıcı kimliği kayıtlı bir sentetik deneme için `preview_status` yalnız durum sorgusunun biçimini üretir. Higgsfield için tek kimlikli `jobs_wait`, Brioi ve Loopling için kimlikle sınırlı GET hazırlanır. Metin, başvuru gövdesi ve tekrar anahtarı durum sorgusuna girmez. Bu sorgular da sağlayıcıya gönderilmez.

- Kimlik yoksa yeni iş veya tahmini kimlikle sorgu oluşturulmaz. İş ve olası ücret birlikte uzlaştırılır.
- Kimlik biliniyorsa yanıt kesildiğinde aynı kimlik korunur. Aynı durum tekrar gelirse kayıt ilerletilmez. Başka bir işe ait yanıt kabul edilmez.
- Tamamlanma bildirimi yerel makbuz, dosya doğrulaması, kalite kabulü ve ücret bilgisi yerine geçmez. Sonuç adresi yalnızca yanıt biçimi kontrolünde kullanılır.

## Her sağlayıcı için değerlendirme şablonu

Bir raporda bir sağlayıcı, model, rota, çözünürlük ve paralellik düzeyi kullan. Aday iki sağlayıcıda aynı model ve referans modu yoksa deneyleri ayrı raporla. Kişisel veya özel yapım verisi kullanarak bağlantı testi yapma.

| Kontrol | Devir sırasındaki sonuç | Mac'te eklenecek kanıt |
| --- | --- | --- |
| Yapılandırma | Örnek TOML pasif, yerel doğrulama var | Çakışmasız ad ve URL, etkin salt okunur araçlar |
| OAuth | Mac'te doğrulanmadı | Sağlayıcı, başarılı ya da eksik, tarih. Kimlik bilgisi yazılmaz |
| Ücretsiz okuma | Bu devirde yapılmadı | Yetkili katalog ve varsa ücretsiz bakiye sorgusunun sonucu |
| Çevrimdışı testler | 16 sözleşme testi | Gerçek kuyrukla taklit bağdaştırıcılar, eşzamanlılık ve yeniden başlatma |
| Ücretli üretim | Çalıştırılmadı, yeni harcama 0 USD | Ayrı yetki gerektirir |
| QC aktarımı | Yerel test ve kural kataloğu karşılaştırması | Doğru başvuru, dosya özeti, yetkisiz kapsamın reddi |

## Üç sağlayıcının çevrimdışı hazırlık durumu

Bu görünüm beş rota seçeneğinin eski örnek girdilerini gösterir. Üçlü metin provasını görmek için `--view draft` kullanın. Beş seçeneği karşılaştırmak için yerel hizmet çalışırken şu komutu çalıştırın.

```bash
node clients/pictal.mjs routes --view pilot
```

Aynı rapor MCP'de `pictal_routes` aracına `{"view":"pilot"}` verilerek veya geçerli `X-Session-Id` başlığıyla `GET /api/routes?view=pilot` üzerinden okunur. Seçenek verilmezse olağan rota listesi döner. Rapor yalnızca yerel ayarları inceler. Hesap, panel ve kuyruk kayıtlarına erişmez.

| Sağlayıcı | 480p hedefi | Yerel mod | Prova girdisi |
| --- | --- | --- | --- |
| Higgsfield | Seedance 2.5 | `unlimited` | Metin. Çevrimdışı örnek hesap kapsamını sınamaz |
| Brioi | Kling 4.5 | `multi_reference` | İki örnek görseli temsil eden ayarlar. Yerel model kimliği `kling-4.5-preview` |
| Brioi | HappyWan | `standard` | Video süresi örneği |
| Loopling | Kling 4.5 | `text_or_frames` | İlk ve son kare için örnek kimlikler |
| Loopling | HappyWan | Bilinmiyor | Yerel rota yok. Sağlayıcının güncel kataloğu kontrol edilmedi |

`offline_fixture` yerel prova ayarının bulunduğunu, `reference_kind` örnek girdinin türünü gösterir. `reference_source=mock` olan satırlarda gerçek medya kullanılmaz. Aynı görsel referansların bütün modellerde kullanıldığı kanıtlanmadığı için `aligned_references_verified=false` kalır. `unavailable` durumunda `reason` alanı eksik, belirsiz veya prova sözleşmesine uymayan rotayı açıklar. Bir sağlayıcıdaki kayıt diğerine taşınmaz.

Raporun ve tüm satırların `allowed` değeri daima `false`, yeni harcama sınırı 0 USD'dir. Ortak `blockers` alanı pilotun güncel çekim kararına bağlanmasını, gerçek deneme onaylarını, canlı bağlantıyı ve her işlem için güncel karar, ön kontrol ve üretim iznini kapsar. Satır engelleri katalog, hesap erişimi, Unlimited kapsamı veya fiyat ve harcama yetkisi için hangi kanıtların eksik olduğunu gösterir.

## Daha sonraki ölçüm planı

1. Başlangıç kapasitesi her sağlayıcı için bir iştir. 2, 5 ve 10 eşzamanlı istek, ancak bağımsız pilotta, hesap sınırı ve bütçe doğrulanırsa sırayla değerlendirilir. Bu sayılar üretim ayarı oluşturmaz.
2. Sağlayıcı, model, referans tipi, çözünürlük, çıktı süresi, maliyet birimi ve bağımsız deneme sayısını kaydet. Kuyruk ve üretim sürelerini ayır. Zaman damgaları yoksa ayrı süreler uydurma. P50 ve P95 için örnek sayısı ile en yakın üst sıra yöntemini bildir. Küçük örnekler kapasite garantisi vermez.
3. Tamamlanan, zaman aşımına uğrayan, bekleyen ve başarısız iş sayılarını göster. Bilinmeyen ücreti ayrıca raporla. Tahmin, gerçekleşen tutar, iade, kabul edilen kullanılabilir saniye ve bunların maliyetini ölç. Kullanılabilir süre sıfırsa birim maliyeti tanımsız bırak.
4. İzinli örneklerin karşılaştırmasında kimlik sürekliliği, fiziksel gerçekçilik, temas, Türkçe telaffuz, tonlama ve dudak senkronu değerlendirilsin. Kaynak SHA-256, kural, ilk ve son kare ve inceleyen kişinin gözlemini bağla. Ölçülmeyen maddelere geçti yazma.
5. Sonuçları, yapılandırmayı, OAuth'u, ücretsiz okumayı ve ücretli üretimi ayrı ayrı bildir. Test edilmemiş hizmeti hazır olarak işaretleme.

## Onaylı v3 ve yönetmen dosyası

`araclar.pilot_release --stdio` durum, başvuru listesi ve tekrar durum okur. Tekil insan kararı listede bulunur. İki durum yanıtı aynı etkin izni ve başvuruyu göstermelidir. Kararın çalışma, deneme, kural sürümü, zaman, kapsam ve adetleri doğrulanır. Çelişkili veya eksik bilgi işlemi durdurur. Bu kontrol işlem öncesi izin istemez.

`araclar.pilot_released_brief --stdio` aynı canlı okumayı tekrarlayıp fiyat, kota, bütçe değişikliği ve özel rota eşleştiğinde yerel yönetmen dosyası üretir. Dosya oluşturulmadan hemen önce yerel Studio şeması ve v3 döneminin paneldeki izinle eşleşmesi salt okunur denetlenir. İşler tutarsızsa, bir pilot denemesi açılmışsa veya açık bir mutabakat varsa dosya oluşturulmaz. Özel HTML ve JSON, pilotun onay dizininde bulunur. Dönem ve izin belirteçleri dosyaya kopyalanmaz. Dosya kesiti, somut işlem için güncel teklif ve ayrı yönetmen kararı gerekliliğini kaldırmaz. Eski v2 arşivi korunur. Süresi geçen dosyalar yalnız geçmişi gösterir.

## Eksik hesap kanıtı varken hazırlık

`python -B -m araclar.pilot_hold --stdio` güncel v3 izni ile onaylanan taslağı, aynı teklif kapsamını, iki konsol sınırını ve hesap tarifelerini yeniden karşılaştırır. Yalnız ücretli rota kanıtlarından biri eksikse özel bir `.hold.html` dosyası oluşturur. Bu dosya son onay veya işçi girdisi olamaz. Mac dışına gönderilmez. Bağlantı testi, ön kontrol veya gönderim başlatmaz.

Loopling Playground üzerinden alınan tek kliplik teklif, karşılaştırma için ayrı gösterilir. Bu fiyat özel anahtarın kota denetimini veya o anahtarla alınacak teklifi karşılamaz. Brioi için konsoldaki sınır ile hesap tarifesinin eşleşmesi de güncel API kota kontrolünü karşılamaz. Tüm kanıtlar tamamlandığında son yönetmen dosyası için `python -B -m araclar.pilot_released_brief --stdio` kullanılır. İki komut da yeni bir panel okuması ister. Kayıtlı dosya gelecekteki bir işlem için izin sağlamaz.
