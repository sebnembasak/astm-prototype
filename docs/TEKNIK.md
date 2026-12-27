# Teknik Belge

[English](TECHNICAL.md) | [Ana sayfa](../README.md)

* [Mimari](#mimari)
* [Yöntemler](#yöntemler)
* [Veri](#veri)
* [Geliştirme](#geliştirme)
* [Tanıtım sürümü: Render](#tanıtım-sürümü-render)

## Mimari

```mermaid
flowchart TB
    UI[Arayüz<br/>dashboard] -->|HTTP| API[Uç noktalar<br/>backend/api]
    API --> JOBS[İş kuyruğu<br/>backend/jobs.py]
    API --> SVC[İş mantığı<br/>service]
    JOBS --> SVC
    SVC --> CALC[Hesaplar<br/>processing, planner]
    SVC --> REPO[SQL sorguları<br/>backend/repositories]
    SVC --> ING[Veri indirme<br/>ingest]
    REPO --> DB[(SQLite)]
```

| Dizin | Görevi |
| :--- | :--- |
| `backend/api` | HTTP uç noktaları, giriş denetimi ve hata mesajları |
| `backend/services.py` | Servislerin kurulup birbirine bağlandığı tek yer |
| `backend/repositories` | Bütün SQL sorguları |
| `backend/models` | Veritabanı bağlantısı ve sürümlü şema geçişleri |
| `backend/snapshot.py` | Hazır veri dosyasını üretme ve ilk açılışta indirme |
| `service` | İş mantığı |
| `processing` | Yörünge, çarpışma, manevra ve geçiş hesapları |
| `planner` | Kaçınma manevrası ve istasyon kapasitesi optimizasyonu |
| `ingest` | CelesTrak ve GCAT verisini okuma |
| `dashboard/assets/js` | Arayüz. `views/` her sayfanın kodunu içerir |

Uzun hesaplar arka planda sırayla çalışır. `POST` isteği `202` ve bir iş numarası döner, sonuç `GET /jobs/{id}` ile okunur. Aynı iş sürüyorsa yenisi başlatılmaz. İşler bellekte tutulur, bu yüzden uygulama tek süreçle çalıştırılmalıdır.

## Yöntemler

### Çarpışma taraması

1. İki saatlik pencere 30 saniyelik adımlarla örneklenir. Her adımda birbirine yakın nesneler KD ağacıyla bulunur (`processing/pruner.py`).
2. Kalan çiftlerin en yakın geçiş zamanı ve mesafesi SGP4 ve Brent yöntemiyle hesaplanır (`processing/conjunction.py`).
3. Çarpışma olasılığı kısa süreli karşılaşma varsayımıyla, Chan serisinin ilk terimiyle bulunur (`processing/collision_probability.py`). Yörünge verisi belirsizlik bilgisi içermediği için konum hatası verinin yaşından tahmin edilir.

Verisi üç günden eski nesneler taranmaz, 5 km'den uzak geçişler kaydedilmez. Her yakınlaşma CCSDS 508.0-B-1 biçiminde bir CDM dosyası olarak indirilebilir.

### Kaçınma manevrası

`planner/optimizer.py`, hem istenen mesafeyi hem de 10⁻⁵ çarpışma olasılığını sağlayan en küçük hız değişimini arar. Ateşleme zamanı ve yönü birlikte seçilir, en yakın geçiş manevradan sonra yeniden hesaplanır. Sonuç RTN bileşenleriyle verilir.

### Manevra tespiti

`processing/maneuver_detection.py` aynı uydunun art arda gelen iki kaydını karşılaştırır. Sürtünme, Güneş ve Ay etkisi SGP4 ile iki yönde hesaplanıp çıkarılır. Kalan fark sabit alt sınırı, sürtünme hesabının belirsizliğini ve uydunun kendi gürültüsünü aşarsa manevra sayılır.

Enkaz ve roket gövdeleri ile aralarında 14 günden fazla olan kayıtlar karşılaştırılmaz. Aralarında ortanca 3 gün olan kayıtlarla yapılan ölçümde, manevra yapamayan 2.299 enkazın 21'i (%0,9) eşiği aştı.

### Sınıflandırma

* **Görev:** Önce GCAT kaydına bakılır. Kayıt yoksa aynı adı taşıyan uydu ailesinin ortak görevi kullanılır. Geriye kalan uyduların görevini Random Forest yörüngeden tahmin eder. Her sonucun yanında kaynağı yazar.
* **Model başarısı:** 18.998 uydu ve 1.541 aileyle eğitildi. Hiç görmediği ailelerde doğruluğu %44, makro F1 değeri 0,22. Her aileye en yaygın görevi söylemek %26 verir. Aynı ailenin uyduları eğitim ve sınavda birlikte bulunmaz, yoksa ölçüm yalnızca Starlink'i tanımayı ölçerdi.
* **Yörünge türü:** Yüksekliğe, tur süresine ve dış merkezliğe bakan sabit kurallarla bulunur.
* **Sıra dışı yörünge:** Isolation Forest, katalogdan en çok ayrışan %3'ü işaretler.

### Yer istasyonları

Geçişler, uydunun ufuktan yüksekliğiyle hesaplanır. İstasyonların karşılayabileceği en uzun toplam temas, en büyük akış problemi olarak kesin çözülür (`planner/ground_scheduler.py`). Yeni istasyonlar, her adımda en çok temas kazandıran aday seçilerek eklenir.

Güneş eşzamanlı uydularda ilk kutup istasyonu en büyük farkı yaratır. Aşağıdaki tablo, uydu başına günde 30 dakika temas ihtiyacının karşılanamayan payını gösterir (2 Temmuz 2026 verisi):

| Uydu | Ankara | Ankara ve Konya | Ankara ve Svalbard |
| :---: | :---: | :---: | :---: |
| 3 | %27,5 | %21,6 | %0,0 |
| 10 | %56,1 | %42,1 | %0,4 |
| 30 | %47,0 | %34,0 | %0,1 |
| 80 | %64,5 | %46,0 | %0,1 |

Uydu değiştirme süresi ve hava koşulları sayılmaz, bu yüzden sonuç bir üst sınırdır.

### Bakım planı

Önümüzdeki yedi gün 30 dakikalık adımlarla taranır ve her başlangıç saati için kaybedilen temas hesaplanır. Ömrü kısalan uydulara daha yüksek ağırlık verilir. Ömür, sürtünme katsayısı B* ve üstel bir atmosfer modeliyle kabaca tahmin edilir (`processing/orbital_lifetime.py`).

### Küre

* Dünya, WGS84 elipsoidiyle gerçek biçiminde çizilir. Yörüngeler aynı ölçektedir, yalnızca noktalar büyütülmüştür.
* Dünya'nın açısı Greenwich yıldız zamanından, gece sınırı Güneş'in o anki yönünden gelir.
* Tarayıcı bütün konumları SGP4 ile üç dakikalık adımlarla hesaplar. Aradaki hareketi ekran kartı konum ve hızdan tamamlar.
* Kataloğun tamamı bir kez iner ve yaklaşık 1 MB tutar. Değişmediyse sonraki ziyarette yeniden inmez.

Kod `globe.js`, `astronomy.js` ve `ephemeris.js` dosyalarındadır.

## Veri

| Veri | Kaynak | Yenilenme |
| :--- | :--- | :--- |
| Yörüngeler | [CelesTrak](https://celestrak.org) | Her liste en fazla iki saatte bir |
| Görev ve ülke | [GCAT](https://planet4589.org/space/gcat), J. McDowell, CC BY 4.0 | Model eğitilirken, en fazla günde bir |
| Aday istasyonlar | `ground_scheduling_config.py` | Gerçek koordinatlar, varsayımsal istasyonlar |

### CSV'ye geçiş

[CelesTrak'ın duyurusuna](https://celestrak.org/usage-policy.php) göre beş haneli uydu numaraları 11 Temmuz 2026'da tükendi. Yeni nesneler altı haneli numara alıyor ve klasik TLE biçiminde yayımlanmıyor. ASTM bu yüzden verileri CSV olarak indirir. 24 Aralık 2026'da son 30 günde eklenen 183 nesnenin tamamı altı haneliydi.

Kayıtlar veritabanında yine iki satırlık TLE olarak durur. Altı haneli numaralar Alpha-5 ile yazılır, örneğin 101460 satırda `A1460` olur. Arayüz ve API her zaman tam numarayı gösterir. Dönüşümün eklediği konum farkı 183 yeni nesnede o an için en çok 0,7 m ölçüldü.

### Hazır veri dosyası

GitHub Actions günde iki kez güncel bir veritabanı hazırlar (`.github/workflows/snapshot.yml`): yörüngeleri indirir, manevraları tespit eder, çarpışma taramasını ve sınıflandırmayı yapar. Sonuç [Releases](https://github.com/sebnembasak/astm-prototype/releases/tag/data) bölümündeki `astm.db.gz` dosyasıdır.

* Uygulama bu dosyayı yalnızca hiç veritabanı yoksa indirir, var olan veriye dokunmaz.
* Dosyaya ulaşılamazsa yörüngeleri kendisi CelesTrak'tan indirir.
* Listelerden biri alınamazsa yeni dosya yayımlanmaz, önceki yerinde kalır.
* Son üç günün yörünge arşivi dosyadadır. Eğitilmiş model dosyası içinde değildir, yeniden sınıflandırmak için önce **Modeli eğit** düğmesine basın.

## Geliştirme

Python 3.12 ve Git gerekir.

```bash
git clone https://github.com/sebnembasak/astm-prototype
cd astm-prototype
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn main:app --reload
```

Arayüz [localhost:8000](http://localhost:8000), API belgesi [localhost:8000/docs](http://localhost:8000/docs) adresinde açılır. `GET /health` veritabanı okunabiliyorsa 200, okunamıyorsa 503 döner. Veriler 12 saatten eskiyse açılışta yenilenir.

Testler ve kod denetimi:

```bash
pytest
ruff check .
```

Testler internete çıkmaz. Bağımlılıklar `pyproject.toml` dosyasındadır, kilit dosyaları `pip-tools` ile üretilir:

```bash
pip-compile --strip-extras -o requirements.txt pyproject.toml
pip-compile --extra dev --strip-extras -o requirements-dev.txt pyproject.toml
```

### Ayarlar

Ayarlar ortam değişkenlerinden ya da `.env` dosyasından okunur. `.env.example` dosyasını kopyalayarak başlayabilirsiniz.

| Değişken | Varsayılan | Açıklama |
| :--- | :--- | :--- |
| `ASTM_API_KEY` | yok | Sunucuya başka bilgisayarlardan erişiliyorsa işlem başlatmak için gereken anahtar |
| `ASTM_PUBLIC_DEMO` | `false` | Herkes anahtarsız hesap başlatabilir, veriler yalnızca hazır dosyadan gelir |
| `ASTM_ALLOWED_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | Tarayıcıdan API'ye erişebilen adresler |
| `ASTM_DATA_DIR` | `data` | Veritabanı ve modelin dizini |
| `ASTM_DASHBOARD_DIR` | `dashboard` | Arayüz dosyalarının dizini |
| `ASTM_SNAPSHOT_URL` | GitHub Releases | Hazır veri dosyası, boş bırakılırsa indirilmez |
| `ASTM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` ya da `ERROR` |

Kendi bilgisayarınızda anahtar gerekmez. Anahtar tanımlanmamış bir sunucuda veri değiştiren ve hesap başlatan işlemler uzaktan çalışmaz.

Veritabanı şeması açılışta kendiliğinden güncellenir, öncesinde veri dizinine `astm.v<sürüm>.bak.db` adıyla yedek alınır.

## Tanıtım sürümü: Render

[astm-prototype.onrender.com](https://astm-prototype.onrender.com), [Render](https://render.com)'ın ücretsiz planında `render.yaml` ayarlarıyla çalışır. Kendi kopyanızı yayınlamak için Render'da **New > Blueprint** ile depoyu seçin.

| Sınır | Sonucu |
| :--- | :--- |
| 15 dakika ziyaret olmazsa uyur | Sonraki ilk açılış bir dakikayı geçebilir |
| İşlemcinin onda biri | Saniyeler süren hesaplar dakikalar sürebilir. Hesaplar sırayla yapılır, en fazla 10 iş bekler |
| 512 MB bellek | Ziyaretçilerin başlatabildiği hesaplar denendi, en yüksek kullanım 440 MB oldu |
| Ayda 5 GB veri | İlk ziyaret yaklaşık 1 MB indirir, kota kabaca 4.500 ilk ziyarete yeter |
| Disk kalıcı değil | Uyuyunca hesaplar silinir, açılışta hazır veri dosyası yeniden indirilir |

Tanıtım sürümünde **TLE güncelle**, **Modeli eğit** ve **Kataloğu sınıflandır** düğmeleri kapalıdır, çünkü bu veriler hazır dosyayla gelir. Yer istasyonu eklemek de kapalıdır.
