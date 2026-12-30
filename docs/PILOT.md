# Pilot değerlendirmesi • Doldurulacak kayıt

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

Yerel hizmet çalışırken depo kökünde şu komutu kullanın.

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

Raporun ve tüm satırların `allowed` değeri daima `false`, yeni harcama sınırı 0 USD'dir. Ortak `blockers` alanı M1 dış eşlemesini, karşılaştırma sürümüne bağlı ayrı işleri, canlı bağdaştırıcıyı ve her işlem için güncel karar, ön kontrol ve üretim iznini kapsar. Satır engelleri katalog, hesap erişimi, Unlimited kapsamı veya fiyat ve harcama yetkisi için hangi kanıtların eksik olduğunu gösterir.

## Daha sonraki ölçüm planı

1. Başlangıç kapasitesi her sağlayıcı için bir iştir. 2, 5 ve 10 eşzamanlı istek, ancak bağımsız pilotta, hesap sınırı ve bütçe doğrulanırsa sırayla değerlendirilir. Bu sayılar üretim ayarı oluşturmaz.
2. Sağlayıcı, model, referans tipi, çözünürlük, çıktı süresi, maliyet birimi ve bağımsız deneme sayısını kaydet. Kuyruk ve üretim sürelerini ayır. Zaman damgaları yoksa ayrı süreler uydurma. P50 ve P95 için örnek sayısı ile en yakın üst sıra yöntemini bildir. Küçük örnekler kapasite garantisi vermez.
3. Tamamlanan, zaman aşımına uğrayan, bekleyen ve başarısız iş sayılarını göster. Bilinmeyen ücreti ayrıca raporla. Tahmin, gerçekleşen tutar, iade, kabul edilen kullanılabilir saniye ve bunların maliyetini ölç. Kullanılabilir süre sıfırsa birim maliyeti tanımsız bırak.
4. İzinli örneklerin karşılaştırmasında kimlik sürekliliği, fiziksel gerçekçilik, temas, Türkçe telaffuz, tonlama ve dudak senkronu değerlendirilsin. Kaynak SHA-256, kural, ilk ve son kare ve inceleyen kişinin gözlemini bağla. Ölçülmeyen maddelere geçti yazma.
5. Sonuçları, yapılandırmayı, OAuth'u, ücretsiz okumayı ve ücretli üretimi ayrı ayrı bildir. Test edilmemiş hizmeti hazır olarak işaretleme.
