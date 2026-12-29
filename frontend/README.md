# Pictal arayüzü

Bu dizinde Node 24 ve önceden doldurulmuş npm önbelleğiyle çalıştırın.

```bash
npm ci --offline --no-audit --no-fund --ignore-scripts
npm run build
```

Derleme önce TypeScript denetimini çalıştırır, ardından FastAPI’nin sunacağı `dist/` dizinini oluşturur. Uygulamayı geliştirme kökündeki README’ye göre başlatın. Ayrı bir web sunucusu gerekmez. Yerel marka dosyaları yoksa arayüz Pictal adını düz metinle, yazıları Arial ve Georgia ile gösterir.

İlk açılış dili İngilizcedir. Üst çubuktaki EN ve TR düğmeleri dili değiştirir. Dil seçimi tarayıcıda saklanır. Taslak ve soru metinleri çevrilmez. İngilizce kural metinleri özgün kataloğa kural kimliğiyle bağlanır. Etkin kuralların listesini sunucu belirler.

Sekmeyi yenilediğinizde çalışma seçimi ve kaydetmediğiniz notlar korunur. Oturum kimliği tarayıcıdaki sekme depolamasındadır. Sekmeyi kapatınca eski oturuma erişim sona erebilir. Bu sürümde yalnızca örnek veri kullanın. Sorular yerel olarak kaydedilir. Rota provası, canlı hesap kullanmadan örnek bir denemeyi kuyruğa ekler.
