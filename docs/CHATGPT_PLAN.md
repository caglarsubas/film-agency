# Pictal içinde ChatGPT planıyla değerlendirme

**MVP kararı** · Öncelik [yerel MCP istemcisinde](PROGRAMATIK_ERISIM.md). Studio içindeki metin incelemesi çevrimdışı kullanılabilir. Canlı çağrı varsayılan olarak kapalıdır. Hesap sahibinin izniyle Pictal’a açık model listesi ve ChatGPT ayarlarında uygulamaya ait kullanım sınırı ayrı ayrı doğrulandı. Kayıt tek başına üretime ya da kredi kullanımına izin vermez. Hesap denetiminin ayrıntıları yalnız yerel kabul kaydında tutulur.

## İki bağımsız bağlantı

Masaüstü istemcisi Pictal araçlarını çağırabilir. Yerel bağlantıdaki metin buluttaki modele ulaşabilir. Yalnızca seçili planın gerekli bağlamı paylaşılır. Oturum kapanınca Pictal kayıtları, yerel kontroller ve kuyruk korunur. Model gerektiren adım bekler.

İkinci seçenek kullanıcının kendi Mac’inde çalışan Pictal için OpenAI’ın belgelediği yerel uygulama akışıdır. Bu yol ayrı izinle plan hakkını kullanabilir. Geçmiş konuşmalar ve anılar aktarılmaz. Ücretli veya uzaktan barındırılan sürüm için uygunluk ayrıca değerlendirilir. [Yerel uygulama kapsamı](https://developers.openai.com/siwc/token-sharing-open-source)

## Studio içinde inceleme

1. Mac’te [katalog](#tek-seferlik-model-listesi-denetimi) ve [kullanım ayarları](#kişisel-hesapta-uygulama-sınırını-kaydetme) birbiriyle eşleşmelidir. Yerel Docker kurulumu çalışırken proje dizininde `node clients/chatgpt-review.mjs --sync` komutuyla yalnız model adlarını, kodlarını, katalog zamanını ve %10 sınırını Studio’ya aktarın. Hesap, kullanım oranı ve izin dosyaları Mac’te kalır. Bu komut ağdan katalog yenilemez. Studio’daki değerler son eşitlemeyi gösterir.
2. [Sentetik pilot](http://127.0.0.1:8777/#work=demo-D01-S04) içinde **ChatGPT review** bölümünü açın. Bir model ve kadraj, devamlılık veya hareket odağı seçin. **Prepare review** bu plan sürümüne bağlı tek bir yerel istek oluşturur. **Cancel review** çalışmaya başlamamış isteği iptal eder.
3. Studio’dan ayrılmadan **Run offline simulation** ile sabit bir örneği görüntüleyin. Bu işlem bir model çağırmaz. Mac işçisini de sınamak isterseniz ayrı bir hazırlıkta **Simulate from the Mac terminal** bölümünde Studio’nun verdiği `node clients/chatgpt-review.mjs --simulate <istek-kimliği>` komutunu proje dizininde çalıştırın. **Refresh** ile sonucu okuyun. Mac işçisi aynı öneriyi örnek bir akış yanıtıyla sınar. Her istek yalnız bir kez kullanılabilir. Ekranda benzetim olarak işaretlenir. Bir modelin kalitesini veya gerçek kullanım hakkını kanıtlamaz.
4. Sonuç yalnızca geniş kadrajın sabitliği, ayakkabıların görünmesi, bileti tutan el, vapur yönü veya güvenlik çizgisinin korunmasıyla ilgili beş öneriden biri olabilir. Öneri yönetmen değerlendirmesi bekler. Çekim talimatını, önceki kararları, panel iznini, bütçeyi veya üretim kuyruğunu değiştirmez.

### Tek bir canlı inceleme

Haftalık sınırı onaylamak veya bir istek hazırlamak tek başına modele veri göndermez. Canlı kullanım için yönetmen ayrıca o çağrıya izin vermelidir. Mac’te çalışma zamanı anahtarı `PICTAL_CHATGPT_SINGLE_REVIEW=1` yalnız o işlem için verildiğinde `--subscription <istek-kimliği>` yolu açılabilir. Yerel terminalde sürüm, model, odak ve metin gösterilir. İstek kimliğiyle birlikte onay ifadesi elle girilir. Her işlemde yeni tarayıcı oturumu, aynı kayıt, aynı hesap, açık plan izni ve güncel model listesi doğrulanır. Yetki belirteci yalnız bellektedir. Web sayfası ve MCP bu yolu çalıştıramaz.

- Pictal, uygulama sınırı gözlemi 15 dakikadan eskiyse, pay tükenmişse, plan kullanımı kapalıysa veya kredi izinleri açıksa durur. Bu süre Pictal’ın yerel önlemidir. Ayar ekranı tekrar kontrol edilerek yeni gözlem kaydedilir. Model listesi canlı olarak sınanabilir. Kullanım yüzdesi ve uygulama sınırına ait anlık bir API denetimi yoktur.
- Sunucuya gönderilebilecek yaratıcı veri yalnız sentetik metin, odak, ilgili kural başlıkları ve önceki bulgu kodlarıdır. Dosya, görüntü, kullanıcı metni, geçmiş sohbet, çalışma kimliği ve araç verilmez. Pictal sabit talimatlarla yalnız bir öneri kodu kabul eder. Akışta bildirilen ek işlemler reddedilir.
- İstek kimliği yalnız bir kez çalışır. Sürüm, öneri sayısı, model kaydı veya izin dönemi değişirse eski sonuç kullanılamaz. Açık sonuç alınamazsa kayıt durdurulur. İşçi çalışırken kapanırsa önce kaydı inceleyin. `running` durumunu yeniden göndermeyin. Yeni katalog eski denemeyi görünümden kaldırır, geçmişi silmez.
- Bu yol modelin Mac üzerinde çalıştığı anlamına gelmez. İzin verilen metin OpenAI’a gider ve dahil olan plan hakkından tüketebilir. Ek ücretli API anahtarı, araç, otomatik tekrar, ücretli yedek model ve video sağlayıcısı yoktur.

### İnceleme sonucunu doğrulama

**ChatGPT review** içindeki son durum yeniden yüklemeden sonra da aynı kalmalıdır. Katalog kontrolü ve izin kaydı yalnız erişimle ilgilidir. HTTP 200 ile açılan akışta hata veya kesinti olabilir. Tamamlanmış sonuç ve geçerli öneri kodu yoksa başarı kaydetmeyin. [OpenAI akış sonu denetimi](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)

- `source=subscription` ve `status=pending` ile aynı istek kimliği, bağlam, sürüm, model, odak ve öneri doğrulanırsa sonuç yönetmene sunulabilir.
- `status=blocked` ve `correction=null` doğrulanmış öneri bulunmadığını gösterir. Aynı istek tekrar gönderilmez. Yeni canlı çağrı için bağımsız onay şarttır. Ekranda görünen sıfıra yuvarlanmış kullanım tek başına isteğin çalışmadığını kanıtlamaz.
- Denetim bitmeden yeni katalog eşitlemeyin. Görünüm en son katalog ve öneri sürümüne bağlıdır. Geçmiş kayıtlar korunur.

Mac’te `node clients/chatgpt-review.mjs --verify-subscription <istek-kimliği>` yalnız okur. Yerel işçi kaydı, güncel sentetik bağlam, katalog ve Studio görünümü birlikte denetlenir. İşlem tarayıcı açmaz, bağlantı iznini yenilemez ve modele istek göndermez. `suggestion_verified=true` ile çıkış kodu 0, doğrulanmış engel veya tutarsız kayıtla çıkış kodu 2 döner. Yalnız `blocked` durumunda boş öneriyle doğrulanmış bir durma kaydı alınır. Başka bir bağlama ait kayıt, simülasyon veya belirsizlik gerçek inceleme sayılamaz.

Canlı işçinin sonraki sürümü terminalde `validation` aşamasının son kontrolünü, işlenen olay sayısını ve tamamlanma olayının denetime ulaşıp ulaşmadığını bildirir. Bu bilgi yeni denemeler için geçerlidir. İlk denemenin ham yanıtı saklanmadı. Bu nedenle hangi denetimin durdurduğu geriye dönük belirlenemiyor. Tanı çıktısı hizmetten gelen metni, olay adını, belirteci veya kimlikleri içermez. `accepted` yalnız akış denetimi içindir. Son kayıt ayrıca Studio’dan okunur.

## Tek seferlik model listesi denetimi

Mac’teki proje kökünde `node clients/chatgpt-catalog.mjs --status` yalnızca en son yerel denetim sonucunu okur. Bağlantı açmaz. Bir önceki kaydın tarihi ve sonucu, bugün erişimin devam ettiği anlamına gelmez. `no_record`, `waiting_for_consent`, `expired` ve doğrulanamayan kayıtlar çıkış kodu 2 döndürür.

Yalnız hesap sahibi başlatmayı açıkça istediğinde `node clients/chatgpt-catalog.mjs --check-catalog` komutunu çalıştırın. Üretilen tek kullanımlık yerel adresi aynı Mac’teki sistem tarayıcısında açın. Adresi, dönüş bağlantısını ve hesap ekranını paylaşmayın. 15 dakika içinde tarayıcıdan Pictal Studio adını ve istenen izinleri kontrol edin. Pictal, onayı kullanıcı adına vermez. Plan yetkisi model listesini aşan bir izin olduğundan, kullanıcı kabul etmeyebilir.

- İstek yalnız dinamik bir 127.0.0.1 portuna döner. Yeni istek için yeni doğrulama değerleri üretilir. Durum, dönüş adresi, tek kullanımlık kod, verilen istemci, imza, hedef kitle, süre, kimlik ve plan kapsamı denetlenir. Çift parametre ve yinelenen dönüş reddedilir.
- İzin verilince yalnız OpenAI kod değişimi, imza anahtarları ve hesap model kataloğu kullanılır. Yönlendirme, otomatik tekrar, API anahtarı, sohbet okuma, çıkarım ve ödeme işlemi yoktur. Studio projeleri ve MCP yanıtları bu akışa girmez.
- `~/FilmAgencyData/chatgpt-plan/` sahibiyle sınırlıdır. Sunucu kimliği, verilen istemci kimliği ve doğrulanmış kullanıcı kimliğinin özeti saklanır. Bu MVP tek yerel kayıt kullanır. Farklı hesaba geçilirse durur. Erişim, kimlik ve yenileme belirteçleri diske yazılmaz. Her yeni denetim yeniden tarayıcıdan geçer. Kullanıcı isterse ChatGPT güvenlik ayarlarından erişimi kaldırabilir.
- `catalog-check.json` içindeki `checked` sonucu, doğrulanmış yetki ve katalog yanıtı anlamına gelir. `listed` yalnızca görünür modelleri, `empty` ise seçilebilecek model olmadığını belirtir. Ham katalogdaki `credit_limit` alanı `unverified` kalır. `--status` ayrı bir ayar kaydını eşleştirirse iki sonucu birlikte gösterir. Uygulama izni reddedilirse veya kimlik doğrulanamazsa model isteği yapılmaz.
- Çevrimdışı sınama için `node --test clients/chatgpt-*.test.mjs` kullanın. Sahte kimlik sağlayıcı ve geçici yerel port kullanılır. Ayrı olarak [masaüstü bağlantısı](DESKTOP_MVP.md#kayıt-bağlantı-ve-ekran) doğrulanır.

## Etkinleştirme için gerekli kanıtlar

1. **Hesap ve onay.** Sistem tarayıcısı, `127.0.0.1` dönüşü, PKCE, tek kullanımlık `state` ve `nonce` kullanılır. Kimlik, çalışma alanı ve verilen izinler doğrulanır. Plan için `offline_access resource.invoke chatgpt.tokens.use.direct` istenir. Kullanıcı ayrı plan iznini vermediyse çıkarım kapalı kalır. Kurulumun sabit `ext_agent_host_id` değeri ve hesaba özgü istemci kaydı korunur. Sırlar yalnız yerel korumalı depoda tutulur. [Kayıt ve izinler](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)
2. **Harcama sınırı.** MVP için seçilen uygulama üst sınırı haftalık hakkın %10’udur. Kaydettikten sonra kullanım sayfasını yeniden yükleyin. Pictal Studio için plan kullanımının açık, seçilen payın %10, uygulamaların kredi kullanma izninin ve otomatik kredi yüklemenin kapalı olduğunu doğrulayın. Kullanılan pay ile üst sınırı karıştırmayın. Bu sınır ilgili uygulamanın kredi kullanmasını engeller. Plan sonrası kredi kullanımı ile otomatik kredi satın alımı ayrı ayarlardır. İkisini de kontrol edin. Bu tercihlerin masaüstü oturumunu da kapsadığını varsaymayın. Business için yönetici izni, koltuk türü ve çalışma alanı sınırı ayrıca geçerlidir. Yalnız kredi kullanan koltuk MVP’ye uygun değildir. [Kullanım ve kredi kontrolleri](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites)
3. **Kapasite.** Uygulama sınırı kota ayırmaz. Plus hesabının beş saatlik sınırı uygulamalar arasında paylaşılır. İncelenen akışta kredi ayarlarını Pictal’dan kesin olarak doğrulayacak bir sorgu belgelenmiyor. Ekranda kayıtlı ayar veya uygunluk doğrulanamıyorsa çağrı yapılmaz. [Hesap ve kullanım](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)
4. **Model.** Seçilen hesabın OAuth erişimiyle `GET /v1/models` üzerinden görünür modeller okunur. Belgelerdeki örnek model adları hesaba erişim kanıtı sayılmaz. Hesap değişince seçim yenilenir. Onaylanan bir deneme yalnız `POST /v1/responses`, `store=false`, `stream=true` ve sınırlandırılmış `input` dizisiyle yapılabilir. Ayrı API anahtarı kullanılmaz. [Model seçimi ve akış](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)

## Salt okunur hesap kontrolü

ChatGPT ayarlarında kullanım ekranından otomatik kredi yükleme durumuna, güvenlik ve oturum açma ekranından Pictal yetkisine ayrı ayrı bakılır. Otomatik yükleme kapalı olsa bile önceden alınmış krediler harcanabilir. Settings → Usage → Connected App Limits → Pictal Studio altında uygulamaya ait kayıtlı haftalık sınırı kontrol edin. Uygulama kaydı veya bu bölüm görünmüyorsa sınır doğrulanamaz. Sıfır bakiye kalıcı harcama sınırı değildir. Bir ayarı görünür kılmak için model çağrısı yapılmaz. Bu durumda izin akışı veya model denemesi otomatik başlatılmaz. Masaüstü MCP kaydı bu izni vermez.

### Kişisel hesapta uygulama sınırını kaydetme

Yalnız [ChatGPT kullanım ayarlarında](https://chatgpt.com/settings/usage) kaydedilmiş değerleri okuyun. Açık hesap ve Pictal Studio satırı kontrol edilir. Plan kullanım izni, seçili haftalık yüzde, o payın kullanılan yüzdesi, uygulamaların bakiye kullanma izni ve otomatik yükleme ayrı alanlardır. Kaydedilmemiş bir düzenlemeyi veya hesap genelindeki kalan haftalık hakkı uygulama sınırı olarak kaydetmeyin.

- Haftalık yüzdelik sınır paylaşılan haktan tüketilebilecek en büyük paydır. Uygulama adına ayrılmış kota veya dolar bakiyesi değildir.
- Kişisel planda %100’ün altındaki bir uygulama sınırı kredi harcamasını uygulama düzeyinde engeller. %100 seçiliyse hesap genelindeki uygulama kredi izni kapalı olduğunda harcama yine engellenir. Otomatik yükleme bundan bağımsızdır. [OpenAI kullanım kontrolleri](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites)
- `node clients/chatgpt-catalog.mjs --record-app-limits` standart girdiden tek JSON nesnesi alır. Yalnızca Mac üzerindeki geçmiş gözlemi yazar. ChatGPT ayarlarını değiştirmez ve internet bağlantısı açmaz. `catalog_checked_at` için mevcut `--status` çıktısındaki `checked_at` kullanılır. `observed_at` ayarların okunduğu UTC zamanıdır. Aşağıdaki değerler kurgusaldır.

```json
{
  "source": "chatgpt_settings_usage",
  "app": "Pictal Studio",
  "catalog_checked_at": "2026-01-01T10:00:00.000Z",
  "observed_at": "2026-01-01T10:03:00.000Z",
  "plan_enabled": true,
  "weekly_limit_pct": 10,
  "used_pct": 5,
  "allow_app_credits": false,
  "automatic_reload": false
}
```

`--status` çıktısında `observed_in_settings` yalnız tarihli bir gözlemi gösterir. `app_limits.credit_use` için olası değerler `plan_disabled`, `blocked_by_app_limit`, `blocked_by_account` ve `possible`. Son değer mevcut kredinin veya ödeme yetkisinin kanıtı değildir. Kullanıcı, istemci, Mac, katalog veya gözlem içeriği değiştiğinde eski eşleşme kullanılmaz. Yerel özet yanlış eşleşmeyi önlemeye yardım eder. Bu kayıt OpenAI imzalı bir yetki belgesi değildir. Her etkinleştirme kararından önce ayarlar yeniden kontrol edilmelidir.

`node clients/chatgpt-catalog.mjs --report` eşleşen kayıtlardan `~/FilmAgencyData/chatgpt-plan/pictal-plan-review.html` üretir. Kendi kendine yenilenmeyen bu özel dosyada katalog ve gözlem saatleri yer alır. Dosyayı, yerel hesap kayıtlarını ve denetim çıktısını depoya koymayın. MCP, sunucu ve üretim işçisi bu kayıtlara erişmez. Hiçbir değer tek başına çıkarım başlatamaz.

## Kalite kontrolü ve kesinti

Video, ses ve transkripsiyon bu akışta desteklenmiyor. Uygun modele metin, görüntü veya dosya girdisi verilebilir. Dosya yükleme API’si, barındırılan MCP, dosya arama, kod yorumlayıcı, görüntü üretimi ve yerleşik bilgisayar kullanımı kapsam dışıdır. Modelin desteklediği özel işlevler ad alanlarında tanımlanabilir. İlk denemede araçlar ve web araması kapalı tutulur. [Önizleme sınırları](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)

İleride görüntü desteği açılırsa önce sentetik kesitte [yerel ölçümlerden](../backend/review_scan.py) kare numarası ve zamanlama farkı seçilir. Görüntü destekleniyorsa yalnız paylaşımı onaylı sentetik sınır kareleri eklenir. Ham video, özel kareler ve tanımlayıcılar Mac’te kalır. Sonuç yalnız güncel sürüme bağlı bir düzeltme önerisi olabilir. İnsan onayı, 85 kural, bütçe ve sağlayıcı işlemleri bu yoldan değiştirilemez.

Akış ortasında bile hata oluşabilir. Yalnız `response.completed` ardından doğrulanmış içerik öneriye dönüşebilir. İzin reddi, bağlantı kaybı, yarım yanıt, 429 kota sınırı veya 503 kullanım bilgisinin alınamaması halinde değerlendirme durur. Kayıt korunur. Otomatik tekrar, kredi satın alma, ücretli modele geçiş ve video gönderimi yoktur. Video sağlayıcılarının bütçesi ayrıdır. [Hata ve kurtarma](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery)
