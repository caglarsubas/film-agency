# İlk taslak pilotu

## Tek plan, üç bağımsız deneme

Aynı beş saniyelik İngilizce istem 480p ve 16:9 için üç ayrı gövdeye dönüştürülür. Yalnızca metin kullanılır. Dışarıdan dosya, kullanıcı istemi, anahtar veya adres kabul edilmez. Provanın kendi sentetik yapım ve bölüm kaydı vardır. Çalışma `D01-S04`, başvuru 2, plan `PILOT480`. Hesap başına kapasite doğrulanmadığından her sağlayıcı için en fazla bir iş planlanır.

| Çekim | Hedef | Yerel bağdaştırıcı | Canlı denemeden önce doğrulanacak |
| --- | --- | --- | --- |
| T01 | Higgsfield · Seedance 2.5 | MCP `generate_video` parametreleri. Geçmişte gözlenen `seedance_2_5`. `use_unlim=true`, `use_credits=false` | Güncel model, metin modu ve bu hesapta tam ayarların Unlimited kapsamında olması. Ücretli geçiş yok |
| T02 | Brioi · HappyWan | [İstek](https://docs.brioi.com/english/2556109m0) ve [durum](https://docs.brioi.com/english/2552252m0) için `happywan` | Hesabın erişimi, fiyat teklifi ve harcama izni. Zaman aşımında otomatik tekrar yok |
| T03 | Loopling · Kling 4.5 | [İstek](https://loopling.ai/developers/docs/create-video-generation), [durum](https://loopling.ai/developers/docs/get-video-generation) ve [tekrar anahtarı](https://loopling.ai/developers/docs/idempotency) için `kling-4.5` | Hesabın erişimi, fiyat teklifi ve harcama izni. Tekrar anahtarı aynı hesap ve denemeyle sınırlı |

Ortak metinde iskelede bekleyen yolcu sağ elindeki kırmızı bileti kaldırıp indirir. İki ayakkabı görünür kalmalı, yolcu sarı çizginin gerisinde durmalı, vapur soldan sağa ilerlemeli ve kamera sabit kalmalı. Sonradan izinli görüntü edinilirse bunları ayrı ayrı ilk, orta ve son karelerde ve hareket boyunca inceleyin. Kimlik, el teması, ayak kayması, nesne sürekliliği ve kamera hareketini zaman damgasıyla kaydedin. Görüntüsü olmayan denemelerde kalite sonucu bilinmiyor. Modeller farklı olduğu için gözlenen farklar tek başına sağlayıcıya yüklenemez.

### Çevrimdışı çalıştırma

```bash
.venv/bin/python -B -m backend.panel_rehearsal
.venv/bin/python -B -m backend.pilot_queue
```

İki komut da geçici PostgreSQL kümesi kullanır. İkinci komut başvuru, kural, karar, panel kodu ve planı sentetik kaynakla karşılaştırır. Bir karşılaştırma, üç iş, üç deneme, üç reddedilen alma işlemi, `idempotent=true` ve `failed=0` beklenir. Geçici küme kapanınca prova kayıtları kaldırılır. Kullanıcının kalıcı kuyruğunda iş açılmaz. İş parmak izi ile gönderim gövdesinin SHA-256 özeti ayrıdır. İkisi de canlı işlem doğrulaması yerine geçmez.

Çalışan yerel hizmette `node clients/pictal.mjs routes --view draft` istekleri JSON olarak döndürür. [API ve MCP](PROGRAMATIK_ERISIM.md) aynı çıktıyı sağlar. `estimate` alanları yalnızca `fixture-text-v1` test tarifesindendir. Gerçek fiyat `live_estimate_usd=null` kalır. Harcama tavanı 0 USD. Hesaplara bağlanan taşıma katmanı kapalıdır. Çalışan bir gönderim komutu yoktur.

Bağlı panelde henüz sentetik pilotun eşleşen kaydı yok. İlk dış adım, test panelinde tam eşleşen kaydı yalnızca okumak. Arşiv çalışmaları ayrı kapsamda kalır. Önce hesap, katalog ve teklif kontrol edilir. Her gerçek üretim işlemi ayrıca güncel karar, o isteğe özel ön kontrol ve açık yetki gerektirir. Bunlardan biri eksikse deneme başlamaz.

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
| Higgsfield | Seedance 2.5 | `unlimited` | Metin. Model kimliği ve Unlimited kapsamı doğrulanmadı |
| Brioi | Kling 4.5 | `multi_reference` | İki örnek görseli temsil eden ayarlar. Yerel model kimliği `kling-4.5-preview` |
| Brioi | HappyWan | `standard` | Video süresi örneği |
| Loopling | Kling 4.5 | `text_or_frames` | İlk ve son kare için örnek kimlikler |
| Loopling | HappyWan | Bilinmiyor | Yerel rota yok. Sağlayıcının güncel kataloğu kontrol edilmedi |

`offline_fixture` yerel prova ayarının bulunduğunu, `reference_kind` örnek girdinin türünü gösterir. `reference_source=mock` olan satırlarda gerçek medya kullanılmaz. Aynı görsel referansların bütün modellerde kullanıldığı kanıtlanmadığı için `aligned_references_verified=false` kalır. `unavailable` durumunda `reason` alanı eksik, belirsiz veya prova sözleşmesine uymayan rotayı açıklar. Bir sağlayıcıdaki kayıt diğerine taşınmaz.

Raporun ve tüm satırların `allowed` değeri daima `false`, yeni harcama sınırı 0 USD'dir. Ortak `blockers` alanı pilotun dış eşlemesini, gerçek deneme onaylarını, canlı bağlantıyı ve her işlem için güncel karar, ön kontrol ve üretim iznini kapsar. Satır engelleri katalog, hesap erişimi, Unlimited kapsamı veya fiyat ve harcama yetkisi için hangi kanıtların eksik olduğunu gösterir.

## Daha sonraki ölçüm planı

1. Başlangıç kapasitesi her sağlayıcı için bir iştir. 2, 5 ve 10 eşzamanlı istek, ancak bağımsız pilotta, hesap sınırı ve bütçe doğrulanırsa sırayla değerlendirilir. Bu sayılar üretim ayarı oluşturmaz.
2. Sağlayıcı, model, referans tipi, çözünürlük, çıktı süresi, maliyet birimi ve bağımsız deneme sayısını kaydet. Kuyruk ve üretim sürelerini ayır. Zaman damgaları yoksa ayrı süreler uydurma. P50 ve P95 için örnek sayısı ile en yakın üst sıra yöntemini bildir. Küçük örnekler kapasite garantisi vermez.
3. Tamamlanan, zaman aşımına uğrayan, bekleyen ve başarısız iş sayılarını göster. Bilinmeyen ücreti ayrıca raporla. Tahmin, gerçekleşen tutar, iade, kabul edilen kullanılabilir saniye ve bunların maliyetini ölç. Kullanılabilir süre sıfırsa birim maliyeti tanımsız bırak.
4. İzinli örneklerin karşılaştırmasında kimlik sürekliliği, fiziksel gerçekçilik, temas, Türkçe telaffuz, tonlama ve dudak senkronu değerlendirilsin. Kaynak SHA-256, kural, ilk ve son kare ve inceleyen kişinin gözlemini bağla. Ölçülmeyen maddelere geçti yazma.
5. Sonuçları, yapılandırmayı, OAuth'u, ücretsiz okumayı ve ücretli üretimi ayrı ayrı bildir. Test edilmemiş hizmeti hazır olarak işaretleme.
