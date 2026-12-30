# Pictal Studio · Yapım düzeni ve model karşılaştırması

## Karar

Ana dizin yapımın sahibini ve çekimin yerini gösterir. İçerik türü, tür etiketi, süre ve sağlayıcı arama filtresidir. Bir video ikinci bir türe girdiğinde veya yeni bir model denendiğinde yapımın kimliği değişmez.

| Düzey | Önerilen İngilizce ad | Ne zaman açılır |
| --- | --- | --- |
| Stüdyo | Studio | Kurum, ortak kurallar ve depolama politikası için |
| Çalışma alanı | Workspace | Ekip, gizlilik veya müşteri erişimi değiştiğinde |
| Yapım | Production | Ayrı brief, bütçe ve yaratıcı sorumluluk için. Mevcut project_id korunur |
| Sezon | Season | Yalnız sezonlu işlerde |
| Film, spot veya bölüm | Film, Spot, Episode | Bağımsız hikâye ya da ana kurgu için |
| Sahne | Scene | Ayrı hazırlık ve karar kaydı için. Sahne kodu çalışma kimliğiyle eşlenir |
| Plan | Shot | Çerçeve, kamera ve olay hedefi için |
| Deneme | Take | Aynı planın yaratıcı bir yorumu için |
| Karşılaştırma sürümü | Comparison version | Bir veya daha fazla rota, ortak hedef, ayarlar ve gözlemlerin sabit kaydı için |
| Sağlayıcı denemesi | Provider trial | Tek sağlayıcı, model ve çalışma modu için. Yeniden deneme ayrı izlenir |

İlk iki düzey ürün tasarımı önerisidir. Bugünkü kullanıcı arayüzünde yerel yapımlar doğrudan açılır. Yeni bir yetkilendirme katmanı veya sezon geçişi uygulanmadı. Mevcut bölüm, çalışma, başvuru, sürüm ve kuyruk anahtarları korunur. Sahne ve sezon kısaltmasını karıştırmamak için yeni adlarda sezon için SE, bölüm için EP, sahne için SC, plan için SH ve deneme için TK önerilir. Var olan S ve P kodları yerinde kalır.

### Katalog ve dosyalar

- Yapım türleri reklam, tanıtım, dizi, bağımsız film gibi oluşturma ve teslim biçimlerini tanımlar. Kısa video süresi ve dağıtım biçimini anlatabilir. Bölüm dizinin parçasıdır. Dram ve komedi gibi türler çoklu etikettir. Varlık birden fazla kayıtlı aramada görünebilir.
- Müşteri, kampanya, dil, mecra, süre, en boy oranı ve hak durumu ayrı tutulur. Aynı yaratıcı kurgunun 30, 15 ve 6 saniyelik sürümleri, yeni brief veya bağımsız hikâye gerektirmedikçe aynı yapımın kurgu varyantlarıdır.
- Ortak oyuncu, mekan, marka ve ses varlıkları yapım düzeyindedir. Her sahneye ayrı kopya yaratmayın. Kurgu zaman çizelgesi plan denemelerini referansla kullanır. Miksler, altyazılar, inceleme kopyaları ve teslimler ilgili kurguya bağlanır.
- Fiziksel arşiv yerel kalır. Kayıp bir taslak önce gelen kutusuna alınabilir. Projeye bağlama ayrı adımdır. Model adı ve dosya yolu kalıcı kimlik değildir. Dosya kimliği için özet ve boyut, içerik bağlamı için yapım ve çalışma anahtarları kullanılır.

### Çekim panosu

En az iki plan işareti olan bir çalışma açın. **Storyboard** içinde **Source edit** ile kaynak kurguyu belirleyin. **Contact sheet** her sayfada en fazla altı planın orta karesini gösterir. Görüntü açılamazsa plan adına tıklayabilirsiniz. Bir planı açtığınızda ilk, orta ve son kareler görünür. Görüntüyü seçmek oynatıcıyı o konuma ve kesme incelemesine götürür. İşaretsiz giriş ayrı görünür.

**Shot brief** altında anlatı amacını, başlangıç ve bitiş hareketini, kamerayı, ışığı ve süreklilik ayrıntılarını yazın. Aynı çalışmadan bir referans deneme seçebilirsiniz. Sekmedeki taslak yalnız o kurgu ve planda kalır. **Save version** ile ayrı bir PostgreSQL kaydı oluşur. Önceki sürümler salt okunurdur. Başka bir sekme kaydettiyse önce yeni sürümü inceleyin. Sonraki sürüm için taslağı seçerseniz alanların tümü taslaktan gelir.

Kaynak kimliği, çalışma sürümü, dosya, zaman tabanı veya plan işaretleri değişirse eski notlar yeni kurguya taşınmaz. Referansın kaynağı veya ayarları değişince eski bağlantı kullanılamaz. Aynı adlı başka bir klip otomatik bağlanmaz. Sağlayıcısı bilinen bir deneme seçtiğinizde **Compare models** ile o klibe geçebilirsiniz. Diğer sağlayıcılarda yalnız plan ve deneme kodları eksiksiz ve eşleşme tekil olduğunda bir klip önerilir. Eksik kodları kendiniz girin. Karşılaştırma taslağı çekim panosundan ayrı tutulur. Notlar isteme dönüştürülmez. Referans seçimi çekim veya teslim onayı vermez.

### Çekim Öncesi ve plan kontrolleri

**Storyboard → Shot checks** seçili kurgunun son kayıtlı plan sürümlerini birlikte gösterir. **Refresh checks** güncel durumu tekrar okur. Bir planın adına tıklamak notlarına, **Review** doğrudan o plana giriş kesmesine götürür. Açık bulgu ve engel filtreleri etkilenen planları sayar. Bir kesme yalnız giriş yaptığı planda sayılır. Aynı kesmenin bulguları her iki komşudan da açılabilir.

- Başlangıç karesi dahildir. Bitiş sınırı sonraki işarettir ve aralığa girmez. Son sınır klibin kare sayısıdır. İşaretsiz giriş görünür ama bu bölüme plan veya kesme atanmaz. Hesap yalnız seçili kurgunun mevcut işaretlerinden yapılır. Kaynakta kaç kare kullanıldığı veya kurgunun yaratıcı olarak doğru olduğu çıkarılamaz.
- Sekmedeki değişiklikler kaydedilene kadar rapora girmez. Altı alanın doluluğu son sürümden hesaplanır. Boşluklardan oluşan not eksik sayılır. Eski sürümden değer alınmaz. Notlar eksik de kaydedilebilir.
- **Compare cut notes** önceki kapanış ile yeni açılış hareketini ve iki plandaki süreklilik ayrıntılarını yan yana getirir. Yer, yön, bakış, ışık, giysi ve nesne konumlarını insan değerlendirir. Metinler farklı olsa bile bu tek başına kusur sayılmaz. İki taraf da boşsa karşılaştırma açılmaz.
- Referans isteğe bağlıdır. Seçildiyse yerel dosya içeriği, boyutu, biçimi ve deneme bilgileri kaydedilen sürümle eşleşmelidir. Eşleşme hak, kaynak doğruluğu veya kullanım izni sağlamaz. Bağlantı değişirse eski referans yeni dosyayla doldurulmaz.
- Bulguların son durumları ve kayıtlı notlar aynı salt okunur PostgreSQL işleminde alınır. Görüntü incelemesinde açık bulgu, açık engel ve tekrar incelenen bulgu ayrıdır. Bulgu kaydının bulunmaması ve yeniden inceleme kabul sonucu oluşturmaz.

**Related Çekim Öncesi rules** mevcut 85 ölçüte başvuru sağlar. Konu seçimi çekim öncesi soruyu ve görüntü hazır olduğunda yapılacak denetimi birlikte gösterir. İlgili kimlikler okuma kolaylığı sağlar. Katalogdaki bir kurgudan etkin başvuru, koşullu ölçütler veya panel izni çıkarılmaz. Yerel raporda panel durumu her zaman `unchecked` ve izin `false` kalır.

| İş akışı | Çekimden önce kullanılabilecek ölçütler | Daha sonra gereken kanıt |
| --- | --- | --- |
| Stüdyo ve kaynaklar | 3.1, 13.1–13.2, 14.1–14.3 ile sürüm, yetki, sınırlar ve kullanım koşulları | Gerçekte kullanılan kaynaklar ve sürümler |
| Yapım sorumlusu | 16.1–16.2 ile eksik girdiler ve çekim kararı | 16.4–16.5 ile düzeltme, tekrar inceleme ve ayrı kabul |
| Plan tasarımı | 6.1, 7.1, 7.3, 8.1 ile olay, kamera ve ışık | Kayıtlı plana göre görüntünün izlenmesi |
| Hareket | 1.2–1.3, 3.5 ile süre ve hareket. Kapsama göre 12.2–12.4 | Gerçek zamanlama, tam hareket ve kullanılan üretim ayarları |
| Süreklilik | 1.1, 1.9 ile mekân ve komşu planların ilişkisi | 16.3–16.4 ile plan ve sahnenin bütünü, iki komşu kesmenin tekrar incelenmesi |
| Kurgu ve ses | 11.2 ile kesme ve ses köprüsü. Kapsama göre 10.4 ve 11.4 | Gerçek kurgu, ses eşlemesi, yazı okunurluğu ve kullanım belgeleri |
| Teslim | 15.1, 15.3 ile hedef biçim ve test yöntemi | Dışa aktarılmış dosyanın çözülmesi, oynatılması ve insan kabulü |

Bu tablo iş bölümü önerisidir. Görüntü, ses ve teslim incelemelerinin tamamı otomatikleşmedi. Kural metni, koşullu etkinlik, başvuru imzaları, bağımsız QC ve M1 eşleme mantığı korunur.

### Kesme noktalarını inceleme

Plan işaretleri bulunan bir klipte **Review cut boundaries** oynatmayı durdurur. Önceki planın son karesi, seçili planın ilk ve son kareleri ile sonraki planın ilk karesi birlikte görünür. Bir önizlemeyi seçerek ana oynatıcıda büyütün. İncelenen planı değiştirmek için okları veya **Jump to a shot** listesini kullanın.

- İlk kare sıfırdır. Bir plan kendi işaretinde başlar ve sonraki işaretten bir kare önce biter. Son plan klibin son karesinde biter. Tek karelik planda iki uç aynıdır.
- Henüz ilk işarete gelmediyseniz inceleme ilk işaretten başlar. İşaretsiz bir girişe plan adı verilmez. Komşu yoksa ilgili alan boş kalır.
- Tarayıcı, görüntülenen karenin zamanını bildirdiğinde hedefle arasındaki fark yarım kareden küçük olmalıdır. Uyuşmazlık veya okuma hatası varsa önizleme kullanılamaz. Bu özelliği desteklemeyen tarayıcıda konum tahmini olarak gösterilir.
- Önizlemeler yalnız yerel oynatıcıda açılır. Görüntü dışa aktarılmaz. Bu inceleme süreklilik kararı veya kalite onayı üretmez.

### Süreklilik bulguları

1. **Review cut boundaries** içinde **Continuity** bölümüne gidin. Giriş veya çıkış kesmesini seçin. Çerçeveli iki görüntü seçili kesmenin hemen öncesini ve sonrasını gösterir. Örneğin 48. karede başlayan bir plan için 47 ve 48 karşılaştırılır.
2. **Add finding** ile gözlemi yazın. Belirli bir nesnenin yeri, bakış yönü, ışık veya hareket değişimini tarif edin. Sorumluyu ad veya görevle belirtin. **Blocker** incelemeyi durduran engeli, **Major** önemli süreksizliği, **Minor** küçük kusuru, **Note** yaratıcı öneriyi belirtir.
3. **Save finding** bulguyu bu Mac’teki PostgreSQL veritabanına ekler. Kaydedilene kadar taslak aynı sekmede ve yalnız ilgili kesmede korunur. Kayıtlı bulgular yerel oturumlar arasında görünür. Sorumlu alanı bildirim göndermez.
4. **Cuts with findings** ile aynı klipteki diğer kayıtlı kesmelere geçin. İki komşu plandan da aynı kayıt görünür. Kare konumları doğrulandığında **Mark rechecked** ile tekrar baktığınızı kaydedebilirsiniz. **Reopen** yeniden inceleme gereksinimini belirtir. Her değişiklik ayrı bir kayıttır.

Gözlem yapım, çalışma, klip, sürüm, dosya içeriği, zaman tabanı ve plan işaretleriyle sınırlıdır. Bu kapsam değişince eski gözlemler yeni kopyaya aktarılmaz. Eski sürümün kayıtlarını görmek için o sürüm ve kaynak gerekir. Yeniden inceleme kusurun giderildiğini, kurgu kilidini, insan kabulünü veya yayın yetkisini kanıtlamaz. Eksik bir komşu için kesme uydurulmaz.

### Kıyaslama

Yerel katalogda bir çalışma seçin ve **Compare models** ile karşılaştırmayı açın. Her kayıtta aynı plan, deneme, ortak istem, süre ve en boy oranı bulunur. Bir ila üç sağlayıcı seçilebilir. Her sağlayıcı için model, çözünürlük, mod, isteğe bağlı tohum, istem değişikliği, arşiv klibi ve not ayrıdır. Özel istem boşsa ortak metin kullanılır. Kaydetme tam yerel bir provadır. Sürüm, arayüzdeki seçimlerin ve sağlayıcılara göre hesaplanan örnek tahminlerin kaydıdır.

Karşılaştırma için önce ortak istemi ve mümkünse aynı referans türünü kullanın. Ardından bir defada tek parametreyi değiştirerek yeni sürüm oluşturun. Aynı tohum iki modelde aynı çıktıyı garanti etmez. Farklı model, sağlayıcı, referans türü veya çözünürlük birlikte değişirse sonucu o yapılandırmaların karşılaştırması olarak yorumlayın. Tek örnekten genel bir model sıralaması çıkarmayın.

Elinizde hazır video varsa taslakta ilgili sağlayıcı sütunundan **Add local MP4** seçin. Etiketlerle yerel kopyayı oluşturduktan sonra **Refresh and link** dosyayı doğrular ve yalnız o sütunun seçimini değiştirir. Bir kaydı incelerken önce **New version** ile düzenlenebilir kopya açın. Bağı kalıcı hale getirmek için taslağı kaydedin.

Bir arşiv klibi yeni ayarların ürettiği çıktı olarak etiketlenmez. Kayıt aynı yapım ve çalışmaya ait bir deneme ve doğru sağlayıcı ister. Oynatılacak dosya özet ve boyutla sabitlenir. Kopya veya sürüm değiştiğinde eski bağ otomatik devralınmaz. Mevcut dosyaları eklemek için [yerel arşiv kılavuzuna](TASLAK_ARSIVI.md) bakın.

### Kayıtlı karşılaştırmaları bulma

Bir çalışmada en az bir kayıt varsa **Filter versions** ile geçmişi süzebilirsiniz. Plan, deneme ve model seçimleri birlikte uygulanır. Örneğin aynı planın iki denemesinde bir modelin kullanıldığı tüm sürümleri görmek için planı ve modeli seçip deneme alanını **All takes** konumunda bırakın. Sayaç eşleşen sürüm sayısını ve çalışmadaki toplamı gösterir.

- Plan ve deneme kodları tam eşleşir. Model seçimi, sürüm kaydedilirken seçilen sağlayıcılardan en az birinin model adıyla tam eşleşmelidir. Bağlı arşiv klibinin etiketi ayrı kalır.
- Filtreler açık sürümü değiştirmez. Açık sürüm sonuçların dışında kalırsa uyarı görünür. Hiç eşleşme yokken bile **Current draft** ile yazdığınız notlara dönebilirsiniz.
- Filtre alanlarını kapatmak seçimi korur. **Clear filters** ile tüm geçmişe dönün. Seçimler yalnız açık karşılaştırma ekranında geçerlidir. Filtreleme sunucuya yeni sorgu göndermez.

### İki sürümü inceleme

Geçmişten bir sürüm açın. Aynı çalışmada başka bir kayıt varsa **Compare with** listesinden bir referans seçin. Solda referans, sağda açtığınız kayıt görünür. Her bölümün başlığında plan, deneme ve sürüm numarası birlikte yer alır. Farklı planların ilk sürümlerini de karşılaştırabilirsiniz.

- **Changes only** eşit satırları gizler. Sayaç değişen alanları sayar. Ortak komut, süre ve oran ayrı satırlardadır. Sağlayıcılar adlarına göre eşleştirilir. Sıraları değiştiğinde fark oluşmaz. Tek tarafta bulunan sağlayıcının tüm satırları fark sayılır.
- Her sağlayıcı için model, inceleme notları, çözünürlük, mod, tohum, farklı komut, referans türü, kullanılabilir klip bağlantısı ve prova tahmini karşılaştırılır. Boş tohum ile sıfır ayrı gösterilir. Fiyatlar çevrimdışı tahminlerdir. Dosya veya sahne sürümü değiştiğinde geçmişteki bağlantı kullanılamayabilir.
- Geçmiş filtreleri referans listesini de daraltır. Seçili referans dışarıda kalırsa inceleme açık kalır. **Close comparison** ile yalnız karşılaştırmayı kapatabilirsiniz. Başka bir sürüme geçerseniz referans seçimi temizlenir. **Current draft** ile önceki taslak notlarına dönebilirsiniz.

İnceleme salt okunurdur. Bir kaydı açmak, referans seçmek veya farkları süzmek yeni sürüm, çekim işi veya harcama oluşturmaz.

### Kalıcılık ve sınırlar

- Karşılaştırma sürümleri yerel PostgreSQL içindeki `comparison_plans` tablosunda saklanır. Aynı cihazda kaydedilmiş sürümler farklı oturumlarda açılabilir. Paylaşılmayan oturum taslakları ayrı kalır. Özel istemler ve değerlendirme notları yerel veritabanı yedeğinin de parçasıdır. Kişisel hesap sırlarını bu alanlara girmeyin.
- İstek anahtarının aynı içerikle tekrarı aynı sürümü döndürür. Farklı içerik çakışmadır. İki eşzamanlı kayıt aynı sürüm numarasını alamaz. Sürüm değişiklikleri önceki kaydın üzerine yazılmaz.
- Çevrimdışı prova mevcut rota ve fiyat örneklerini kullanır. Başvuru, yetki, üretim işi, uzak çıktı veya fiili maliyet oluşturmaz. Model listesi gerçek hesapta erişim kanıtı değildir.
- Canlı bağlantı ileride etkinleştirilecekse her varyant ayrı doğrulama, yetki, maliyet tavanı ve mevcut tek kuyruk üzerinden kayıt gerektirir. Mevcut iş başına tek etkin rota kısıtı korunur. Aynı çekimi farklı sağlayıcılarda gerçekten yürütmek için karşılaştırma üst kaydına bağlı ayrı işler ve her biri için yeniden doğrulama tasarlanmalıdır. Otomatik geçiş, başarısız isteği yeniden gönderme ve ücretli paralel çalışma kapalıdır.

### Taslak ile kayıtlı sürüm arasındaki fark

Bir karşılaştırmayı düzenleyince **Kept in this tab** durumu görünür. Aynı sekmede sayfayı yenilemek veya medyaya geri dönmek notları kaybettirmez. Geçici taslak tarayıcının sekme belleğinde yapım, çalışma ve katalog sürümüne göre ayrılır. Sekme kapandığında kaybolabilir. Başka bir sekmede düzenlemeye açılmaz.

**Simulate and save** seçildiğinde ayarlar, notlar ve doğrulanabilen klip bağları yerel PostgreSQL geçmişinde yeni bir sürüm olarak saklanır. Aynı isteğin tekrarında ikinci bir sürüm oluşmaz. Başarılı kayıt geçici taslağı temizler. Eski bir sürümü incelemek yarım taslağın yerine yazmaz. Taslağı silmek veya başka bir sürümden kopyalayarak üzerine yazmak ayrıca onay gerektirir. Geçici taslağın klibi ya da rotası artık yoksa farklı bir sonuç seçmeniz veya bağlantıyı kaldırmanız gerekir.
