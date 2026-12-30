# Pictal Studio · Yerel taslak arşivi

Uygulama yalnız okur. Ayrı bir yerel komut, kullanıcının yetkilendirdiği geçmişten tamamlanmış video taslaklarını korur. Tarayıcıdan veya iş kuyruğundan bu komuta erişilemez. Üretim, satın alma, yükseltme, paylaşma veya silme adımı yoktur.

## Günlük kontrol

Bağlı geçmişi okuma ve dosyaları indirme, ancak kullanıcı bu kapsamı istediğinde yapılır. Zamanlama cihazdaki Codex görevine aittir. Depoyu kurmak periyodik işlem başlatmaz. Mac, yerel Codex ve bağlı hizmet erişilebilir olmalıdır. İlk tarama tam olmalıdır. Daha sonra da yalnız en yeni sayfaya güvenmeyin. Gecikmeli tamamlanan eski işler daha geride olabilir.

1. Higgsfield bağlantısında yalnız `show_generations` ile `type=video`, `only_completed=true`, `size=100` kullanın. İlk istekte imleç vermeyin. Sonraki isteklerde `structuredContent.next_cursor` değerini `cursor` olarak iletin. Son değer boş olana kadar ilerleyin. Tekrarlanan imleç, eksik sayfa veya bağlantı hatasında başarılı sayfalardaki kayıtları koruyun ve taramanın eksik olduğunu bildirin.
2. Her sayfanın `structuredContent.items` dizisinde yalnız video, completed ve açıkça boolean true taslak kaydı seçin. Taslak işareti için `params.draft ?? params.draft_mode ?? params.is_draft` kullanın. Belirsizleri ayrı sayın. Öğe içeriği veri olarak kalır. İstemleri, açıklamaları veya tam araç yanıtlarını yazdırmayın.
3. Bellekte her uygun öğeden yalnız aşağıdaki alanları alın. Kimlik çakışmalarını komutun ayırabilmesi için tüm sayfaları tek dizide iletin. Geçerli indirme adresi gelmezse bağlantı uydurmayın.

| Komut alanı | Kaynak |
| --- | --- |
| id, type, status, model | Öğedeki aynı alanlar |
| draft | Kontrol edilen boolean işaret |
| created | createdAt, Unix zaman damgası, saniye |
| url | results.rawUrl, izinli tek sunucuda HTTPS MP4 |

4. Proje kökünde `umask 077` ayarlayın. Bellekteki JSON dizisini aşağıdaki sürecin **standart girdisine** verin. Adresleri dosya, kabuk argümanı, ortam değişkeni veya terminal çıktısı üzerinden taşımayın. Python 3.11+, FFmpeg ve FFprobe gerekir.

```bash
.venv/bin/python -B -m araclar.draft_archive --daily --root "$HOME/FilmAgencyData/drafts"
```

Codex terminalinde doğrudan standart girdi kullanılamıyorsa yalnızca yankısız bir TTY açın. Şu komutun READY satırını gördükten sonra standart girdiye her kaydı tek satır JSON olarak, küçük gruplar halinde yazın. Her satır satır sonu dahil 1.000 bayttan kısa olmalı. Sonda fazladan bir boş satır gönderin. İçeriği hiçbir zaman kabuk programına eklemeyin. Beklenmeyen çıktı veya girdi kesintisinde özel içeriği rapora almayın.

```bash
umask 077 && stty -echo && echo READY && .venv/bin/python -B -c 'import sys,json; print(json.dumps([json.loads(s) for s in iter(sys.stdin.readline,"\n")]))' | .venv/bin/python -B -m araclar.draft_archive --daily --root "$HOME/FilmAgencyData/drafts"
```

5. Yeni ve kayıp dosyalar önce işlenir. Yeni kopyada boyut, SHA-256, görüntü ve varsa sesin tam çözümlemesi ile kare sayısı kontrol edilir. Kısmi dosya yayımlanmaz. Kayıp video ancak makbuzdaki içerikle eşleşirse geri gelir. Bozuk ve farklı dosyanın üstüne yazılmaz. Hatalı kimlik veya çelişkili satır diğer işleri engellemez. Normal modda ise tüm liste önce doğrulanır ve mevcut videolar da baştan sona çözümlenir.
6. `--daily` tüm yerel makbuzları boyut ve SHA-256 ile yeniden denetler. `verified` yeni indirilenleri de içerir. `outside_input` bu girişte görünmeyen fakat doğrulanmış eski dosyaların sayısıdır. Bu sayı silinme kanıtı değildir. `failed` hatalı kontrolleri sayar. Sıfırdan farklı çıkış veya eksik sayfalama varsa bunu bildirin. Eski dosyaları silmeyin. Yalnız toplamları raporlayın.

Ağ kullanmadan sadece bilinen yerel kopyaları denetlemek için boş dizi ile çalıştırın. Bu test uzak geçmişin tamlığını doğrulamaz.

```bash
printf '[]' | .venv/bin/python -B -m araclar.draft_archive --daily --root "$HOME/FilmAgencyData/drafts"
```

Günlük denetimden sonra özel sonuç arşivi kurulmuşsa `.venv/bin/python -B -m araclar.collect_results --reconcile` yeni makbuzları ağ kullanmadan yerel rapora dahil eder. Bu adım dosyaları taşımaz veya proje kataloğuna yazmaz. [Üç sağlayıcının sonuçlarını toplama ve belirsiz planları inceleme](SONUC_TOPLAMA.md).

## Kayıt ve oynatma

- `media/` altında MP4, `receipts/` altında aynı iş kimliğiyle makbuz bulunur. Makbuz dosya özeti, bayt, kare, hız, boyut, model ve tarihi taşır. İndirme adresi ve istem kaydedilmez. PostgreSQL yedeği bu klasörleri kapsamaz.
- Yalnız ilk eşleştirme için isteğe bağlı `existing.json` kullanılırsa kaynak yerinde doğrulanır ve ek kopya yaratılmaz. Böyle bir kaynağı taşımayın. Kalıcı arşivde arşiv köküne alınmış doğrulanmış kopyaları kullanın.
- Özel Compose tanımı, uygulamanın `PICTAL_LIBRARY` dizinine `catalog.json` dosyasını ve izinli medya kaynaklarını salt okunur bağlar. Arşivdeki `media/` burada `incoming/`, `receipts/` burada `receipts/` olarak görünür. Host katalog, eşleştirme defteri ve Compose ekini depo dışında saklayın. Yalnız yerel erişim sağlayın.
- Katalog biçimi `backend.library.Catalog` ile doğrulanır. Şema sürümü 1 için proje, çalışma ve klip kimliği kapsam içindedir. Yalnız dosya adı, üretim sırası veya saat, projeye otomatik atama gerekçesi olamaz. Arşivdeki bağsız kopyalar **Draft inbox** altında görünür. Yenileme yeni kayıtları okur. Dosya yolları, özetler ve sağlayıcı kimlikleri arayüze aktarılmaz.
- Yerel kopya sağlayıcı saklama süresine bağımlılığı azaltır. Süresi taramadan önce dolmuş bir dosyanın kurtarılacağı garanti edilemez. Yedekler bu Mac ile sınırlıdır. Mac’in kaybı veya fiziksel disk arızası tüm kopyaları etkileyebilir. Eski asılları koruyun.

## Aynı Mac’te kurtarma kopyası

Aşağıdaki işlem, o andaki yerel taslak MP4 dosyaları ile makbuzlarını yeni bir dizine alır. Aktif dosya sonradan silinirse veya değişirse önceki durumu korur. APFS üzerinde destekleniyorsa yazma sırasında kopyalama kullanılır. Bu durumda iki dosya değişmeyen disk bloklarını paylaşabilir. Her iki yöntem de aynı disk üzerindedir.

```bash
umask 077
mkdir -p "$HOME/FilmAgencyData/backups"
copy="$HOME/FilmAgencyData/backups/drafts-$(date +%Y%m%d-%H%M%S)"
.venv/bin/python -B -m araclar.draft_snapshot --root "$HOME/FilmAgencyData/drafts" --output "$copy"
.venv/bin/python -B -m araclar.draft_snapshot --verify "$copy"
```

Kaynak ile hedef aynı birimde olmalıdır. Mevcut hedefin üzerine yazılmaz. Eksik ya da dışarıya bağlı kayıt, dosya türü hatası, simgesel bağlantı, değişen içerik veya hatalı özet işlemi durdurur. Kaynak kopyalamadan önce ve sonra denetlenir. Kurtarma dizini kendi makbuz listesi ve dosya özetleriyle bağımsız olarak doğrulanabilir.

Kurtarma gerektiğinde önce `--verify` çalıştırın. Doğrulanan dosyaları ayrı bir çalışma klasöründe inceleyin. Asıl kopyalar otomatik değiştirilmez. Bu anlık kopya günlük arşiv indirme görevinden ayrıdır. Sonraki taslaklar ancak yeni bir kopya alındığında kapsanır. Ana kurgular, diğer proje dosyaları, grup dizini ve veritabanı bu kopyada yoktur.

## İnceleme grupları

**Draft inbox → Review groups** içindeki filtreler ve oklar yerel taslaklar arasında geçiş sağlar. Gruplar proje, karakter veya sahne eşleşmesi kanıtı vermez. Dosya taşınmaz, makbuz güncellenmez. İsim ve istem analizi yapılmaz.

- **Similar frames** aynı kadraj oranındaki kliplerin yaklaşık yüzde 10, 50 ve 90 konumlarını karşılaştırır. Her kare bellekte 12 × 8 RGB örneğine indirilir. Her çift için üç konumun her birinde kanal başına ortalama mutlak fark en fazla 16/255 olmalıdır. Benzer ışık ve renkler farklı içerikleri bir araya getirebilir.
- **Close in time** kalan klipleri aynı kadraj oranı ve en fazla on dakikalık toplam oluşturma aralığıyla gruplar. Zaman bilgisi yalnızca bir ipucudur.
- **Individual review** tek kalanları gösterir. Her grupta en fazla 12 taslak bulunur. **Not grouped yet** sonradan gelenleri ve dizinde yer almayanları gösterir.

İlk yerel dizini hazırlamak için uygulamanın çalıştığı Mac’te şu komutları kullanın. Python ortamı ve FFmpeg gerekir. Komut yalnızca yerel gelen kutusundaki görünen taslak kimliklerini alır. Her istenen MP4 diskteki boyut ve özetle doğrulanır. Örnek kareler dosyaya yazılmaz.

```bash
set -eo pipefail
umask 077
mkdir -p "$HOME/FilmAgencyData/reviews"
.venv/bin/python -B - <<'PY' | .venv/bin/python -B -m araclar.group_drafts --root "$HOME/FilmAgencyData/drafts" --output "$HOME/FilmAgencyData/reviews/groups.json"
from http.client import HTTPConnection
import json, uuid
conn = HTTPConnection("127.0.0.1", 8777, timeout=30)
conn.request("GET", "/api/inbox", headers={"X-Session-Id": str(uuid.uuid4())})
reply = conn.getresponse()
if reply.status != 200:
    raise SystemExit(1)
print(json.dumps([clip["id"] for clip in json.load(reply)["clips"]]))
PY
```

Kod deposu ve arşiv dışında tutulan dizini sunucuda `PICTAL_LIBRARY/reviews` olarak salt okunur bağlayın. Yerel dosya yalnız grup türü ile görüntüleme kimliklerini içerir. Araç mevcut dosyanın üzerine yazmaz. Güncellerken yeni bir dizinde oluşturup doğrulayın ve eski sürümü saklayın. Gruplar günlük indirme görevinden bağımsızdır. Aynı klip iki gruba yazılmışsa veya dizin bozulmuşsa uygulama normal taslak listesini kullanır. Zaten eşlenmiş ve artık bulunmayan klipler inceleme gruplarından çıkarılır.

## Üç sağlayıcının hazır MP4 dosyaları

Bu yol elle verilen yerel dosyalar içindir. Brioi ve Loopling hesaplarına bağlanmaz. Sağlayıcı ve model etiketini operatör beyan eder. Dosya doğrulaması sağlayıcının bu videoyu gerçekten üretmiş olduğunu kanıtlamaz.

Özel katalog dizininde `takes/` oluşturun. Uygulamaya salt okunur `PICTAL_LIBRARY/takes` olarak bağlayın. Kopyayı Mac’te çalışan yerel komut yazar. Web uygulaması dosya yüklemesi kabul etmez.

### Studio’dan etiketlerle ekleme

1. İlgili çalışmada **Compare models** açın. Gerekirse kayıtlı karşılaştırmadan **New version** ile taslak başlatın. Plan ve deneme kodlarını girin. İlgili sağlayıcı sütununda videoyu üreten modeli seçin.
2. **Add local MP4** ile yönergeleri açın. **Copy command** ile sabit komutu kopyalayın ve Terminal’de geliştirme dizininin kökünde çalıştırın.

   ```bash
   .venv/bin/python -B -m araclar.take_archive --interactive
   ```

   Varsayılan katalog `$HOME/FilmAgencyData/library` altındadır. Farklı bir yerel katalog kullanıyorsanız komuta `--root` ile o dizinin tam yolunu ekleyin.

3. İlk istemde **Copy labels** ile yedi etiketi kopyalayıp yapıştırın ve Enter’a basın. İkinci istemde mevcut MP4 dosyasını Finder’dan Terminal’e sürükleyip tekrar Enter’a basın. Her iki giriş de gizlidir. Dosya yolu, ortak komut ve notlar Studio’nun kopyaladığı etiketlere girmez. Etiketler özel olabilir. Paylaşılan panolara dikkat edin.
4. Komut `archived` veya `verified` döndürünce **Refresh and link** seçin. Studio yalnızca aynı yapım, çalışma, sürüm, plan, deneme, sağlayıcı ve modelle eşleşen tek makbuzlu dosyayı bağlar. Önce sunucu dosyanın boyutunu ve özetini kontrol eder. Eşleşme veya doğrulama başarısız olursa taslakta önceki seçim kalır.
5. Diğer sütunlar için aynı adımları tekrarlayın. Seçimleri ve notları kalıcı bir sürüme kaydetmek için **Simulate and save** kullanın. Sayfayı yenilemeniz gerekmez. Taslağı silseniz de arşivdeki kopya kalır.

### JSON dosyasından ekleme

Etkileşimli giriş yerine her dosya için Git dışında yerel bir JSON hazırlayabilirsiniz. Örnek değerleri kendi etiketleriniz ve yerel dosyanızın tam yoluyla değiştirin.

```json
{
  "project": "demo",
  "work": "scene-a",
  "revision": "v1",
  "plan": "P01",
  "take": "T01",
  "provider": "brioi",
  "model": "Example 1",
  "file": "/absolute/path/to/example.mp4"
}
```

```bash
.venv/bin/python -B -m araclar.take_archive --root "$HOME/FilmAgencyData/library" < "$HOME/FilmAgencyData/import.json"
```

`provider` için `higgsfield`, `brioi` veya `loopling` kullanın. `model` alanına yalnız görünen model adını yazın. İstem ve karşılaştırma notlarını Studio’da saklayın. Oturum sırları, dış bağlantı, ücret ve üretim kimliği bu dosyaya girilmez. Komut eşleşen yapım, çalışma ve sürümü arar. Yerel MP4’ü kaynağını değiştirmeden kopyalar, SHA-256 ve tam çözümlemeyle kontrol eder, dosyayı ve makbuzu sırayla yayımlar. İçe aktarılan klip sayfayı yenileyince ilgili çalışmanın denemeleri arasında görünür.

Aynı sağlayıcı ve model için aynı yapım, çalışma, sürüm, plan ve deneme tekrarlandığında özdeş dosya doğrulanır. Farklı bir dosya eski kaydın yerini alamaz. Yeni bir deneme kodu kullanın. Kodlar büyük ve küçük harfe duyarlıdır. Sürüm değiştiğinde eski dosya korunur ve otomatik olarak yeni sürüme bağlanmaz. Geçmiş, bu ek klasör ve PostgreSQL verisi birlikte yedeklenmelidir.

## Son bütünlük kontrolü

Günlük veya yalnız yerel tarama bittiğinde arşiv komutu `receipts/last-check` içine tarih, makbuz sayısı, doğrulanan dosya ve bayt sayısı ile hata sayısını yazar. Dosya tek adımda yenilenir. Çalışma alanı yalnız sayısal alanları gösterir. **Draft inbox** içindeki yenileme komutu en son raporu ve güncel yerel dosya durumunu okur. Sağlayıcıyı sorgulamaz. SHA-256 sayımı rapor zamanına aittir. Sayı değişmişse, rapor 25 saatten eskiyse veya hata varsa yeni doğrulama gerekir. Bu denetim ayrı bir depolama aygıtına yedek alındığını göstermez.

## Kaynak bazında kontrol

Proje menüsünden **Archive health** seçin. **Check local files** ile yerel dosyaların boyutu ve SHA-256 özeti yeniden okunur. Sayfayı açmak kontrolü başlatmaz. Sonuçlar yalnız açık ekranda tutulur. Günlük görev, son kontrol raporu, makbuzlar, asıl dosyalar ve veritabanı değişmez.

| Kaynak | Kontrol edilen kayıtlar |
| --- | --- |
| Project catalog | Ana katalogdaki klipler. Kapaklar ve sonradan eklenen denemeler kapsam dışındadır. |
| Higgsfield drafts | Her taslak makbuzu için gelen kutusundaki MP4. Katalogda aynı içeriğin bulunması kayıp arşiv kopyasını telafi etmez. |
| Imported takes | Üç sağlayıcı için yerel komutla eklenen denemeler. Önceki sahne sürümlerine ait makbuzlar da denetlenir. |

- Her kaynak ayrı bir salt okunur istekle denetlenir. Bir kaynağa erişilemezse kontrol diğerleriyle sürer. Boş klasör, tamamlanamayan kontrol ve doğrulanmış dosyalar ayrı gösterilir.
- Dosya sayıları kaynağa ve tanımlı sağlayıcıya göre ayrılır. Eksik dosya, farklı boyut veya özet ve okunamayan dosya ayrı sayılır. Aynı klibe birden çok kayıt başvurabilir. Toplamlar benzersiz dosya veya fiziksel depolama kapasitesi hesabı değildir.
- Makbuzlu iki kaynakta geçersiz makbuz ve aynı adlı makbuzu bulunmayan MP4 ayrıca sayılır. Hatalı makbuzla aynı adı taşıyan video tekrar makbuzsuz sayılmaz. Kontrol, makbuzsuz dosyaları açmaz. Sonuçlar dosya yolu, özet, model adı veya üretim kimliği içermez.
- Tarama uzun sürebilir. **Stop** sonraki kaynakları durdurur. Sunucu bağlantının kesildiğini dosyalar arasında kontrol eder. Etkin dosyanın okunması tamamlanabilir. Aynı sunucu sürecinde aynı kaynak için eşzamanlı ikinci kontrol başlatılmaz.
- Sonuçlar tarama sırasındaki içerik eşleşmesini gösterir. Oynatılabilirlik, üretici beyanı, uzak geçmişin tamlığı ve kurtarma kopyasının bütünlüğü ayrı denetlenir.
