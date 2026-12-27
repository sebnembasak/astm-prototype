# ASTM-PROTOTYPE: Uzay Trafik Kontrol ve Çarpışma Yönetimi

**<em>Bu proje Türkiye Uzay Ajansı'nın Milli Uzay Programı'nda belirtilen 'Uzay Nesnelerinin Yerden Gözlemi ve Takibi' (Hedef 7) stratejisi doğrultusunda; ülkemizin uzay trafik yönetimi alanındaki yazılım kabiliyetini artırmak, yerli ve milli karar destek mekanizmaları geliştirmek amacıyla tasarlanmış bir Ar-Ge prototipidir.</em>**

Proje; Alçak Dünya Yörüngesi (LEO) uydularının çarpışma risklerini (Conjunction Assessment) yönetmek ve optimal kaçınma manevralarını planlar. 
Backend, hesaplama yoğunluklu uzay mekaniği görevlerini yöneten FastAPI üzerine kurulmuştur. 
Frontend ise etkileşimli bir Dashboard, Uydu Kataloğu ve Canlı Harita Görselleştirmesi sunan modern bir HTML/JavaScript arayüzüdür.

![ASTM](dashboard/assets/img/sat2.jpg "Main")


## Temel Özellikler

### Backend

* **Çarpışma Tarama (Conjunction Screening):**
    * **Broad Phase:** İki saatlik pencerenin tamamını 30 saniyelik adımlarla örnekler; her adımda KD-Tree ile yakın nesneleri bulur ve doğrusal bağıl hareketle yalnızca gerçekten yaklaşan çiftleri seçer (`processing/pruner.py`).
    * **Narrow Phase:** Kalan aday çiftler için SGP4 modeli ve sınırlı skalar optimizasyon (Brent) kullanarak En Yakın Geçiş Zamanı (TCA) ve En Kısa Mesafe'yi (Miss Distance) hassas bir şekilde hesaplar.
    * **Çarpışma Olasılığı (Pc):** Her yakınlaşma için kısa süreli karşılaşma varsayımıyla (Chan serisinin ilk terimi) hesaplanır (`processing/collision_probability.py`). TLE'ler kovaryans içermediğinden konum hatası TLE yaşından varsayılır.
    * **CDM Dışa Aktarımı:** Kayıtlı her yakınlaşma, CCSDS 508.0-B-1 standardına uygun Conjunction Data Message (KVN) olarak indirilebilir (`GET /conjunctions/alerts/{id}/cdm`). TLE'ler taramadan sonra değiştiyse eski sonuç yerine yeni tarama istenir.
    * **Veri Tazeliği:** TLE'si 3 günden eski nesneler taranmaz ve sayıları sonuçta bildirilir.
* **Manevra Optimizasyonu (Maneuver Optimization):**
    * Hem hedef mesafeyi hem de 10⁻⁵ çarpışma olasılığını sağlayan en küçük DeltaV'yi arar; ateşleme zamanını (10 dakika sonrası ile TCA'dan 10 dakika öncesi arası) ve yönünü birlikte seçer.
    * Manevra anlık (impulsive) bir hız değişimi olarak modellenir, RTN çerçevesinde raporlanır ve en yakın geçiş manevradan sonra yeniden aranır.
* **Veri Yönetimi:** SQLite veritabanı kullanarak TLE verilerini ve çarpışma uyarılarını kaydeder.

### Yapay Zeka ve SSA (Uzay Durum Farkındalığı) Modülü
Sistem, ham TLE verilerini kullanarak uyduların davranışlarını ve gizli görev parametrelerini analiz eden bir Makine Öğrenmesi (ML) katmanı içerir:

* **Görev Belirleme (UCS Kaydı, Uydu Ailesi, Random Forest):** Görev önce UCS kaydından, kayıt yoksa aynı adı taşıyan uydu ailesinden (örn. Starlink) okunur; model yalnızca kalan uydular için yörüngeden tahmin yapar. Roket gövdesi, enkaz ve kimliği belirsiz nesnelere görev atanmaz. Modelin eğitimde görmediği uydu ailelerindeki doğruluğu ~%52'dir (her uyduya en yaygın görevi atamak ~%34 verir); sonucun yanında bilginin kaynağı ve model tahminlerinde güven oranı gösterilir.
* **Anomali Tespiti (Isolation Forest):** Yörüngesi kataloğun geri kalanından en çok ayrışan %3'lük bölümü işaretler.
* **Yörünge Rejimi:** Dış merkezlik, periyot ve ortalama irtifaya dayanan sabit fiziksel kurallarla VLEO, LEO, MEO, GEO veya HEO olarak belirlenir.
* **Manevra Tespiti (Mean-Element Farkı):** Ardışık TLE'lerin ortalama yörünge elemanlarını karşılaştırır. SGP4'ün öngördüğü doğal değişim (sürtünme, Güneş ve Ay etkisi) eski TLE'den ileri ve yeni TLE'den geri hesaplanıp çıkarılır; kalan fark uydunun kendi gürültüsüne göre belirlenen eşiği aşarsa İrtifa Değişimi, Eğim Değişimi veya Kombine olarak sınıflandırılır.
* **Sönümlenme (Decay) Analizi:** BSTAR sürüklenme katsayısı ve irtifa verilerini hibritleyerek uydunun atmosfere düşme riskini (Düşük/Orta/Yüksek) hesaplar.
* **Teknik Performans Raporu:** Modelin başarı metriklerini (Accuracy, F1-Score, ROC-AUC, Confusion Matrix) radar grafikler ve ısı haritaları ile anlık olarak sunar.

### Yer İstasyonu Planlama & Kapasite Analizi (Ground Station Scheduling)
Büyüyen pocketqube/IoT uydu constellation operatörleri için, sınırlı yer istasyonu sayısıyla artan uydu sayısı arasındaki operasyonel darboğazı modeller:

* **AOS/LOS Hesabı:** Mevcut SGP4 propagasyon altyapısını (`processing/propagator.py`) yer istasyonuna göre topocentric elevasyon açısına (AltAz dönüşümü) genişletir; bir uydunun istasyon üzerinden geçiş penceresini (Acquisition/Loss of Signal) ve maksimum elevasyonunu hesaplar.
* **Temas Kapasitesi:** Her uydunun günlük sabit bir temas ihtiyacı vardır. İstasyonların en fazla ne kadarını karşılayabileceği, geçişler AOS/LOS anlarında bölünerek bir en büyük akış (maximum flow) problemi olarak kesin çözülür (`planner/ground_scheduler.py`).
* **Kapasite Planlama Senaryoları:** 525km/97.5° SSO referans yörünge profiline yakın **gerçek** Celestrak nesneleri (`tle_service.get_satellites_by_orbit_profile`, debris/ISS gibi alakasız yörünge aileleri elenerek) kullanılarak, 3/10/30/80 uydu × 1/2/3 istasyon ızgarasında karşılanamayan temas ihtiyacını karşılaştırır ve "açığı yarılamak için kaç ek istasyon gerekir" sorusuna, her adımda en çok kazandıran adayı ekleyerek cevap üretir.

#### Bulgu: İlk Kutup İstasyonu En Çok Kazandırır
SSO uyduları kutup istasyonlarından (örn. Svalbard, 78°N) her turda, orta enlemden (örn. Ankara, 40°N) günde yalnızca birkaç kez görülür. Uydu başına günde 30 dakika temas ihtiyacıyla (2 Temmuz 2026 verisi) karşılanamayan pay:

| Uydu | Ankara | + Konya | + Svalbard |
|:---:|:---:|:---:|:---:|
| 3 | %27,5 | %21,6 | %0,0 |
| 10 | %56,1 | %42,1 | %0,4 |
| 30 | %47,0 | %34,0 | %0,1 |
| 80 | %64,5 | %46,0 | %0,1 |

Bir istasyonlu ve iki istasyonlu senaryoların hepsinde aramanın seçtiği ilk istasyon Svalbard'dır. Sonuç bir üst sınırdır: uydular arası geçiş süresi ve hava koşulları sayılmaz.

> **Düzeltme:** v2.0.0'da "Kutup İstasyonu Darboğazı" adıyla yayımlanan, kutup istasyonunun kaybı artırdığı yönündeki bulgu geçersizdir. Eski ölçü, kaçırılan her geçişi kayıp sayıyordu; istasyon eklemek görünen geçiş sayısını, dolayısıyla ölçülen kaybı artırıyordu.

#### Veri ve Varsayımlar Şeffaflığı
| Parametre | Etiket |
|---|---|
| TLE verisi | **Gerçek** (Celestrak `stations`/`active`/`resource` ve dört parçalanma enkazı grubu, CSV olarak canlı indirme, grup başına en fazla iki saatte bir) |
| Senaryo uydu seçimi | **Gerçek veri**, referans SSO profiline en yakın nesneler — operatörün kendi constellation'ı değil, benzer yörünge fiziğine sahip gerçek nesneler |
| İstasyon koordinatları | **Gerçek koordinat**, varsayımsal aday havuzu (fiilen kurulu istasyon iddiası yok) |
| Uydu başına 30 dk/gün temas | **Mühendislik varsayımı**, dashboard'dan ve API'den değiştirilebilir |
| `min_elevation_deg=10°` | **Mühendislik varsayımı**, SATCOM endüstri pratiğine uygun (ITU-R P.618), operatöre özgü kalibre edilmemiş |
| Tarama adımı / senaryo süresi / uydu sayıları | **Mühendislik varsayımları** (performans-hassasiyet dengesi, günlük döngü, büyüme tahmini) |

Tam tablo ve gerekçeler: [RELEASE.md](RELEASE.md#veri-ve-varsayımlar-şeffaflığı).

### Bakım Etki Analizi (Maintenance Impact Analyzer)
Bir yer istasyonunda planlanan bakım çalışmasının (anten söküm, yazılım güncellemesi vb.) hangi uydu geçişlerini kaybettireceğini hesaplar:

* **B* → Ömür Dönüşümü:** Parçalı üstel atmosfer modeli (Vallado, Tablo 8-4; 150–1000 km) ile TLE'deki B* sürüklenme katsayısından tahmini yörünge ömrü türetilir; ömre göre uyduya bir "kayıp önceliği" ağırlığı atanır (<180 gün → 3.0, 180-365 gün → 2.0, >365 gün → 1.0).
* **B* Regresyonu:** B*, tek bir TLE anlık görüntüsü yerine `tle_history` tablosundaki geçmiş kayıtlara doğrusal regresyon uygulanarak hesaplanır — bozunma trendi hızlanan bir uydu daha yüksek ağırlık alır.
* **Pencere Skorlama:** 7 günlük ufku 30 dakikalık adımlarla tarayarak her aday bakım penceresi için maliyet puanını (kayıp geçişlerin `süre × ağırlık` toplamı) hesaplar ve birbiriyle çakışmayan en iyi/en kötü üç zaman aralığını sıralar (uzun bakımlarda daha az olabilir).

Detaylı doğrulama sonuçları: [RELEASE.md](RELEASE.md#bakım-etki-analizi-maintenance-impact-analyzer).

### Frontend

* **Canlı Harita Görünümü:** Leaflet.js haritası üzerinde (altlık: OpenStreetMap), seçilen uyduların SGP4 ile hesaplanmış yörünge yollarını (Lat/Lon/Alt) görselleştirir.
* **Çarpışma Analizi Arayüzü:** Kritik Riskler (`COLLISION`) ve Yakın Formasyon Uçuşları/Kenetlenmeler (`DOCKING`) olaylarını ayırarak görüntüler.
* **Manevra Planlama Modalı:** Seçilen bir çarpışma uyarısı için, hedeflenen güvenli mesafeye ulaşmak için gereken optimal DeltaV değerlerini gösteren etkileşimli bir arayüz sunar.
* **Manevra Tespiti Paneli:** Katalogdaki uydular için otomatik taranan geçmiş manevra olaylarını (tip, Δa/Δi/Δe, tahmini ΔV, güven skoru) listeler.
* **Canlı Yörünge Yenileme:** Haritadaki uydu işaretçisi, 100 dakikalık hesaplama penceresinin sonuna yaklaştığında arka planda otomatik olarak yeni bir yörünge parçası çekerek kesintisiz takip sağlar.
* **Sunucu Taraflı Sayfalama:** Uydu Kataloğu, Çarpışma Uyarıları, Manevra Tespiti ve SSA Zekası listeleri `page`/`limit` parametreleriyle sayfalanır; binlerce kaydın tamamı tek seferde DOM'a basılmaz.

### Küre Nasıl Çalışıyor?

Durum sayfasındaki Dünya hazır bir model ya da animasyon değildir. Her karesi, ekrandaki saate göre hesaplanır.

* **Şekil:** Dünya kutuplardan yaklaşık 21 km basıktır. Küre bu gerçek biçimle (WGS84 elipsoidi) çizilir, yörünge yükseklikleri de aynı ölçektedir.
* **Yüzey:** Gündüz tarafında NASA'nın Blue Marble görüntüsü, gece tarafında yine NASA'nın şehir ışıkları görüntüsü kullanılır.
* **Dönüş:** Dünya'nın o andaki açısı Greenwich yıldız zamanından gelir. Uydular bu sayede doğru ülkelerin üstünde görünür.
* **Gece ve gündüz:** Güneş'in yönü o an için hesaplanır. İki görüntü alacakaranlık kuşağında birbirine karışır.
* **Uydular:** Her nokta katalogdaki gerçek bir nesnedir. Tarayıcı konumları SGP4 ile üç dakikalık adımlarla hesaplar, aradaki hareketi ekran kartı konum ve hız bilgisinden tamamlar. Böylece 16 bin nesne aynı anda akıcı biçimde hareket eder.
* **Gölge:** Dünya'nın gölgesine giren nesneler soluklaşır.
* **Veri kullanımı:** Katalogdaki 18.752 nesnenin yörüngesi bir kez iner ve yaklaşık 1 MB tutar. Küre ne kadar izlenirse izlensin yeniden veri istenmez, katalog değişmediyse sonraki ziyarette de inmez.

Hesapların doğruluğu ölçüldü:

| Ne | Neyle karşılaştırıldı | En büyük fark |
| :--- | :--- | :--- |
| Alçak yörüngedeki ara konumlar | SGP4 | 45 m |
| Tarayıcıdaki SGP4 hesabı | Python SGP4 | 6 m |
| Dünya'nın dönüşü | Astropy | 60 m |
| Güneş'in yönü | Astropy | 0,01° |

Asıl hata payı TLE verisinin kendisindedir. Üretildiği anda bile 1 km kadar olabilir ve her gün büyür. Gerçek ölçekte olmayan tek şey noktaların boyutudur, yoksa hiçbiri görünmezdi. Ölçümlerin ayrıntısı [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) içindedir.

Kod: `dashboard/assets/js/globe.js`, `astronomy.js` ve `ephemeris.js`. Çizim için [three.js](https://threejs.org), konumlar için [satellite.js](https://github.com/shashwatak/satellite-js) kullanılır.

### TLE'den CSV'ye Geçiş

CelesTrak'ın [duyurusuna](https://celestrak.org/usage-policy.php) göre beş haneli uydu numaraları 11 Temmuz 2026'da tükendi. Yeni nesneler 100000'den başlayan altı haneli numaralar alıyor ve klasik TLE biçiminde yayımlanmıyor. Bu yüzden veriler artık CSV olarak indirilir.

24 Aralık 2026'da yapılan kontrolde, son 30 günde kataloğa giren 183 nesnenin tamamı altı haneliydi. TLE indiren bir program bunların hiçbirini göremez.

* **İndirme:** `ingest/gp_csv.py` CSV satırlarını okur. Bozuk bir satır atlanır, diğerlerini etkilemez.
* **Saklama:** Kayıtlar veritabanında yine iki satırlık TLE olarak durur. Eski arşiv ve manevra tespiti aynen çalışır, veritabanını yenilemek gerekmez.
* **Altı haneli numaralar:** TLE satırında beş karakterlik yer vardır. Alpha-5 yazımında ilk iki hane bir harfle gösterilir, örneğin 101460 satırda `A1460` olur. Arayüzde ve API'de numara her zaman tam haliyle görünür.
* **Nazik kullanım:** Her liste en fazla iki saatte bir istenir. CelesTrak bir isteği reddederse o liste iki saat beklenir, beklenmeyen bir hatada kalan listeler de istenmez.

| Kontrol | Sonuç |
| :--- | :--- |
| CelesTrak'ın aynı anda yayımladığı TLE ile karşılaştırma (109 nesne) | 70'i birebir aynı, 39'unda yalnızca dış merkezliğin son basamağı farklı |
| CSV'yi doğrudan kullanmaya göre konum farkı (183 yeni nesne) | O anda en çok 0,7 m, bir gün sonra ortanca 0,3 m |

Bir gün sonraki en büyük fark 57 metredir ve atmosfere girmek üzere olan bir roket gövdesine aittir. TLE verisinin kendi hatası yaklaşık 1 km'dir.

### Hazır Veri Dosyası

Yeni bir kurulum boş küreyle açılmasın diye GitHub Actions günde iki kez güncel bir veritabanı hazırlar (`.github/workflows/snapshot.yml`). Yörünge verilerini CelesTrak'tan indirir, manevraları tespit eder, çarpışma taramasını yapar ve sonucu [Releases](https://github.com/sebnembasak/astm-prototype/releases/tag/data) bölümündeki `astm.db.gz` dosyasına koyar.

* Uygulama bu dosyayı yalnızca hiç veritabanı yoksa indirir. Var olan veriler değiştirilmez.
* Dosyaya ulaşılamazsa ya da dosya bozuksa uygulama verileri kendisi CelesTrak'tan indirir.
* CelesTrak listelerinden biri alınamazsa yeni dosya yayımlanmaz, önceki yerinde kalır.
* Dosyada son üç günün TLE arşivi bulunur. Uydu sınıflandırması ve yer istasyonları içinde değildir.

### ASTM-Demo Örneği
[![ASTM Demo Video](docs/Screenshots/dashboard.png)](https://vimeo.com/1145363572)
> *Demoyu izlemek için yukarıdaki görsele tıklayınız.*
Demo videosuna ve rapora ```docs``` dizininden ulaşabilirsiniz. Demo videosunu görüntülemek için ```view raw``` seçeneğine basıp videoyu indirebilirsiniz. **Video Aralık 2025 tarihli olduğundan güncel modülleri ve değişiklikleri içermemektedir**.

## Kurulum ve Çalıştırma

### En Kolay Yol: Docker

1. [Docker Desktop](https://www.docker.com/products/docker-desktop/) kurun ve açın.
2. Terminale şu satırı yapıştırın:

   ```bash
   docker run --rm --pull always -p 127.0.0.1:8000:8000 -v astm-data:/app/data ghcr.io/sebnembasak/astm-prototype
   ```

3. Tarayıcıda [http://localhost:8000](http://localhost:8000) adresini açın.

Kodu indirmek, Python kurmak ya da parola belirlemek gerekmez. İlk açılışta
[hazır veri dosyası](#hazır-veri-dosyası) indirilir, böylece küre dolu gelir. Durdurmak için terminalde `Ctrl+C` kullanın. Veriler `astm-data`
biriminde saklanır, sonraki açılışlarda yalnızca eskiyenler yenilenir.

Görev sınıflandırması UCS uydu veri setini gerektirir. Veri seti pakete dahil değildir.

### Tanıtım Sürümü: Render

Projeyi kurmadan göstermek için [Render](https://render.com)'ın ücretsiz planında bir tanıtım sürümü yayınlanabilir. Ayarları `render.yaml` dosyasındadır. Render'da **New > Blueprint** ile bu depo seçilir, başka bir ayar gerekmez. Sürekli kullanım için Docker önerilir.

Ziyaretçiler bütün sayfaları gezebilir, tarama, istasyon ve bakım hesaplarını anahtarsız başlatabilir. Ücretsiz planın sınırları şunlardır:

| Sınır | Sonucu |
| :--- | :--- |
| 15 dakika ziyaret olmazsa site uyur | Sonraki ilk ziyaret bir dakika ya da daha uzun sürebilir |
| İşlemcinin onda biri kullanılabilir | Bilgisayarda birkaç saniye süren hesaplar burada bir iki dakika sürebilir. Hesaplar sırayla yapılır, en fazla 10 işlem bekler |
| Bellek 512 MB | Bütün hesaplar denendi, en yüksek kullanım 440 MB oldu |
| Aylık veri kotası 5 GB | İlk ziyaret yaklaşık 1 MB indirir. Kota ayda kabaca 4.500 ilk ziyarete yeter |
| Disk kalıcı değildir | Site uyuyunca yapılan hesaplar silinir, açılışta [hazır veri dosyası](#hazır-veri-dosyası) yeniden indirilir |

Üç düğme tanıtım sürümünde sonuç vermez:

* **TLE güncelle:** CelesTrak'a gereksiz istek gitmesin diye kapalıdır. Veriler günde iki kez hazırlanan dosyadan gelir.
* **Modeli eğit** ve **Kataloğu sınıflandır:** Gereken UCS veri seti pakete dahil olmadığı için çalışmaz, Sınıflandırma sayfası boş görünür.

### Kaynak Koddan Çalıştırma

#### Gereksinimler

* Python 3.12+
* Git

#### Adımlar

1.  **Projeyi Klonlama:**
    ```bash
    git clone https://github.com/sebnembasak/astm-prototype
    cd astm-prototype
    ```

2.  **Sanal Ortam Oluşturma ve Bağımlılıkları Yükleme:**
    ```bash
    # Sanal ortamı oluştur ve etkinleştir
    python -m venv .venv
    source .venv/bin/activate
    
    # Sabitlenmiş bağımlılıkları yükle (geliştirme ve testler için requirements-dev.txt)
    pip install -r requirements-dev.txt
    ruff check .
    pytest
    ```

    Bağımlılıklar `pyproject.toml`'da tanımlıdır; `requirements.txt` (çalışma zamanı) ve
    `requirements-dev.txt` (çalışma zamanı + test ve kod stili) bu tanımdan üretilen kilit dosyalarıdır.
    Bir bağımlılık eklendiğinde veya güncellendiğinde kilitler `pip-tools` ile yeniden üretilir:
    ```bash
    pip-compile --strip-extras -o requirements.txt pyproject.toml
    pip-compile --extra dev --strip-extras -o requirements-dev.txt pyproject.toml
    ```

3.  **Veritabanını Başlatma (isteğe bağlı):**
    Tablolar sunucu açılışında da otomatik oluşturulur.
    ```bash
    python -m backend.models.db
    ```

4.  **TLE Verilerini Çekme (isteğe bağlı):**
    Sunucu, 12 saatten eski TLE'leri açılışta kendisi yeniler. Elle çekmek için:
    ```bash
    python -m ingest.tle_fetcher
    ```

5.  **API Sunucusunu Başlatma:**
    Uvicorn ile FastAPI uygulamasını çalıştırın.
    ```bash
    uvicorn main:app --reload
    ```
    Sunucu varsayılan olarak `http://127.0.0.1:8000` adresinde başlayacaktır.

`GET /health` veritabanı okunabiliyorsa 200, okunamıyorsa 503 döner.

### Yapılandırma

Ayarlar `backend/config.py` içindeki `Settings` nesnesinde toplanır; ortam değişkenlerinden veya
proje kökündeki `.env` dosyasından okunur (ortam değişkenleri önceliklidir). Başlamak için:

```bash
cp .env.example .env
```

Kendi bilgisayarınızda çalıştırırken parola gerekmez. Sunucuyu başkalarının erişebileceği bir yere
kurarsanız `ASTM_API_KEY` ile bir anahtar belirleyin. Tanımlamazsanız TLE güncelleme ve tarama gibi
işlemler uzaktan başlatılamaz. Dashboard anahtarı ilk işlemde sorar.

| Değişken | Varsayılan | Açıklama |
| :--- | :--- | :--- |
| `ASTM_API_KEY` | yok | İşlemleri uzaktan başlatmak için gereken anahtar |
| `ASTM_PUBLIC_DEMO` | `false` | Açıkken herkes anahtarsız hesap başlatabilir, TLE'ler yalnızca hazır veri dosyasından gelir |
| `ASTM_ALLOWED_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | CORS'ta izin verilen, virgülle ayrılmış origin'ler |
| `ASTM_DATA_DIR` | `data` | Veritabanı, SSA modeli ve UCS verisinin dizini; göreli yollar proje kökünden çözülür |
| `ASTM_DASHBOARD_DIR` | `dashboard` | Web arayüzü dosyalarının dizini |
| `ASTM_SNAPSHOT_URL` | GitHub Releases | İlk açılışta indirilen hazır veritabanı, boş bırakılırsa indirilmez |
| `ASTM_LOG_LEVEL` | `INFO` | Uygulama loglarının seviyesi: `DEBUG`, `INFO`, `WARNING`, `ERROR` |

Veritabanı şeması açılışta otomatik güncellenir; güncellemeden önce veri dizinine
`astm.v<sürüm>.bak.db` adıyla bir yedek alınır.

### Erişilebilirlik

* **Web Arayüzü:** `http://127.0.0.1:8000/`
* **API Dokümantasyonu (Swagger UI):** `http://127.0.0.1:8000/docs`

### Arka Plan İşleri

TLE güncelleme, çarpışma taraması, SSA eğitimi ve analizi, manevra tespiti, yer istasyonu
senaryoları ve bakım analizi arka planda, sırayla çalışır. `POST` isteği `202` ile bir iş `id`'si
döner; durum, sonuç veya hata `GET /jobs/{id}` ile okunur. Aynı iş zaten sürüyorsa yenisi
başlatılmaz, süren işin `id`'si döner.

İşler bellekte tutulur: sunucu yeniden başlarsa yarım kalanlar kaybolur ve uygulama tek süreçle
(`--workers` kullanmadan) çalıştırılmalıdır.

## Temel Hesaplama Modülleri

| Modül | Dosya Yolu | Sorumluluk                                                                                             |
| :--- | :--- |:-------------------------------------------------------------------------------------------------------|
| **SGP4 Propagatör** | `processing/propagator.py` | TLE'den alınan yörüngeyi belirli bir zamana kadar ilerletir (r ve v vektörlerini TEME'de verir).       |
| **Koordinat Dönüşümü** | `processing/coord_utils.py` | TEME (uzay) koordinatlarını haritada çizmek için Lat/Lon/Alt (Dünya yüzeyi) değerlerine çevirir        |
| **Yörünge Elemanları** | `processing/orbital_elements.py` | TLE'den ortalama eğim, dış merkezlik, periyot ve irtifa değerlerini hesaplar |
| **Budama (Pruner)** | `processing/pruner.py` | **cKDTree** kullanarak iki saatlik pencere boyunca birbirine yaklaşan aday çiftleri hızlıca seçer |
| **CDM Yazıcı** | `processing/cdm.py` | Yakınlaşmayı CCSDS Conjunction Data Message olarak yazar |
| **Manevra Optimizasyonu** | `planner/optimizer.py` | Mesafe ve çarpışma olasılığı hedefini sağlayan en küçük DeltaV'yi ve ateşleme zamanını bulur |
| **Manevra Tespiti** | `processing/maneuver_detection.py` | Ardışık TLE'ler arasında doğal kuvvetlerin açıklamadığı yörünge değişimlerinden geçmiş manevraları tespit eder |
| **Yer İstasyonu Görüş Geometrisi** | `processing/ground_station.py` | TEME konumundan topocentric elevasyon açısı hesaplar, AOS/LOS geçiş pencerelerini bulur |
| **Yer İstasyonu Çizelgeleme** | `planner/ground_scheduler.py` | İstasyonların karşılayabileceği en yüksek temas süresini en büyük akış problemi olarak hesaplar |
| **Bakım Etki Analizi** | `service/maintenance_service.py`, `processing/orbital_lifetime.py` | B*'tan atmosfer modeliyle yörünge ömrü/ağırlık türetir, 7 günlük ufukta bakım penceresi maliyetini puanlar |

## Test ve Doğrulama

Çekirdek uzay mekaniği modülleri (`processing/conjunction.py`, `planner/optimizer.py`) için `tests/` dizininde deterministik birim testleri bulunur. Testler, SGP4 yerine doğrusal veya iki cisim hareketi kullanan basit propagator fonksiyonlarıyla, el ile doğrulanabilir kapalı-form sonuçlar üzerinden çalışır:

```bash
pytest tests/ -v
```

## Proje Yapısı

Proje, Servis Katmanı Mimarisi (Service Layer Architecture) kullanılarak tasarlanmıştır.

| Dizin | Amaç                                                                                                      |
| :--- |:----------------------------------------------------------------------------------------------------------|
| **backend/api** | FastAPI router'ları, HTTP isteklerini (`router_*.py`) işler                                               |
| **backend/services.py** | Servislerin oluşturulup birbirine bağlandığı tek yer; endpoint'lere FastAPI bağımlılığı olarak verilir. |
| **service** | İş mantığı katmanı. API ile çekirdek hesaplama (`processing`, `planner`) modüllerini bağlar               |
| **processing** | Çekirdek uzay mekaniği ve matematiksel hesaplamalar (SGP4, koordinat dönüşümü, budama, çarpışma analizi). |
| **planner** | Optimizasyon motorunu ve manevra hesaplama algoritmalarını içerir.                                        |
| **ingest** | Harici veri kaynaklarından (Celestrak) veri çekme işlemleri (`tle_fetcher.py`) ve CSV'yi TLE'ye çevirme (`gp_csv.py`). |
| **backend/models** | Veritabanı şemaları ve bağlantı ayarları (`db.py`).                                                       |
| **main.py** | FastAPI uygulamasının ana giriş noktası.                                                                  |
| **dashboard/assets/js** | ES modülleri: `main.js` düğmeleri bağlar, `views/` her sayfanın kodunu, diğer dosyalar ortak parçaları (API istemcisi, iş takibi, bildirimler) içerir. |
| **dashboard/assets** | Ayrıca CSS ve görsel dosyaları. |

Projenin bilinen sınırlamaları ve kaynaksız varsayımları şeffafça belgelenmiştir: [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## Diyagramlar
Tüm diyagramların düzenlenebilir `.drawio` kaynakları ve açık/koyu tema PNG çıktıları `docs/Diagrams/` altındadır.

### Sistem Mimarisi (v1.4.0):
![Sistem Mimarisi](docs/Diagrams/sistem_mimarisi.png "Katmanlı Sistem Mimarisi")

### Çarpışma Tarama Pipeline (TLE'den Karara):
![Çarpışma Tarama Pipeline](docs/Diagrams/conjunction_pipeline.png "Çarpışma Tarama Pipeline")

### Kaçınma Manevrası Optimizasyonu (Sequence):
![Manevra Optimizasyonu](docs/Diagrams/manevra_optimizasyonu.png "Manevra Optimizasyonu Sequence Diyagramı")

### SSA / Yapay Zeka Pipeline:
```mermaid
flowchart LR
    TLE[Katalog TLE'leri] --> EL[Yörünge elemanları]
    EL --> REG[Yörünge rejimi<br/>fiziksel kurallar]
    EL --> ANO[Anomali<br/>Isolation Forest]
    EL --> DEC[Sönümlenme riski<br/>irtifa ve BSTAR]
    TLE --> K1{UCS kaydı<br/>var mı?}
    K1 -- evet --> PUR[Görev ve kaynağı]
    K1 -- hayır --> K2{Uydu mu?}
    K2 -- hayır --> TYP[Nesne tipi<br/>görev atanmaz]
    K2 -- evet --> K3{Ailesi<br/>biliniyor mu?}
    K3 -- evet --> PUR
    K3 -- hayır --> RF[Random Forest<br/>tahmin ve güven]
    RF --> PUR
    REG & ANO & DEC & PUR & TYP --> DB[(satellite_intelligence)]
```

### Yer İstasyonu Kapasite Planlama — Modül Mimarisi & Akış:
![Ground Station Scheduling](docs/Diagrams/ground_station_scheduling.png "Ground Station Scheduling")

Sistem hakkında detaylı bilgiye ```docs``` klasörü altındaki ```astm-rapor.pdf``` dosyasından ulaşabilirsiniz.


## Ekran Görüntüleri

> Aşağıdaki tüm görüntüler `docs/Screenshots_v2/` klasöründedir ve v2.0.0 itibarıyla gerçek backend'e bağlı, gerçek veriyle (canlı Celestrak TLE'leri, gerçek TLE'lerden hesaplanan çarpışma/manevra/kapasite sonuçları) çekilmiştir — mock veri değildir. Eski (Aralık 2025) görüntüler `docs/Screenshots/` altında arşiv olarak kalmıştır.

### Operasyon Merkezi (Dashboard)
![Dashboard](docs/Screenshots_v2/01_dashboard.png "Operasyon Merkezi")
Katalogdaki toplam uydu sayısı, son taramada bulunan kritik risk sayısı ve tespit edilen gerçek manevra sayısını gösteren ana özet ekranı. Sağdaki "Hub Komutları" TLE güncelleme ve çarpışma taramasını tetikler.

### Dashboard — Sayfa Açıklama Kutusu
![Dashboard Açıklama](docs/Screenshots_v2/02_dashboard_aciklama.png "Dashboard açıklama kutusu")
Her sayfada bulunan katlanabilir "Bu sayfa ne anlatıyor?" kutusu — sayfadaki terimleri ve hesaplama mantığını teknik olarak açıklar.

### Uydu Veritabanı
![Uydu Veritabanı](docs/Screenshots_v2/03_uydu_veritabani.png "Uydu Veritabanı")
Celestrak'tan çekilen gerçek TLE kataloğu (300+ nesne) — yörünge parametreleri ve kaynak gruplarıyla listelenir.

### Uydu Arama
![Uydu Arama](docs/Screenshots_v2/04_uydu_arama_sonucu.png "Uydu arama sonucu")
İsme göre filtrelenmiş katalog araması (örnek: "ISS").

### Çarpışma Analizi — Riskler
![Çarpışma Analizi](docs/Screenshots_v2/05_carpisma_analizi_riskler.png "Çarpışma Analizi - Riskler")
SGP4 ile yayılan gerçek TLE çiftleri arasında hesaplanan en yakın yaklaşım (TCA) listesi. Görüntü önceki sürümden; ilk sütunda artık mesafeye dayalı yüzde yerine tahmini çarpışma olasılığı (Pc) gösterilir.

### Çarpışma Analizi — Bilinen Sınırlama Uyarısı
![Çarpışma Analizi Açıklama](docs/Screenshots_v2/06_carpisma_analizi_aciklama_uyari.png "Bilinen sınırlama uyarısı")
Bu sayfanın açıklama kutusu, CSS modülleri arası epoch tutarsızlığı artefaktı gibi bilinen sınırlamaları doğrudan kullanıcıya bildirir (detay: `KNOWN_LIMITATIONS.md`).

### Kaçınma Manevrası — Hesaplama Ekranı
![Kaçınma Manevrası Modal](docs/Screenshots_v2/07_kacinma_manevrasi_modal_bos.png "Kaçınma manevrası modalı")
Bir risk satırındaki "araç" ikonuyla açılan, hedef güvenli mesafe girilen optimizasyon ekranı.

### Kaçınma Manevrası — Sonuç
![Kaçınma Manevrası Sonuç](docs/Screenshots_v2/08_kacinma_manevrasi_sonuc.png "Kaçınma manevrası sonucu")
Ateşleme zamanı, gereken Delta-V ve yeni mesafe. Görüntü önceki sürümden; ekranda artık Delta-V'nin RTN bileşenleri ve çarpışma olasılığının manevra öncesi ve sonrası da gösterilir.

### Kenetlenme & Formasyon
![Kenetlenme](docs/Screenshots_v2/09_kenetlenme_formasyon.png "Kenetlenme ve Formasyon uçuşu")
Mesafe ve bağıl hız eşiklerine göre "kenetli/formasyon" (DOCKING) olarak sınıflandırılan gerçek nesne çiftleri (örn. CSS/ISS modülleri).

### Çarpışmayı Haritada İzleme
![Haritada İzleme](docs/Screenshots_v2/10_carpisma_haritada_izleme.png "Çarpışma olayının haritada gösterimi")
Bir yakınlaşma olayındaki iki nesnenin, TCA anındaki konumlarıyla haritada gösterimi.

### Yörünge Simülasyonu (Canlı Harita)
![Yörünge Simülasyonu](docs/Screenshots_v2/11_yorunge_simulasyonu.png "Yörünge Simülasyonu")
Seçilen bir uydunun gerçek SGP4 propagasyonuyla hesaplanan yörünge izi. "CANLI TAKİP" ile marker'ın 1 saniyelik aralıklarla hareket ettiğini gösterir.

### Manevra Tespiti
![Manevra Tespiti](docs/Screenshots_v2/12_manevra_tespiti.png "Manevra Tespiti")
Ardışık TLE'lerden tespit edilen manevralar ve tahmini ΔV değerleri. Görüntü önceki sürümden; doğal alçalma artık listelenmez, tipler İrtifa Değişimi, Eğim Değişimi ve Kombine'dir.

### SSA Zekası — Sınıflandırma ve Kümeleme
![SSA Zekası](docs/Screenshots_v2/13_ssa_zekasi.png "SSA Zekası")
Yörünge rejimi haritası ve katalogdaki nesnelerin görevleri. Görüntü önceki sürümden; rejimler artık fiziksel kurallarla belirlenir ve görevin kaynağı ayrıca gösterilir.

### SSA Zekası — Model Performans Raporu
![SSA Performans Raporu](docs/Screenshots_v2/14_ssa_performans_raporu.png "SSA Model Performans Raporu")
Modelin confusion matrix'i, sınıf bazlı precision/recall/F1 metrikleri ve özellik önem düzeyleri. Görüntü önceki sürümden; metrikler artık modelin eğitimde görmediği uydu ailelerinde ölçülür.

### Yer İstasyonu Kapasite Planlama — Sayfa Açıklaması
![Yer İstasyonu Açıklama](docs/Screenshots_v2/15_yer_istasyonu_planlama_aciklama.png "Yer İstasyonu Planlama açıklama kutusu")
Sayfadaki terimlerin açıklaması. Görüntü önceki sürümden ve artık geçersiz olan "Kutup İstasyonu Darboğazı" bulgusunu içerir.

### Yer İstasyonu Kapasite Planlama — Genel Görünüm
![Yer İstasyonu Genel](docs/Screenshots_v2/16_yer_istasyonu_planlama_genel.png "Yer İstasyonu Planlama")
Aday istasyon haritası ve senaryo parametreleri (uydu sayısı, istasyon sayısı, süre).

### Yer İstasyonu Kapasite Planlama — Tekil Senaryo Sonucu
![Yer İstasyonu Senaryo Sonuç](docs/Screenshots_v2/17_yer_istasyonu_senaryo_sonuc.png "Tekil senaryo sonucu")
10 uydu / 2 istasyon senaryosu sonucu. Görüntü önceki sürümden; ekranda artık temas ihtiyacı, karşılanan süre ve açığın nedeni gösterilir.

### Yer İstasyonu Kapasite Planlama — Tüm Senaryolar (Izgara)
![Yer İstasyonu Grid Sonuç](docs/Screenshots_v2/19_yer_istasyonu_grid_sonuc.png "Senaryo ızgarası sonucu")
3/10/30/80 uydu × 1/2/3 istasyon ızgarasının tam koşusu ve her satırda eklenmesi önerilen istasyonlar. Görüntü önceki sürümden ve eski kayıp ölçüsünü gösterir.

### Bakım Etki Analizi
![Bakım Etki Analizi](docs/Screenshots_v2/21_bakim_etki_analizi.png "Bakım Etki Analizi")
Ankara istasyonu için 4 saatlik bakım senaryosu — 7 günlük ufukta gerçek SGP4 geçişleriyle hesaplanan en iyi (yeşil, "Sıfır Kayıp") ve en kötü (kırmızı) bakım zaman aralıkları, B*'tan türetilen uydu ağırlıklarıyla puanlanmış.
