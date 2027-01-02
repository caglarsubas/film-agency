# Pictal · Film Agency

Pictal Studio yerel bir yapım çalışma masasıdır. [Güncel durum ve testler](PROGRESS.md) · [Yapım düzeni ve model karşılaştırma](docs/YAPIM_MODELI.md) · [Yerel arşiv ve oynatma](docs/TASLAK_ARSIVI.md) · [Kuyruk sözleşmesi](docs/M3.md) · [Prova kanıtı](docs/CEVRIMDISI_PROVA.md)

[ChatGPT Desktop ve Mac Codex](docs/DESKTOP_MVP.md) için sentetik planı okuyan yerel MCP profili kullanılır. Pictal kayıtları ve kararları saklar. [ChatGPT planını Pictal içinde kullanma](docs/CHATGPT_PLAN.md) için hesap izni, model listesi ve uygulama sınırları ayrı denetlenir. Yerel sonuçları `node clients/chatgpt-catalog.mjs --status` ile okuyun. [Sentetik pilotta](http://127.0.0.1:8777/#work=demo-D01-S04) **ChatGPT review** ile model ve inceleme odağı seçilir. [Çevrimdışı prova](docs/CHATGPT_PLAN.md#studio-içinde-inceleme) sonucunu yönetmen değerlendirir. Canlı çıkarım ve ek kredi kullanımı kapalıdır.

**Studio'da çekim gönderimi kapalıdır.** [Üç sağlayıcılı gönderim işçisi](docs/SUBMISSION_WORKER.md) Studio dışında çalışır. İnceleme ve düzeltme döngüsü sentetik verilerle sınanır. Ayrı [sağlayıcı denetimi](docs/PILOT.md#salt-okunur-sağlayıcı-denetimi) katalog, genel tarife ve hesap kapsamını salt okunur sorgular. GEÇER sonucu çekim izni vermez. Uygulamada üretim, ücretli deneme, hesap girişi veya uzak panel yazımı için uç yoktur. İsteğe bağlı özel katalog yerel videoları salt okunur oynatır. Önceden üretilmiş taslakları koruyan komut, uygulamadan ayrı çalışır. Bu depo herkese açıktır. Özel paketleri ve kişisel verileri depoya eklemeyin.

Özel katalog açıkken **Sample workspace** seçeneğiyle örneklere geçin. **Route test → Three-provider pilot preview** alanında ortak istemi, üç çekimi ve bağlantı öncesi eksikleri açabilirsiniz. Türkçe karşılığı **Rota provası → Üç sağlayıcılı pilot önizlemesi**. [Pilot](docs/PILOT.md) seçilen yapımdan bağımsız sentetik bir örnektir. Bu panel kayıt oluşturmaz. **Provider access and pricing** ile [son yerel denetimi](docs/PROGRAMATIK_ERISIM.md#pilotun-son-bağlantı-denetimi) açabilirsiniz.

[Collected videos](http://127.0.0.1:8777/#collected) üzerinde üç sağlayıcının [yerel sonuçlarını ve çekim eşleşmelerini](docs/SONUC_TOPLAMA.md) inceleyin. [Needs review](http://127.0.0.1:8777/#collected/review) içindeki [çelişkili kayıtlar](http://127.0.0.1:8777/#collected/conflicts) olası planlarla gösterilir. Brioi ve Loopling sorguları kimliği bilinen işlerle sınırlıdır.

[Archived takes](http://127.0.0.1:8777/#archived-takes) ile geçmiş çekimleri sağlayıcıya ve sahneye göre izleyebilirsiniz. [Pilot videos](http://127.0.0.1:8777/#pilot-videos) aynı pilot plana ait üç denemeyi gösterir. İki veya üç yerel video hazır olduğunda **Play all** ile birlikte oynatın. [Pilot dosyası ekleme ve karşılaştırma](docs/PILOT.md#pilot-videolarını-izleme) · [Sağlayıcı sonucunu otomatik eşleme](docs/PILOT.md#sonuçları-otomatik-eşleme)

Özel katalog açıkken bir yapımda **Compare models** ile aynı planın Higgsfield, Brioi ve Loopling ayarlarını karşılaştırabilirsiniz. Kaydettiğiniz ortak istem ve sağlayıcı notları bu Mac’in PostgreSQL veritabanında sonraki oturumlarda da açılır. **Filter versions** ile kayıtlı karşılaştırmaları plan, deneme ve modele göre süzebilirsiniz. **Compare with** ile [iki sürümün ayarlarını ve inceleme notlarını yan yana görebilirsiniz](docs/YAPIM_MODELI.md#iki-sürümü-inceleme).

Arşivdeki MP4 dosyaları diskte kalır. **Add local MP4** ile [mevcut bir videoyu taslağa bağlayabilirsiniz](docs/TASLAK_ARSIVI.md#üç-sağlayıcının-hazır-mp4-dosyaları). **Archive health** ile [katalog ve arşiv kopyalarını ayrı ayrı kontrol edebilirsiniz](docs/TASLAK_ARSIVI.md#kaynak-bazında-kontrol). Gerçek gönderim yapılmaz.

[Yerel API, CLI ve MCP kullanımı](docs/PROGRAMATIK_ERISIM.md) · `node clients/pictal.mjs shot-checks --table` tüm projelerin özetini getirir. CLI ve MCP varsayılan olarak salt okunurdur.

**Project checks** tüm çalışmaları kurgu ve miks sürümlerine göre listeler. Kaynak adına tıklamak o kurgunun çekim panosunu açar. Aynı kare aralıkları farklı çıktılarda tekrar edebilir. İşaretler bölüm veya inceleme noktası da olabilir.

[Yerel ajan incelemesi](docs/PROGRAMATIK_ERISIM.md#yerel-ajan-incelemesi) iki görsel eleştiriyi, ses, ışık, kurgu ve kalite ölçümlerini aynı planda gösterir. Yapımcı önerileri yönetmenin kararını bekler.

[Feedback & fixes](http://127.0.0.1:8777/#repairs) altında ilgili sahne ve planı seçin. **Lessons from previous cuts** önceki geri bildirimi, müdahaleyi ve sonucu gösterir. Kılavuzdaki kareye not ekleyin, korunacak ayrıntıları belirleyin ve varsa başka bir yerel denemeyi karşılaştırın. Plan bağlantısı son karşılaştırmayı kaydedilen karelerde açar. Yeni deneme önerisi yalnız metin hazırlar. [Ajanların uygulayacağı sıra ve programatik erişim](docs/PROGRAMATIK_ERISIM.md#geri-bildirim-ve-düzeltme-geçmişi)

Bir çalışma için senaryo eşlemesi yüklendiğinde **Active script** güncel plan sırasını ve sürelerini gösterir. Kılavuz kareleri önceki kurguya ait olabilir. **Inspect guide frames** ile kanıta gidin. **Compare within guide** aynı kurgudan ikinci bir anı gösterir. [Sürüm değişiminde eski notların ve adayların durumu](docs/PROGRAMATIK_ERISIM.md#senaryo-ve-kılavuzu-eşleme)

**Semantic continuity** (Anlamsal süreklilik) işaretli kurgunun çekim panosunda görünür. [Yönetmen notlarına bağlı durumları ve görüntü ipuçlarını](docs/PROGRAMATIK_ERISIM.md#yönetmen-notlarıyla-süreklilik) ayrı inceleyebilirsiniz. Bir gözleme tıklayınca yanındaki kareyle karşılaştırılır. Önizleme oynatıcıyı ilgili kareye götürür. Otomatik ölçümlerle insan kararları ayrı tutulur.

**Storyboard** ile [işaretli bir kurgunun planlarını ve sürümlü notlarını](docs/YAPIM_MODELI.md#çekim-panosu) açabilirsiniz. **Contact sheet** her planın orta karesini gösterir. **Shot checks** altında [Çekim Öncesi sorularını açabilir, kayıtlı notları karşılaştırabilir ve açık bulguları süzebilirsiniz](docs/YAPIM_MODELI.md#çekim-öncesi-ve-plan-kontrolleri).

Plan işaretleri olan bir klipte **Review cut boundaries** ile [kesme noktalarını inceleyebilirsiniz](docs/YAPIM_MODELI.md#kesme-noktalarını-inceleme). Önizlemelerden birini seçtiğinizde oynatıcı ilgili kareye gider. İki işaretli planın birleştiği yerde **Continuity** ile [karelere bağlı bulgu kaydedip tekrar inceleyebilirsiniz](docs/YAPIM_MODELI.md#süreklilik-bulguları).

**Draft inbox** içindeki [inceleme grupları](docs/TASLAK_ARSIVI.md#inceleme-grupları) görüntü benzerliğine ve oluşturma zamanına göre öneriler sunar. Klipler doğrulanana kadar eşleşmemiş kalır.

## Dil ve Pictal marka kiti

İlk açılışta arayüz İngilizce ve koyu temadadır. Üstteki güneş veya ay düğmesi iki görünüm arasında geçiş yapar. Tema tercihi sekmeler arasında eşitlenir. **TR** ile Türkçe, **EN** ile İngilizce seçin. Tercih bu tarayıcıda saklanır. Taslaklar ve sorular yazıldıkları dilde kalır. İngilizce açıklamalar, 85 özgün ölçüte kimlikleriyle bağlanır. Kural motoru ve etkinlik koşulları aynı kalır.

Depoyu tek başına derlediğinizde Pictal adı düz metinle görünür ve sistem yazı tipleri kullanılır. Özgün marka kitiniz varsa derlemeden önce aşağıdaki komutu çalıştırın. Arşivi depo dışında tutun.

```bash
python3 -B araclar/marka.py "/path/to/Pictal Brand Kit.zip"
```

Araç üç logo, üç yazı tipi ve iki lisansın SHA-256 değerlerini denetler. Mevcut farklı bir dosyanın üzerine yazmaz. Yalnız doğrulanan dosyalar yerel arayüze eklenir. Yerel derlemeyi veya imajı yayımlamayın. Kit ve özel yapım geçmişi Git dışında kalır.

## Docker Compose ile açma

Uygulama ve veritabanı için `unless-stopped` kullanılır. İlk kurulumdan sonra Docker kapanırken çalışan bu iki hizmet, Docker yeniden başladığında tekrar açılır. Elle durdurulan hizmetler kapalı kalır. Var olan hizmetleri tekrar açmak için `docker compose start --wait db app` kullanın. Bu komut diğer projeleri başlatmaz. Docker genelinde çalışan hizmetleri `docker ps` ile ayrıca kontrol edin. Başka projelerin yeniden başlatma ayarları kendi yapılandırmalarına bağlıdır.

Aşağıdaki komutlar yalnız temel örnek kurulumu içindir. Yerel arşivi daha önce bağladıysanız uygulamayı yeniden oluştururken aynı Compose proje adı ve ek yapılandırma dosyalarını kullanın. Medya, makbuz ve isteğe bağlı inceleme dizini salt okunur kalmalıdır. Şema geçişinden önce [veritabanı yedeğini](#veritabanı-yedeği-ve-geri-yükleme) alın. Geri dönüşte kullanılacak uygulama imajı da veritabanındaki uygulanmış geçişleri tanımalıdır.

Komutlar depo kökünde çalışır. İlk derleme, eksikse temel imajları ve Python ile npm bağımlılıklarını indirir. Üretim hesabı veya API anahtarı gerekmez. İsteğe bağlı port ayarı [.env.example](.env.example) dosyasında bulunur.

```bash
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps
```

[Çalışma masasını açın](http://127.0.0.1:8777). **Coastal line** (Kıyı Hattı) ve **Lost frequency** (Kayıp Frekans) yapımlarının ikisinde de S04 vardır. Kıyı Hattı'nda ayrıca S06 bulunur. Bir taslağı kaydedip sahne değiştirin. Tarayıcıyı yenileyince sekme ve çalışma bağlamı korunur. Sekme kapanırsa oturum kimliği kaybolabilir. Bu yerel oturum düzeni bir kullanıcı kimlik doğrulama sistemi değildir.

**Route test** (Rota provası) bölümünde Brioi veya Loopling seçilebilir. Prova tutarları sentetiktir. Örnek tarife gerçek fiyatı, hesap erişimini veya kullanılabilir kapasiteyi göstermez. İki doğrulanmamış aday devre dışıdır. **Rules** (Kurallar) bölümünde 85 ölçütün tamamı ve başvuruya göre etkin olanlar görülebilir.

Yalnız uygulamanın `127.0.0.1` portu yayımlanır. PostgreSQL 16, TCP dinlemeden paylaşılan yerel soketle çalışır. Veriler kalıcı `postgres_data` birimindedir. Sürüm geçişleri ve başlangıç kayıtları tekrar çalıştırılabilir. Geçmiş geçişlerin içeriği değiştirilirse başlangıç durur.

```bash
docker compose stop
docker compose up -d --wait --no-build --pull never
```

Dolu BuildKit önbelleği ve yerel temel imajlarla, bağımlılık indirmeden yeniden derlemek için aşağıdaki komutu kullanın. Bu ad aynı dizinde varsayılan Compose proje adını kullanan mevcut kurulum içindir.

```bash
docker build --network=none --pull=false --build-arg OFFLINE=true -t film-agency-dev-app:latest .
docker compose up -d --wait --no-build --pull never
```

## M1 salt okunur panel denetimi

Önce Mac’te bağımsız ve çevrimdışı bir prova çalıştırabilirsiniz. PostgreSQL komut satırı araçları ve hazırlanmış Python ortamı gerekir.

```bash
.venv/bin/python -B -m backend.panel_rehearsal
```

Komut geçici PostgreSQL kümesi kurar ve her senaryoda gerçek eşleme aracını ayrı bir süreçte salt okunur çalıştırır. Panelin yerine sabit sentetik yanıtlar kullanır. Üç eşleşme ile eski sürüm, yanlış çalışma ve okuma sırasında değişen kararın üçer kez reddedilmesi beklenir. Çıkış kodu 0, `synthetic=true`, `failed=0` ve `allowed=false` başarılı provayı gösterir. Bağlı panelde olumlu eşleşme ayrıca doğrulanmalıdır.

Yerel arayüz panel yanıtlarını taklit eder. Ayrı komut satırı aracı yalnızca üç sentetik çalışma kodunu kabul eder. Çalışan Compose ortamında bir yetkili istemci aşağıdaki süreci başlatabilir.

```bash
docker compose exec -T app python -B -m backend.panel_check D01-S04
```

Diğer örnekler `D01-S06` ve `D02-S04`. Araç kendi başına ağa çıkmaz. Her adımda standart çıktıya bir JSON isteği yazar ve standart girdiden tek satırlık bir JSON nesnesi bekler. Etkileşimli kullanımda yanıtları elle yapıştırmayın. Yetkili istemci kodu ve filtreleri doğrulayıp yalnız gerekli yapılandırılmış alanları boru üzerinden iletmelidir. Her yanıt en fazla 256 KiB olabilir.

1. Yerel bağlam ve panel kodu uyuşursa `film_agency_status` o kod için okunur.
2. Aynı çalışma kodu ve `view=works` filtresiyle `film_agency_inbox` okunur. Sorular veya toplu listeler istenmez.
3. Aynı kodun durumu tekrar okunur. Yerel bağlam, iki durum yanıtı, tekil liste kaydı, sürümler ve kural sayıları karşılaştırılır. Plan kimlikleri durum yanıtında benzersiz ve sahne kapsamında olmalıdır. Listeyle plan sayısı karşılaştırılır.

Son satırdaki `result.state` değeri `matched` olduğunda çıkış kodu 0, diğer karşılaştırma sonuçlarında 2 olur. Boş liste ve engelli durum `not_found`, boş liste ve etkin durum `inconsistent` döndürür. `allowed` tüm durumlarda `false` kalır. Bu geçici okuma işleminde kalıcı eşleme, eşitleme veya çekim izni oluşturulmaz. [Çevrimdışı testler](#çevrimdışı-testler) bu akışı kayıt eklemeden sentetik yanıtlarla sınar.

[Offline rehearsal](http://127.0.0.1:8777/#pilot-rehearsal) üç sentetik zamanlama videosunu ayrı bir galeride gösterir. [Çevrimdışı provayı çalıştırma ve yerel kurulum](docs/PILOT.md#üç-sağlayıcıyı-birlikte-prova-etme)

### Studio'da pilot başvurusunu açma

[Pre-production Review](http://127.0.0.1:8777/#work=demo-D01-S04) sayfasında **Pilot approval checklist** bölümünü açın. [Yerel onay listesi](docs/PROGRAMATIK_ERISIM.md#pilot-onay-listesi) aynı beş saniyelik deneme için hangi fiyatın teklif, hangisinin hesap tarifesi veya tahmin olduğunu ve her anahtarda ne kadar kullanılabilir limit gerektiğini gösterir. Güncel kayıt yoksa tutarlar gizlenir. v2 eşleme testi sıfır üretim ve sıfır harcama kapsamındadır. Bütçe değişikliği yeni inceleme gerektirir.

[Pilot başvurusu](http://127.0.0.1:8777/#work=demo-D01-S04) içindeki **Provider access and pricing** bölümünde son denetimin zamanını, Unlimited kapsamını ve beş saniyelik hesap tarifelerini kontrol edin. **Why live generation is blocked** bölümünde limit, model erişimi, kapasite, teklif ve izin engellerini inceleyin. Her iki görünüm de [yerel raporu](docs/PROGRAMATIK_ERISIM.md#pilotun-son-bağlantı-denetimi) okur. Sayfayı açmak sağlayıcılara istek göndermez.

[Pilot başvurusu](http://127.0.0.1:8777/#work=demo-D01-S04) bu Mac'teki Studio'da açılır. [Ana sayfadaki](http://127.0.0.1:8777/) **Pilot submission** bağlantısı da aynı görünüme gider. D01-S04 örnek çalışma alanındaki bağlantı taslağı korumak için ayrı sekmede açılır.

Studio, Çekim Öncesi paneliyle daha önce eşleşmiş v2 başvurusunun yerel kopyasını gösterir. İstem, başvuru zamanı, 70 karar ve kaynakları burada incelenebilir. Örnek alandaki 68 kurallı prova bağımsızdır. Görünüm paneli canlı sorgulamaz, çekim izni vermez ve yeni başvuru göndermez. Kopya eksikse veya doğrulanamazsa kayıt açılamaz.

Yerel kopya isteğe bağlıdır. Yalnızca eşleme, makbuz ve imzasız v2 belgesi hazırsa depo kökünde çalıştırın. Dosya özel veri dizininde kalır.

```bash
(
  set -eu
  umask 077
  dir="$HOME/FilmAgencyData/pilot"
  tmp=$(mktemp "$dir/studio-pilot.XXXXXXXX")
  trap 'rm -f "$tmp"' EXIT
  .venv/bin/python -B -m backend.pilot_snapshot --export > "$tmp"
  mv "$tmp" "$dir/studio-pilot.json"
)
```

Docker için yerel `.env` dosyasındaki `COMPOSE_FILE` listesinin sonuna `:compose.pilot.yaml` ekleyin. Mevcut özel katalog ayarlarını koruyun. Liste yoksa `COMPOSE_FILE=compose.yaml:compose.pilot.yaml` kullanın. Güncel uygulama imajıyla `docker compose up -d --no-deps --no-build --pull never --wait --force-recreate app` çalıştırın. Bağlanan tek ek dosya salt okunurdur. Kopyayı yenilediğinizde uygulamayı bu komutla yeniden oluşturun.

### Pilot başvurusunun eşlenmesi

[Başvuru eşlemesi](backend/pilot_record.py) paneldeki belgenin aynı çalışma, istem, sürüm ve plan olduğunu doğrular. Yetkili istemci önce durumu ve tek çalışma için gelen kutusunu okur. Ardından kesin başvuru numarasıyla `film_agency_review` ve `view=draft` kullanır. Parçaları sırayla birleştirir. Her parçada aynı çalışma, başvuru, sürüm, tarih ve ardışık `next_offset` doğrulanır. Sonunda listeyi ve durumu yeniden alır.

`verify(local, receipt, inbox, header, draft, second_inbox, before, after)` yerel imzasız dosya, ilk gönderim makbuzu ve yeni okumalardaki tüm belgeyi karşılaştırır. `application_matched` ile `no_release` birlikte geçerli olabilir. M1'in başvuru eşlemesi burada tamamlanır. Canlı çekim kararı ayrıca gerekir. Pilot sessiz ve kırmızı bilet bir aksesuardır. Pilotun 70 etkin ve 15 kapsam dışı maddesi, 68 maddelik eski yerel karar provasından bağımsızdır.

### Pilotun bağlı panelde denetlenmesi

`.venv/bin/python -B -m backend.pilot_mapping` bağımsız geçici PostgreSQL üzerinde yalnız `D01 / E01 / D01-S04` örneğini denetler. Panel kodu `demo-D01-S04`, başvuru 2, senaryo `v2`, sahne `S04`, aranan plan `PILOT480`. Durum, tek çalışmanın listesi ve tekrar durum olmak üzere yukarıdaki üç okuma ile çalışır. Aracı yetkili bir istemciyle kullanın. Her yanıttan yalnızca [okuyucunun tanımladığı alanları](backend/pilot_mapping.py) seçin. Komut bir panel kaydı veya kuyruk işi açmaz.

Aynı komutun `--report` seçeneği son satıra denetim zamanını, `pilot_id` değerini ve `expected` alanında sabit yerel kapsam ile üç denemenin istek özetlerini ekler. Panelde gözlenen sonuç yalnız `result` alanındadır. Ham karar, karar kimliği ve istem kaydedilmez. [Yetkili istemci örneği](docs/PROGRAMATIK_ERISIM.md#bağlı-mcp-istemcisinden-okuma) iki köprünün nasıl kullanılacağını gösterir.

Boş liste ve `NO_RELEASE` için sonuç `not_found`. Aynı sayıda farklı plan, eski başvuru, farklı karar sürümü veya sayfalanmış liste de olumlu sonuç vermez. Yerel örneğin karar sürümü bir prova değeridir. Gerçek panel farklı bir karar sürümü atadığında bağımsız olarak doğrulanmış yerel bağ gerekir. İlk yanıttan sürüm kopyalayıp eşleşme üretmeyin. Her sonuçta üretim izni kapalıdır.

### Arşiv ve pilot eşlemesi

Yerel arşiv istemcisi [synchronize](backend/panel_archive.py) işlevine üç okuyucu verir. Birincisi yapım, bölüm, çalışma, panel kodu, yapımın paneldeki adı, sahne, başvuru, sürümler, kural ve plan sayılarını ve kaydedilmiş plan kodlarını bağımsız kaynaklardan kurar. Diğer ikisi yalnız bu koda ait durum ve filtreli çalışma listesini okur. Özel kaynakları kod kökü dışında tutun.

1. İlk turdaki iki durum ve aradaki liste tutarlıysa sonuç `observed` olur. Yerel kapsam ve çalışma başına karar sürümü, etkin karar kimliği ve sıralı plan listesi özetlenir. Dönen karşılaştırma özetini yalnız yerelde saklayın. Ham yanıt veya izin taşımayın.
2. Yeni okuma turunda önceki özeti `baseline` olarak verin. Kapsam ya da karar değiştiğinde eski eşleme geçersizdir. `archive_matched` bugünkü arşiv bağını doğrular. Geçmişte kaydedilmeyen karar sürümüne ilişkin bir sonuç vermez. Her durumda `allowed=false`.
3. [Pilot provası](docs/PILOT.md) kendi sentetik başvurusunu ve planını doğrular. Uzak pilot kaydı bulunmadığında geçmişte eşleşen bir çalışma onun yerine kullanılamaz.

## Veritabanı yedeği ve geri yükleme

Çalışma dosyaları ve yedekler aynı Mac’te tutulur. PostgreSQL yedeği yerel medya dosyalarını içermez. [Taslak kurtarma kopyası](docs/TASLAK_ARSIVI.md#aynı-macte-kurtarma-kopyası) ayrı hazırlanır.

Compose verisini kod kökü dışında tutun. Aşağıdaki komutlar yeni bir yedek dosyası ve ayrı bir geri yükleme veritabanı oluşturur. Çalışan veritabanını değiştirmez. Yalnızca kendi güvenilir yedeğinizi açın. Bu işlem ham medyayı yedeklemez.

```bash
set -e
umask 077
backup_dir="${FILM_DATA_DIR:-$HOME/FilmAgencyData}/backups"
mkdir -p "$backup_dir"
dump="$(mktemp "$backup_dir/film.XXXXXXXX")"
docker compose exec -T db pg_dump -Fc -U film_app -d film_agency > "$dump"
copy="film_restore_$(date +%Y%m%d_%H%M%S)"
docker compose exec -T db createdb -U film_app "$copy"
docker compose exec -T db pg_restore --no-owner --exit-on-error --single-transaction -U film_app -d "$copy" < "$dump"
docker compose exec -T db psql -U film_app -d "$copy" -c 'SELECT project_id,work_id,current_attempt FROM works ORDER BY 1,2'
```

## Yerel Python ve PostgreSQL ile geliştirme

Docker kurulumundan bağımsız bir geliştirme ortamıdır. İki çalıştırma biçimi aynı portu kullanır. Aynı anda birini çalıştırın. Python 3.12, Node 24 ve PostgreSQL araçları (`initdb`, `pg_ctl`, `pg_dump`, `pg_restore`) gerekir. FFmpeg ve FFprobe sentetik QC testlerinde kullanılır.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-test.txt
(cd frontend && npm ci --ignore-scripts --no-audit --no-fund && npm run build)
export FILM_DATA_DIR="$HOME/FilmAgencyData"
.venv/bin/python -B -m backend.local start
.venv/bin/python -B -m uvicorn backend.main:app --host 127.0.0.1 --port 8777 --no-proxy-headers --no-access-log
```

Bu yöntem `FILM_DATA_DIR/postgres` altında ayrı bir küme ve `socket` altında kullanıcıya özel bir Unix soketi oluşturur. Varsayılan veri kökü `~/FilmAgencyData` dizinidir. Veri kökü kod dizininin dışında olmalıdır. Aşağıdaki komutlarda aynı veri kökünü kullanın. Envanter provası yalnız örnek üst verileri kaydeder. İkinci çalıştırmada aynı kimlik ve sürüm için yeni kayıt oluşmaz.

```bash
.venv/bin/python -B -m backend.inventory
dump="$(.venv/bin/python -B -m backend.local backup)"
.venv/bin/python -B -m backend.local restore-copy "$dump"
.venv/bin/python -B -m backend.local stop
```

## Çevrimdışı testler

Hazırlanmış bağımlılıklarla herkese açık kaynak kodu üzerinde şu denetimler çalışır. Tarayıcı için yerel Chromium ve Playwright gerekir. Gerekirse `FILM_CHROMIUM` değişkenine çalıştırılabilir dosyanın yolunu verin. Atlanan testleri sonuçta ayrıca kontrol edin.

```bash
(cd clients && npm ci --offline --ignore-scripts --no-audit --no-fund && npm --offline test)
(cd frontend && npm --offline test && npm --offline run build)
python3 -B -m unittest -v m3.test_contract
.venv/bin/python -B -m backend.local test backend.tests.test_api backend.tests.test_library backend.tests.test_library_browser backend.tests.test_boundary_review backend.tests.test_continuity backend.tests.test_continuity_browser backend.tests.test_storyboard backend.tests.test_after_cut backend.tests.test_semantic backend.tests.test_take_scan backend.tests.test_take_constraints backend.tests.test_take_framing backend.tests.test_take_motion backend.tests.test_take_access backend.tests.test_storyboard_browser backend.tests.test_project_checks_browser backend.tests.test_studio backend.tests.test_draft_archive backend.tests.test_draft_snapshot backend.tests.test_take_archive backend.tests.test_inbox backend.tests.test_group_drafts backend.tests.test_review_groups_browser backend.tests.test_archive_health backend.tests.test_archive_health_browser backend.tests.test_comparisons backend.tests.test_comparison_browser backend.tests.test_comparison_import backend.tests.test_comparison_filters backend.tests.test_version_review backend.tests.test_readonly backend.tests.test_panel_rehearsal backend.tests.test_localization backend.tests.test_mapping backend.tests.test_browser backend.tests.test_inventory backend.tests.test_queue backend.tests.test_restart
```

Tam devirde özel panel bağlantılı özgün `kurallar/index.html` ve kardeş `../film-agency-qc` yerelde bulunur. Bunlar herkese açık depoya konmaz. QC'nin kendi sanal ortamında NumPy ve SciPy gereklidir. Tam test betiği geçici PostgreSQL kümeleri oluşturur. Çalışan yerel hizmete bağlanmaz. İsteğe bağlı özel envanter sayımı yalnız toplamları gösterir.

```bash
bash araclar/cevrimdisi.sh
python3 -B araclar/yayin_kontrolu.py
```

İkinci komut Git ve Gitleaks ile dışlama örneklerini, geçerli dalın geçmişini ve sıradaki commit'i denetler. Dosya listesini de gözden geçirin. Özel envanter, medya, izinler, gerçek oturum verileri ve hesap bilgileri hiçbir commit'e girmemelidir.

Dağıtımın ilk bütünlük denetimi yalnız temiz paketin kökünde `bash BASLAT.command --check` ile yapılır. İlk doğrulamadan sonra çalışma ağacını aynı özetlere geri döndürmeyin. Temiz kopyanın başlatıcısına `--existing` ile geliştirme dizininin tam yolu verilerek salt okunur karşılaştırma yapılabilir. Dağıtım başlatıcısı uygulama sunucusunu çalıştırmaz.
