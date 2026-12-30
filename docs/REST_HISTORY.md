# Brioi ve Loopling · Mevcut videoları okuma

Kapsam, stüdyonun iş defterinde kimliği bilinen videolardır. İki sağlayıcının yayımladığı REST ve MCP belgelerinde tüm klip geçmişini sayfalayan bir işlem bulamadık. Brioi MCP tekil iş için `get_task`, Loopling MCP tekil klip için `clip_get` sunar. Loopling `list_films` ayrı bir uzun film ürününe aittir. [Brioi MCP araçları](https://brioi.com/en/mcp/) · [Loopling MCP araçları](https://loopling.ai/developers/guides/seedance-mcp-claude)

| Sağlayıcı | İş durumu | Dosya |
| --- | --- | --- |
| Brioi | [GET /v1/videos/{task_id}](https://docs.brioi.com/english/2552252m0) yanıtında `completed` ve aynı işe ait sonuç adresi aranır. | [Aynı sunucudaki içerik akışı](https://docs.brioi.com/english/2569187m0) için yalnız `vip.brioi.com` üzerindeki `/v1/videos/{task_id}/content` kullanılır. [Yetkilendirme kuralı](https://docs.brioi.com/english/2556109m0). |
| Loopling | [GET /v1/video/generations/{id}](https://loopling.ai/developers/docs/get-video-generation) yanıtında `succeeded` ve erişilebilir bir sonuç adresi aranır. | [Süreli dosya bağlantısı](https://loopling.ai/developers/docs/results) yalnız `media.loopling.ai` üzerinden anahtarsız okunur. Yeni adres ancak aynı iş yeniden okunduğunda alınabilir. |

Her iş tek sefer okunur. Yönlendirmeler, kimlik uyuşmazlığı, çelişkili adresler veya istemler, erişime kapatılmış dosyalar ve MOV çıktıları alınmaz. Bazı Brioi modellerinin yanıtında model adı bulunmayabilir. Bu durumda model `unknown`, eksik istem özeti boş, zaman bilinmiyorsa sıfırdır. Dosyayı okumak çekim veya yayın onayı vermez.

## macOS kurulumu

```bash
sh araclar/install_access.sh --history
```

**Pictal History** yalnız mevcut işleri okur. **Pictal Access** uygulamasından ayrı derlenir. Kurulum önceden oluşturulmuş uygulama veya anahtarların üzerine yazmaz. [Hesap denetiminde kullanılan Mac Anahtar Zinciri kayıtları](PILOT.md#macos-anahtar-zinciri-ile-hesap-tarifesi) aynı sağlayıcılar için kullanılır. macOS yeni yerel programa ilk erişimde izin sorabilir. Anahtarlar Python, Docker, kabuk argümanları veya günlüklere verilmez. Uygulamanın kurulması ağ isteği başlatmaz.

## Yerel bağdaştırıcı

- `araclar.rest_history.collect(provider, jobs)` iş kimliklerinin listesini alır. Brioi için `task_`, Loopling için `vgen_` önekleri ve [yerel istek doğrulaması](../backend/draft_wire.py) geçerlidir. Her çağrıda en çok 500 girdiye bakılır. Yinelenen kimlikler tek kez okunur. Kimlik yoksa ağa çıkılmaz.
- Sonuç `(satırlar, kapsam)` biçimindedir. `known_only` yalnız verilen kimlikleri kapsar. Boş bir sonuç uzak hesabın boş olduğunu göstermez. `partial` okunamayan, henüz bitmemiş veya sınırı aşan işler bulunduğunu gösterir. Erişim sorunu veya hız sınırında o ana kadar alınanlar korunur. Hiç sonuç yoksa `not_configured`, `unauthorized` veya `unavailable` dönebilir.
- Çıktıda iş kimliği, model, zaman, dosya adresi ve varsa UTF-8 istemin SHA-256 özeti bulunur. Ham satırlar ve özel bağlantılar kaydedilmez. Brioi dosya akışı `download_content(job, stream)` ile boş ve yalnız sahibi tarafından erişilebilir geçici bir dosyaya yazılır. Yardımcı 1 GiB üstünü reddeder. Dosyayı doğrulama ve arşivde yayımlama sorumluluğu çağıran komuttadır.
- Çevrimdışı doğrulama için `.venv/bin/python -B -m unittest backend.tests.test_rest_history` kullanın. macOS'ta test derlemesi yalnız sentetik JSON işler. Kurulu uygulama, kimlik bilgileri ve uzak sağlayıcılar kullanılmaz.
