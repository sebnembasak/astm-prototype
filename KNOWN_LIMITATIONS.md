# Bilinen Sınırlamalar (2026-06 itibarıyla)

Projenin bilimsel doğruluğunu şeffaf şekilde belgelemek amacıyla, kod tabanı genelinde bir tarama yapıldı.

## Çarpışma Tarama — TLE Doğruluğu

Tarama iki saatlik pencerenin tamamını kapsar, ancak sonuçların doğruluğu TLE'lerle sınırlıdır: konum hatası epoch anında yaklaşık 1 km'dir ve LEO'da her gün kilometreler mertebesinde büyür. Bu nedenle TLE'si 3 günden (`MAX_TLE_AGE`) eski nesneler taranmaz ve 5 km'nin (`MONITORING_THRESHOLD_KM`) ötesindeki geçişler kaydedilmez. Listelenen mesafeler bir ön eleme sonucudur; operasyonel karar için yeterli değildir.

Her çift, penceredeki en yakın geçişiyle bir kez raporlanır; aynı çiftin iki saat içindeki diğer geçişleri listelenmez.

## Uydu Numaraları

Veriler CSV olarak indirilir ama TLE satırları olarak saklanır. Altı haneli numaralar Alpha-5 ile yazılır ve bu yazım en fazla 339999'a kadar gider. Daha büyük numaralar atlanır. 24 Aralık 2026'da görülen en büyük numaralar 101 bin civarındadır.

## Kaçınma Manevrası

`planner/optimizer.py` tek bir anlık ateşleme planlar. Ateşleme hatası, itki süresi ve yakıt bütçesi modellenmez; manevranın başka nesnelerle yeni bir yakınlaşma yaratıp yaratmadığı ve aynı çiftin daha sonraki geçişleri kontrol edilmez. Sonuç, varsayılan TLE konum hatasına dayanır (bkz. Çarpışma olasılığı girdileri).

## Kenetli Nesnelerde Epoch Tutarsızlığı Artefaktı

Çin Uzay İstasyonu (CSS) gibi fiziksel olarak kenetli/dokunmuş modül grupları (örn. CSS-TIANHE, CSS-MENGTIAN, CSS-WENTIAN, TIANZHOU-10, SHENZHOU-23), Celestrak kataloğunda her modül için ayrı bir NORAD ID ile listelenir, ancak Celestrak bu modüllere genellikle istasyonun TEK bir takip çözümünü (aynı inklinasyon, RAAN, eksantriklik, argüman, mean anomaly) kopyalar. Aynı kenetli grup içindeki TLE'lerin **epoch'u farklı zamanlarda güncellenebilir** (gözlemlenen örnekte iki alt-küme arası ~16.9 saatlik epoch farkı).

**Sorun:** `processing/conjunction.py`'deki çarpışma tarama, iki nesneyi kendi TLE epoch'larından "şimdi"ye SGP4 ile ayrı ayrı yayıyor. Aynı epoch'lu kenetli nesneler arasında mesafe doğru şekilde ~0 km çıkar (DOCKING olarak sınıflandırılır). Ancak FARKLI epoch'lu iki alt-küme arasındaki herhangi bir çift karşılaştırıldığında, gösterilen mesafe (gözlemlenen örnekte 2.8364 km, sabit/tekrarlayan) **gerçek fiziksel ayrışmayı değil, iki epoch arasındaki SGP4 ekstrapolasyon farkının birikimini** yansıtır — nesneler gerçekte hâlâ kenetli/dokunmuş olabilir.

**Dashboard etkisi:** Bu çiftlerin bağıl hızı çok düşük olduğundan DOCKING olarak sınıflandırılır ve çarpışma listesine girmezler; yalnızca Kenetlenme listesinde birkaç kilometre uzakta görünebilirler. Mesafeyi yorumlamadan önce ilgili TLE'lerin epoch'larının (`raw_tles.epoch`) yakın olup olmadığı kontrol edilmelidir.

## Eşik Değerleri

Aşağıdaki sabitler matematiksel/fiziksel olarak geçersiz değildir, ancak akademik/endüstriyel bir kaynağa (örn. ITU-R, CARA, NASA DAS) dayanan eşiklerimiz arasında da değillerdir. Tahmine dayanmaktadırlar bu nedenle de endüstri standardı olarak sunulmamalıdır:

- **Çarpışma olasılığı girdileri** (`processing/collision_probability.py`): toplam yarıçap her çift için 20 m varsayılır. Konum hatası, katalogdaki 331 nesnenin arşivlenmiş TLE'leri birbiriyle karşılaştırılarak (1σ ≈ 68. yüzdelik, en fazla 3 gün) belirlenmiştir; bu yöntem TLE'lerin ortak sistematik hatasını göremez ve verinin tamamına yakını 3.000 km altındadır, bu yüzden MEO/GEO değerleri doğrulanmamıştır. Pc değerleri sıralama içindir, operasyonel karar için yeterli değildir.
- **CDM çıktısı** (`processing/cdm.py`): konum varyansları yukarıdaki TLE yaşı varsayımından gelir (`COVARIANCE_METHOD = DEFAULT`); hız varyansı bilinmediği için sıfır yazılır ve standarda göre yok sayılır. `ORIGINATOR` değeri SANA kaydında yer almaz. Dosya bir TLE tahminidir, resmi CDM yerine kullanılamaz.
- **Tarama eşiği** (`processing/conjunction.py`): `MONITORING_THRESHOLD_KM=5.0` — yalnızca bu mesafeden yakın geçişler kaydedilir.
- **Sönümlenme (decay) riski** (`service/ssa_service.py`): irtifa < 350km VE BSTAR > 0.0005 ikili kuralı — gerçek decay/lifetime tahmini atmosferik yoğunluk modelleri gerektirir, bu varsayımsal bir değerdir.
- **Yörünge ömrü** (`processing/orbital_lifetime.py`): 400 km'de B* = 10⁻⁴ için bir yıl kabul edilir ve diğer ömürler buna göre ölçeklenir. Güneş etkinliği hesaba katılmaz; sonuç bir tarih değil, büyüklük mertebesidir. 180 ve 365 günlük ağırlık sınırları da seçilmiş değerlerdir.
- **Manevra tespiti eşikleri** (`processing/maneuver_detection.py`): taban değerler (0,06 m/s irtifa, 0,5 m/s eğim) Temmuz 2026 arşivindeki roket gövdeleri ve enkaz üzerinde ölçülmüştür; sonradan Aralık 2026 verisinde sınanmıştır: aralarında ortanca 3 gün bulunan TLE'lerle, manevra yapamayan 2.299 enkazın 21'i (%0,9) eşiği aşmıştır. Aralarında 14 günden fazla olan TLE'ler karşılaştırılmaz. Enkaz ve roket gövdeleri bu yüzden listeye alınmaz. Gözden kaçan manevraların oranı bilinmez. İki TLE arasındaki birden çok ateşleme tek olay görünür. Güneş yelkeni gibi sürekli itki alan uydular da manevra olarak listelenebilir.
- **Yer istasyonu kapasitesi** (`planner/ground_scheduler.py`): uydu başına günlük 30 dakika temas bir varsayımdır. Geçişler bölünebilir ve uydu değiştirme süresi sıfır kabul edilir; sonuç gerçek bir çizelgenin üst sınırıdır. Toplam süre en yüksek yapılır, açığın uydular arasında adil dağılımı gözetilmez.
- **Görev modeli** (`service/purpose_model.py`): yörünge tek başına görevi belirlemez; görülmemiş uydu ailelerinde doğruluk %44'tür (her aileye en yaygın görevi atamak %26 verir) ve teknoloji uyduları sık sık yer görüntüleme sanılır. Görev ve ülke bilgisi GCAT kaydından gelir, gizli uydularda bu kayıt da bir tahmindir. Nesne tipi katalog adından okunur, adında ipucu olmayan ölü uydular ve parçalar uydu sayılır. Aile kuralı (en az 5 kayıtlı uydu, %90 ortak görev) ve anomali oranı (%3) seçilmiş değerlerdir.
- **Yörünge rejimi sınırları** (`processing/orbital_elements.py`): 2.000 km yaygın LEO sınırıdır; 450 km (VLEO), 0,25 dış merkezlik (HEO) ve ±60 dk (GEO) seçilmiş sınırlardır.

ΔV formülleri (tanjantsal/normal bileşenler, dairesel yörünge yaklaşımı) ve optimizasyon yöntemleri (scipy `minimize_scalar(method='bounded')`, `maximum_flow`) fiziksel/matematiksel olarak standart ve doğrudur. Yukarıdaki liste yalnızca kaynaksız SABİT DEĞERLERİ kapsar, yöntemlerin kendisini değil.

## Doğruluk Ölçümleri

Arayüzdeki doğruluk notları aşağıdaki ölçümlere dayanır. Hepsi hesaplama hatasını gösterir. TLE'nin kendi hatası bunların dışındadır ve çok daha büyüktür.

| Ne ölçüldü | Neyle karşılaştırıldı | Sonuç |
|---|---|---|
| Küredeki ara konumlar (üç dakikalık adımlar, 2 saat) | SGP4 | 15.251 alçak yörünge nesnesinde en fazla 45 m. 16.067 nesnenin tamamında en fazla 115 m |
| Tarayıcıdaki SGP4 (satellite.js, 2 saat içinde dört an) | Python SGP4 | 15.811 nesnede en fazla 6 m, ortanca 0,2 m |
| Dünya'nın dönüşü (2026 içinde 73 tarih) | Astropy, TEME'den ITRS'ye | Alçak yörünge yüksekliğinde en fazla 60 m |
| Güneş'in yönü (aynı 73 tarih) | Astropy | 0,01°'nin altında |
| Çarpışma olasılığı (rastgele 1.341 yakınlaşma, Pc ≥ 10⁻¹⁰) | Dairesel alanda sayısal integral | En fazla %5,4 |
| Geçiş başlangıç ve bitişi (Ankara, 60 uydu, 12 saat, 134 geçiş) | 1 saniyelik adımla aynı hesap | %95'i 2,8 saniyenin içinde. 42 saniyelik bir geçiş bulunamadı |
