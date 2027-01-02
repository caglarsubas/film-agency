# Pictal Studio · Masaüstü kararı ve geçiş planı

**Kabul edilen mimari** · Pictal tek operasyon platformudur. Proje geçmişi, senaryo sürümleri, 85 kural, inceleme bulguları, yönetmen kararları, yetki, bütçe, kuyruk ve arşiv Pictal'da kalır. Mevcut Çekim Öncesi panelinin canlı izin kontrolü, eşdeğer kontroller kanıtlanana kadar korunur. Masaüstü bir konuşma istemcisidir. Sohbet geçmişi kalıcı kayıt olarak kullanılmaz.

Yönetmen kararının gerekli olduğu noktada öneri bekler. Bağlantı kesildiğinde mevcut yerel incelemeler ve kayıtlar kullanılabilir. Konuşma gerektiren adım uygun istemci gelene kadar durur. Böylece sürekli açık bir model gereksinimi kalkar. Mevcut yerel ölçümler, denetim ajanları, işlem öncesi izin ve ücret mutabakatı değişmez. [Studio içinde inceleme](CHATGPT_PLAN.md#studio-içinde-inceleme) ayrı bir Mac işçisiyle çalışır. Yerel prova açıktır. Canlı çıkarım kapalıdır.

## İlk bağlantı

[OpenAI masaüstü MCP kılavuzu](https://learn.chatgpt.com/docs/extend/mcp) aynı bilgisayardaki ChatGPT Desktop ve Codex'in paylaşılan yapılandırmasını açıklar. Masaüstü uygulamasında Settings → MCP servers altında STDIO seçin. Bir kez kayıt yeterlidir. Bu örnek yol yerine kurulu Node ve çalışma dizininin mutlak yollarını kullanın. CLI ile aynı sunucu zaten kaydedildiyse ikinci kez eklemeyin.

```toml
[mcp_servers.pictal_studio]
command = "/absolute/path/to/node"
args = ["/absolute/path/to/film-agency-dev/clients/mcp.mjs", "--desktop"]
env = { PICTAL_PORT = "8777" }
enabled_tools = ["pictal_desktop_context"]
```

- Sunucu dinleme portu açmaz. İstemci, mevcut FastAPI hizmetine yalnız 127.0.0.1 üzerinden erişir. Web istemcisi, uzaktan MCP, tünel, ikinci panel veya OAuth gerekmez.
- ChatGPT Desktop'ta yerel bilgisayarı kullanan yeni bir oturumda `/mcp` ile araçları kontrol edin. Yalnızca `pictal_desktop_context` görünmelidir. Gerekirse ayarlardan yalnız ilgili sunucuyu yeniden başlatın. Örnek istek “Pictal'daki güncel sentetik planı oku. Hangi düzeltmeler inceleme bekliyor?” Kapsamı doğrulanmamış bir hesapta ücretli deneme yapmayın.
- Aynı ayarı kullanan Mac Codex'in durumu ayrıca denetlenir. Bir komutun yerel API'ye yanıt vermesi, masaüstü uygulamasındaki hesabın bağlı olduğunu göstermez. Model kullanmadan iki istemciyi ayrı sınamak için aşağıdaki prova kullanılabilir.
- Kaydı kaldırmak için yalnız ayarlardaki `pictal_studio` girdisini kaldırın. Stüdyo kayıtları ve mevcut onay süreci korunur.

## Yetki ve veri sınırı

Yerel MCP aracının yanıtı buluttaki konuşmaya gidebilir. Bu yüzden varsayılan masaüstü profili yalnızca kurgusal D01 / D01-S04 / PILOT480 planını okur. Kapsam kimliği, sabit örnek metin, ilgili beş kural başlığı, en son iki inceleme sonucu ve en fazla beş bekleyen düzeltme döner. Bilinen örnek bulgu kodlanır. Serbest not, video, kare, anahtar, fiyat, dosya yolu, oturum ve canlı izin değeri paylaşılmaz. Tanınmayan kapsam veya şema reddedilir. Genel katalog ve özel inceleme araçları bu profilde yoktur.

| İşlem | Yerel HTTP | CLI | Masaüstü MCP |
| --- | --- | --- | --- |
| Bağlamı oku | GET /api/v1/desktop/context | `desktop-context` | `pictal_desktop_context` |
| Öneriyi kaydet | POST /api/v1/desktop/proposals | `propose-correction --allow-local-writes` ve JSON standart girdisi | `pictal_propose_correction` |

Yazma için sunucu açıkça `PICTAL_DESKTOP_PROPOSALS=1` ile başlatılmalı, MCP süreci `--desktop --allow-proposals` kullanmalı ve istemcinin izin listesinde öneri aracı bulunmalıdır. Bu ayarlar normal kurulumda kapalıdır. Ayrıcalıklı genel `--allow-local-writes` seçeneği masaüstü profiliyle birleştirilemez. Sunucuda `PICTAL_DESKTOP_PAUSED=1` yeni önerileri de kapatır. Bu düğme kota ölçmez. MVP'de Pictal hiçbir model çağrısı başlatmaz. Erişim, kredi ve kota kontrolü dış istemcinin sorumluluğundadır.

Öneri girdisi güncel `revision`, `context_id`, `proposal_version` değerinden alınan `base_version`, yeni bir UUIDv4 `request_id` ve tek `correction` kodudur. İzinli kodlar `lock_wide`, `show_shoes`, `right_hand`, `ferry_direction` ve `hold_line`. Sabit kadraj, ayakkabıların görünmesi, sağ el, vapur yönü ve çizginin gerisinde kalma ayrı önerilerdir.

Aynı kimlik ve içerik aynı makbuzu döndürür. Değişen istek, aynı düzeltmenin tekrarı, eski sürüm veya eski bağlam 409 alır. Sessiz yeniden deneme yoktur. [Studio ekranında](http://127.0.0.1:8777/#work=demo-D01-S04) Desktop proposals bölümünü yenileyin. Bekleyen öneriler etkin planı değiştirmez. Araçlar insan kararını kaydedemez ve sağlayıcıya iş açamaz.

## Geçiş ve geri dönüş

| Aşama | Çıkış kanıtı | Durum |
| --- | --- | --- |
| M0 · Kalıcı kayıt | 011 ve 012 ek tabloları, yedekten ayrı kurulum, önceki kayıtların karşılaştırılması | Yedek ayrı kopyada doğrulandı. 012 yerel Studio’da. Önceki 19 tablonun içeriği eşleşti |
| M1 · Çekim Öncesi | Eski panel ve Studio'da aynı plan, sürüm, kural kapsamı ve izin dönemi. Eksik, farklı veya geri alınmış izinle durma | Pilot eşlemesi korunuyor. Eski panel açık |
| M2 · İstemci geçişi | İki istemcide yeni oturum, tekrar, eski sürüm ve kota kesintisi provası. Hesap ve arayüz kabulü ayrıca kaydedilir | İki yerel çalışma zamanı ve Studio’daki sentetik inceleme provası geçti. Oturum açılmış arayüzde kabul bekliyor |
| M3 · Üretim | Mevcut denetimler ve arşiv, tekil yönetmen kararı ve her işte güncel izin. Video ücretleri ayrı bütçede | Canlı gönderim kapalı |
| M4 · Geçiş kararı | Tüm kayıtlar ve istemciler taşınmış, sayılar ve içerik özetleri uzlaşmış, kayıtlar ve karar geçmişi geri yüklenebilir, eski rotaya dönüş denenmiş, yönetmen onayı alınmış | Bekliyor |

Kapsamı genişletmeden önce her çalışma için açık paylaşım kapsamı, izinli alanlar ve kimlik eşlemesi gerekir. Paneli devreden çıkarmak ayrı bir karardır. İzin yenileme ve iptali, işlem başına tek kullanımlık denetim, harcama sınırları, denetim geçmişi ve tüm 85 kural için eşdeğerlik ölçülür. Kaynak ile Pictal arasında çözülemeyen fark varken geçiş durur. Çift gönderim yapılmaz.

Geri dönüşte masaüstü yazmayı kapatın, istemci kaydını devre dışı bırakın ve eski paneli yetki kaynağı olarak koruyun. 011 ve 012 yalnız yeni tablolar ve dizinler ekler. Geçiş kayıtları özetle korunur. Eski uygulama yalnız eşleşen şemaya sahip, ayrı geri yüklenmiş ve doğrulanmış veri kopyasıyla çalıştırılır. Canlı veritabanının üzerine yazılmaz. Yeni öneriler ve aradaki tüm değişiklikler korunup karşılaştırılır.

## Çevrimdışı kabul

```bash
node clients/pictal.mjs desktop-context
.venv/bin/python -B -m backend.local test backend.tests.test_desktop
.venv/bin/python -B -m araclar.desktop_rehearsal
.venv/bin/python -B -m araclar.desktop_host_check --client chatgpt --registered
.venv/bin/python -B -m araclar.desktop_host_check --client codex --registered
```

Prova, her istemci için geçici PostgreSQL, rastgele yerel port, ayrı yapılandırma ve dört geçici oturum kullanır. İlk öneri ikinci oturumda okunur. Aynı istek iki kayıt yaratamaz. Sürüm yalnız test veritabanında ilerletilir. Eski kimlik yeni bağlamda reddedilir. İstemci yokken 85 kural okunur. Kota kesintisi yerel duraklatma ile temsil edilir. Gerçek plan kotası tüketilmez. Son iki komut çalışan Studio üzerinden salt okumadır. Bu denetimlerde model çağrısı, video işi, aktarım veya harcama yoktur.

### İlk kurulumda doğrulananlar

- ChatGPT uygulamasının yerleşik çalışma zamanı ve Mac Codex, geçici sunucuda ayrı ayrı dört oturumdan geçti. İlk oturumda iki ayakkabının kadrajda kalması önerildi. Yeni oturumda öneri Pictal’dan okundu. Aynı isteğin tekrarı tek kayıtta kaldı. v3’e geçişten sonra v2 önerisi reddedildi. Duraklatmada okuma korundu ve yazma kapandı. Bu prova gerçek hesap kotasını ölçmez.
- Yerel kurulumda her iki istemcinin paylaşılan kaydı yalnız okuma aracına izin veriyor. Her çalışma zamanı ayrı yapılandırmayla 8777 portundan güncel sentetik bağlamı okudu. Örnek öneriler geçici veritabanlarında kaldı. Studio’da otomatik onay ya da sağlayıcı işi oluşmadı.
- Açık kalan adım, oturum açılmış masaüstü arayüzünde yeni bir yerel konuşmada `/mcp` ile araç listesinin ve hesap sınırlarının kontrolüdür. Çalışma zamanı deneyi tek başına bu adımı karşılamaz. Model kullanan deneme, kredi kullanmayacağı doğrulanana kadar bekler.

### Kayıt, bağlantı ve ekran

`--registered` etkin istemci kaydını yalnız okur. Dışa giden ağ bağlantıları ve dosya yazma bu adımda kapalıdır. Node yolu, sunucu betiği, port, komut satırı ve araç listesi tam eşleşirse aynı ayarlarla yalıtılmış bir çalışma zamanı açılır. Öneri yazma açıkken veya farklı bir port seçildiğinde denetim durur.

Ayrıca [yerel uygulama sunucusu](https://learn.chatgpt.com/docs/app-server) üzerinde yeni ve geçici bir oturumda `pictal_studio` için `mcpServerStatus/list` bağlantıyı doğruladı. Tek araç `pictal_desktop_context` idi. `mcpServer/tool/call` sonucu Studio CLI çıktısıyla eşleşti. Bu denetim model konuşması başlatmaz. Uygulamanın açık bir konuşmasında araçların görünmesi ve [Pictal’a verilen ayrı plan izni](CHATGPT_PLAN.md) bağımsız olarak denetlenir.

Çalışan sunucudaki salt okunur doğrulamayı tekrarlamak için aşağıdaki komutu proje kökünde çalıştırın. İsteğe bağlı `websockets` paketi Mac’in yerel önbelleğinde bulunmalıdır. Yeni bir sunucu kurmaz veya başlatmaz.

```bash
uv run --offline --with websockets==16.1.1 python -B -m araclar.desktop_connected
```

Uygulama sunucusu ChatGPT ile oturum açmış olmalıdır. `account/read` için yenileme istenmez. Yalnızca kimlik doğrulama türü kontrol edilir. Yeni oturumun araçları, portu ve kayıt kapsamı denetlenir. Sonuç `connected` ise tek okuma aracından gelen güncel bağlam Studio CLI yanıtıyla bire bir aynıdır. Kayıt, kullanıcının açık sohbetine erişmeden yapılır. `ui_verified` bu komutta daima kapalıdır.
