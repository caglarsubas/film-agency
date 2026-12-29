# Film Agency arayüzü

Bu dizinde Node 24 ve önceden doldurulmuş npm önbelleğiyle çalıştırın.

```bash
npm ci --legacy-peer-deps --offline --no-audit --no-fund
npm run build
```

Geist paketinin yalnızca yerel yazı tipi dosyaları kullanılır. Bu nedenle Next.js eş bağımlılığı kurulmaz. Derleme önce TypeScript denetimini çalıştırır, ardından FastAPI’nin sunacağı `dist/` dizinini oluşturur. Uygulamayı geliştirme kökündeki README’ye göre başlatın. Ayrı bir web sunucusu gerekmez.

Sekmeyi yenilediğinizde çalışma seçimi ve kaydetmediğiniz notlar korunur. Oturum kimliği tarayıcıdaki sekme depolamasındadır. Sekmeyi kapatınca eski oturuma erişim sona erebilir. Bu sürümde yalnızca örnek veri kullanın. Sorular yerel olarak kaydedilir. Rota provası, canlı hesap kullanmadan örnek bir denemeyi kuyruğa ekler.
