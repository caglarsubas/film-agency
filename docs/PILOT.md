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

## Daha sonraki ölçüm planı

1. Başlangıç kapasitesi her sağlayıcı için bir iştir. 2, 5 ve 10 eşzamanlı istek, ancak bağımsız pilotta, hesap sınırı ve bütçe doğrulanırsa sırayla değerlendirilir. Bu sayılar üretim ayarı oluşturmaz.
2. Sağlayıcı, model, referans tipi, çözünürlük, çıktı süresi, maliyet birimi ve bağımsız deneme sayısını kaydet. Kuyruk ve üretim sürelerini ayır. Zaman damgaları yoksa ayrı süreler uydurma. P50 ve P95 için örnek sayısı ile en yakın üst sıra yöntemini bildir. Küçük örnekler kapasite garantisi vermez.
3. Tamamlanan, zaman aşımına uğrayan, bekleyen ve başarısız iş sayılarını göster. Bilinmeyen ücreti ayrıca raporla. Tahmin, gerçekleşen tutar, iade, kabul edilen kullanılabilir saniye ve bunların maliyetini ölç. Kullanılabilir süre sıfırsa birim maliyeti tanımsız bırak.
4. İzinli örneklerin karşılaştırmasında kimlik sürekliliği, fiziksel gerçekçilik, temas, Türkçe telaffuz, tonlama ve dudak senkronu değerlendirilsin. Kaynak SHA-256, kural, ilk ve son kare ve inceleyen kişinin gözlemini bağla. Ölçülmeyen maddelere geçti yazma.
5. Sonuçları, yapılandırmayı, OAuth'u, ücretsiz okumayı ve ücretli üretimi ayrı ayrı bildir. Test edilmemiş hizmeti hazır olarak işaretleme.
