<div align="center">

<img src="dashboard/assets/img/logo.svg" width="72" alt="">

# ASTM

**Yörüngedeki binlerce nesneyi canlı izleyen, çarpışma risklerini hesaplayan açık kaynak uzay trafiği uygulaması**

<a href="README.en.md"><img src="https://img.shields.io/badge/%F0%9F%87%AC%F0%9F%87%A7_Read_in-English-ffc24d?style=for-the-badge&labelColor=111" height="36" alt="Read in English"></a>

<a href="https://astm-prototype.onrender.com"><img src="https://img.shields.io/badge/Canl%C4%B1_tan%C4%B1t%C4%B1m-a%C3%A7-2f81f7?style=flat-square" alt="Canlı tanıtım"></a>
<a href="#kendi-bilgisayarınızda-çalıştırın"><img src="https://img.shields.io/badge/Docker-tek_komut-2496ed?style=flat-square&logo=docker&logoColor=white" alt="Docker"></a>
<a href="https://github.com/sebnembasak/astm-prototype/actions/workflows/ci.yml"><img src="https://github.com/sebnembasak/astm-prototype/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
<a href="https://github.com/sebnembasak/astm-prototype/actions/workflows/snapshot.yml"><img src="https://github.com/sebnembasak/astm-prototype/actions/workflows/snapshot.yml/badge.svg" alt="Veri güncellemesi"></a>

<img src="docs/images/demo.gif" width="100%" alt="Dünya çevresindeki uydular ve iki uydunun yaklaşma anı">

</div>

Yukarıdaki her nokta gerçek bir uydu ya da enkaz parçasıdır ve hesaplanan yerinde durur. ASTM bu nesnelerin güncel yörünge verisini indirir, önümüzdeki iki saatte birbirine yaklaşacak çiftleri bulur, çarpışma olasılığını hesaplar ve gerekiyorsa kaçınma manevrası önerir.

Proje, Milli Uzay Programı'nın uzay nesnelerinin yerden gözlemi ve takibi hedefinden (Hedef 7) yola çıkan bir Ar-Ge prototipidir. Resmi bir kurum projesi değildir.

## Hemen deneyin

| | [Canlı tanıtım](https://astm-prototype.onrender.com) | [Docker](#kendi-bilgisayarınızda-çalıştırın) |
| :--- | :--- | :--- |
| **Kime uygun?** | Projeye hızlıca bakmak isteyenlere | Projeyi gerçekten kullanacaklara |
| **Kurulum** | Yok, bağlantıyı açın | Docker ve tek komut |
| **Veriler** | Günde iki kez yenilenir | İstediğiniz zaman yenilersiniz |
| **Hız** | Ücretsiz sunucu, uzun hesaplar dakikalar sürebilir | Bilgisayarınızın hızında |
| **Sonuçlarınız** | Sunucu uyuyunca silinir | Bilgisayarınızda kalır |

> [!NOTE]
> Tanıtım sitesi 15 dakika kullanılmazsa uyur. İlk açılış bir dakikayı geçebilir, sonrası normal hızdadır.

### Kendi bilgisayarınızda çalıştırın

1. [Docker Desktop](https://www.docker.com/products/docker-desktop/) kurun ve açın.
2. Terminale şu satırı yapıştırın:

   ```bash
   docker run --rm --pull always -p 127.0.0.1:8000:8000 -v astm-data:/app/data ghcr.io/sebnembasak/astm-prototype
   ```

3. Tarayıcıda [localhost:8000](http://localhost:8000) adresini açın.

Kodu indirmek, Python kurmak ya da parola belirlemek gerekmez. Güncel veriler ilk açılışta kendiliğinden gelir. Durdurmak için terminalde `Ctrl+C` kullanın.

## Neler yapabilirsiniz?

<table>
<tr>
<td width="50%"><img src="docs/images/encounter.jpg" alt="Küre üzerinde bir yakınlaşma"><br><b>Yakınlaşmayı izleyin</b><br>İki nesnenin birbirine yaklaşmasını küre üzerinde canlandırın. Mesafe, bağıl hız ve belirsizlik yanında yazar.</td>
<td width="50%"><img src="docs/images/conjunctions.jpg" alt="Yakınlaşma listesi"><br><b>Riskleri sıralayın</b><br>Bütün yakınlaşmaları çarpışma olasılığına göre görün, kaçınma manevrası hesaplayın, standart CDM dosyası indirin.</td>
</tr>
<tr>
<td><img src="docs/images/classification.jpg" alt="Görev ve yörünge dağılımı"><br><b>Kim, ne için orada?</b><br>Her uydunun görevini, ülkesini ve yörünge türünü görün. Kayıtta olmayanların görevini makine öğrenmesi tahmin eder.</td>
<td><img src="docs/images/maneuvers.jpg" alt="Tespit edilen manevralar"><br><b>Manevraları yakalayın</b><br>Hangi uydunun motorunu çalıştırdığını, yörünge kayıtlarındaki izlerden bulun.</td>
</tr>
<tr>
<td><img src="docs/images/stations.jpg" alt="Yer istasyonu planlama"><br><b>Yer istasyonu planlayın</b><br>Filonuza kaç istasyon yeteceğini ve yenisini nereye kurmanın en çok kazandıracağını hesaplayın.</td>
<td><img src="docs/images/maintenance.jpg" alt="Bakım zamanı önerisi"><br><b>Bakım zamanı seçin</b><br>Bir istasyonu kapatmanın en az temas kaybettireceği saatleri önümüzdeki yedi günde arayın.</td>
</tr>
</table>

Uygulamadaki her sayfada bir **Bu sayfa nasıl çalışır?** düğmesi vardır. Hesabın adımlarını, terimleri ve sınırlarını çizimlerle anlatır.

## Nasıl çalışıyor?

![CelesTrak ve GCAT verisi katalogda birleşir. Küre, çarpışma taraması, sınıflandırma, manevra tespiti ve istasyon planı bu katalogdan beslenir](docs/images/flow.tr.svg)

Küre hazır bir animasyon değildir. Dünya'nın açısı, gece sınırı ve bütün nesnelerin konumu ekrandaki saat için hesaplanır. Yüzeyde NASA görüntüleri kullanılır.

## Ne kadar doğru?

Hesaplar bağımsız yöntemlerle karşılaştırıldı:

| Hesap | Karşılaştırma | Sonuç |
| :--- | :--- | :--- |
| Küredeki konumlar (alçak yörünge) | SGP4 | En çok 45 m fark |
| Dünya'nın dönüşü | Astropy | En çok 60 m fark |
| Çarpışma olasılığı | Sayısal integral | En çok %5,4 fark |
| Yer istasyonu geçiş saatleri | Saniye saniye hesap | %95'i 3 saniyenin içinde |
| Manevra tespiti | Manevra yapamayan 2.299 enkaz | %0,9 yanlış alarm |
| Görev tahmini | Modelin hiç görmediği uydu aileleri | %44 doğru, basit tahmin %26 |

> [!IMPORTANT]
> En büyük hata hesaplarda değil, herkese açık yörünge verisindedir. Bu veri üretildiği anda bile yaklaşık 1 km sapabilir ve her gün eskir. ASTM bir ön eleme ve öğrenme aracıdır, gerçek uydu operasyonu kararlarında kullanılamaz.

Varsayımların ve ölçümlerin tamamı [Bilinen Sınırlamalar](KNOWN_LIMITATIONS.md) belgesindedir.

## Teknik bilgiler

Python, FastAPI, SQLite, SGP4, SciPy ve scikit-learn üzerine kuruludur. Arayüz, çerçeve kullanmayan JavaScript ve three.js ile yazılmıştır.

| Merak ettiğiniz | Nerede |
| :--- | :--- |
| Projenin tamamını anlatan rapor | [Teknik rapor (PDF)](dashboard/assets/ASTM_Teknik_Rapor.pdf) |
| Mimari ve proje yapısı | [Teknik belge, Mimari](docs/TEKNIK.md#mimari) |
| Yöntemler ve formüller | [Teknik belge, Yöntemler](docs/TEKNIK.md#yöntemler) |
| Verinin nereden geldiği | [Teknik belge, Veri](docs/TEKNIK.md#veri) |
| Kaynak koddan çalıştırma ve ayarlar | [Teknik belge, Geliştirme](docs/TEKNIK.md#geliştirme) |
| Kendi tanıtım sitenizi yayınlama | [Teknik belge, Render](docs/TEKNIK.md#tanıtım-sürümü-render) |
| API | Uygulama çalışırken [localhost:8000/docs](http://localhost:8000/docs) |
| Sürüm geçmişi | [RELEASE.md](RELEASE.md) |

## Kaynaklar

* Yörünge verisi: [CelesTrak](https://celestrak.org)
* Uydu görevleri ve ülkeleri: [GCAT](https://planet4589.org/space/gcat), Jonathan C. McDowell, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
* Dünya görüntüleri: NASA Blue Marble ve gece ışıkları görüntüleri
* Harita: [OpenStreetMap](https://www.openstreetmap.org/copyright) katkıcıları

## Lisans

Kod [Apache 2.0 Lisansı](LICENSE) ile paylaşılır. [NOTICE](NOTICE) dosyasını koruyarak kullanabilir, değiştirebilir ve dağıtabilirsiniz. Yukarıdaki veri ve görüntüler kendi lisanslarına bağlıdır.

<div align="center">
<br>

**[Şebnem Başak](https://www.linkedin.com/in/sebnembasak1)** tarafından geliştirildi

</div>
