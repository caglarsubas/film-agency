# Pictal içinde ChatGPT planıyla değerlendirme

**MVP kararı** · Öncelik [yerel MCP istemcisinde](PROGRAMATIK_ERISIM.md). Pictal içinden doğrudan model çağrısı kapalı. Bu fizibilite incelemesinde OAuth başlatılmadı ve çıkarım yapılmadı. Pictal için plan izni, erişilebilir modeller, uygulamaya özgü kredi sınırı ve kalan kota doğrulanmadı. Hesap denetiminin ayrıntıları yalnız yerel kabul kaydında tutulur.

## İki bağımsız bağlantı

Masaüstü istemcisi Pictal araçlarını çağırabilir. Yerel bağlantıdaki metin buluttaki modele ulaşabilir. Yalnızca seçili planın gerekli bağlamı paylaşılır. Oturum kapanınca Pictal kayıtları, yerel kontroller ve kuyruk korunur. Model gerektiren adım bekler.

İkinci seçenek kullanıcının kendi Mac’inde çalışan Pictal için OpenAI’ın belgelediği yerel uygulama akışıdır. Bu yol ayrı izinle plan hakkını kullanabilir. Geçmiş konuşmalar ve anılar aktarılmaz. Ücretli veya uzaktan barındırılan sürüm için uygunluk ayrıca değerlendirilir. [Yerel uygulama kapsamı](https://developers.openai.com/siwc/token-sharing-open-source)

## Etkinleştirme için gerekli kanıtlar

1. **Hesap ve onay.** Sistem tarayıcısı, `127.0.0.1` dönüşü, PKCE, tek kullanımlık `state` ve `nonce` kullanılır. Kimlik, çalışma alanı ve verilen izinler doğrulanır. Plan için `offline_access resource.invoke chatgpt.tokens.use.direct` istenir. Kullanıcı ayrı plan iznini vermediyse çıkarım kapalı kalır. Kurulumun sabit `ext_agent_host_id` değeri ve hesaba özgü istemci kaydı korunur. Sırlar yalnız yerel korumalı depoda tutulur. [Kayıt ve izinler](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)
2. **Harcama sınırı.** Kişisel Go, Plus veya Pro hesabında ChatGPT ayarlarından uygulama sınırının %100’ün altında kaydedildiğini doğrulayın. Bu sınır ilgili uygulamanın kredi kullanmasını engeller. Plan sonrası kredi kullanımı ile otomatik kredi satın alımı ayrı ayarlardır. İkisini de kontrol edin. Bu tercihlerin masaüstü oturumunu da kapsadığını varsaymayın. Business için yönetici izni, koltuk türü ve çalışma alanı sınırı ayrıca geçerlidir. Yalnız kredi kullanan koltuk MVP’ye uygun değildir. [Kullanım ve kredi kontrolleri](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites)
3. **Kapasite.** Uygulama sınırı kota ayırmaz. Plus hesabının beş saatlik sınırı uygulamalar arasında paylaşılır. İncelenen akışta kredi ayarlarını Pictal’dan kesin olarak doğrulayacak bir sorgu belgelenmiyor. Ekranda kayıtlı ayar veya uygunluk doğrulanamıyorsa çağrı yapılmaz. [Hesap ve kullanım](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)
4. **Model.** Seçilen hesabın OAuth erişimiyle `GET /v1/models` üzerinden görünür modeller okunur. Belgelerdeki örnek model adları hesaba erişim kanıtı sayılmaz. Hesap değişince seçim yenilenir. İleride onaylanan bir deneme yalnız `POST /v1/responses`, `store=false`, `stream=true` ve sınırlandırılmış `input` dizisiyle yapılabilir. Ayrı API anahtarı kullanılmaz. [Model seçimi ve akış](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)

## Salt okunur hesap kontrolü

ChatGPT ayarlarında kullanım ekranından otomatik kredi yükleme durumuna, güvenlik ve oturum açma ekranından Pictal yetkisine ayrı ayrı bakılır. Otomatik yükleme kapalı olsa bile önceden alınmış krediler harcanabilir. Pictal kaydı yoksa uygulama sınırı doğrulanamaz. Bu durumda izin akışı veya model denemesi otomatik başlatılmaz. Masaüstü MCP kaydı bu izni vermez.

## Kalite kontrolü ve kesinti

Video, ses ve transkripsiyon bu akışta desteklenmiyor. Uygun modele metin, görüntü veya dosya girdisi verilebilir. Dosya yükleme API’si, barındırılan MCP, dosya arama, kod yorumlayıcı, görüntü üretimi ve yerleşik bilgisayar kullanımı kapsam dışıdır. Modelin desteklediği özel işlevler ad alanlarında tanımlanabilir. İlk denemede araçlar ve web araması kapalı tutulur. [Önizleme sınırları](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)

Önce sentetik kesitte [yerel ölçümlerden](../backend/review_scan.py) kare numarası ve zamanlama farkı seçilir. Görüntü destekleniyorsa yalnız paylaşımı onaylı sentetik sınır kareleri eklenir. Ham video, özel kareler ve tanımlayıcılar Mac’te kalır. Sonuç yalnız güncel sürüme bağlı bir düzeltme önerisi olabilir. İnsan onayı, 85 kural, bütçe ve sağlayıcı işlemleri bu yoldan değiştirilemez.

Akış ortasında bile hata oluşabilir. Yalnız `response.completed` ardından doğrulanmış içerik öneriye dönüşebilir. İzin reddi, bağlantı kaybı, yarım yanıt, 429 kota sınırı veya 503 kullanım bilgisinin alınamaması halinde değerlendirme durur. Kayıt korunur. Otomatik tekrar, kredi satın alma, ücretli modele geçiş ve video gönderimi yoktur. Video sağlayıcılarının bütçesi ayrıdır. [Hata ve kurtarma](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery)
