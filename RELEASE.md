# Sürüm Geçmişi

Her sürümde nelerin değiştiğinin kısa özeti. Güncel yöntemler [teknik belgede](docs/TEKNIK.md), sınırlar [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) dosyasındadır.

## Sıradaki sürüm (Aralık 2026)

**Yenilikler**

* Bütün katalogu canlı gösteren üç boyutlu küre ve baştan tasarlanan arayüz.
* Her sayfada hesabı çizimlerle anlatan yardım kartları.
* Yakınlaşmalar için çarpışma olasılığı ve standart CDM dosyası.
* Tek komutla Docker kurulumu, [canlı tanıtım sitesi](https://astm-prototype.onrender.com) ve günde iki kez yenilenen hazır veri dosyası.
* Altı haneli uydu numaraları. Veriler CelesTrak'tan artık CSV olarak iner.

**Daha doğru sonuçlar**

* Çarpışma taraması iki saatlik pencerenin tamamını kapsar, eski yörünge verisi olan nesneleri atlar.
* Kaçınma manevrası mesafeyle birlikte çarpışma olasılığını da düşürür.
* Manevra tespiti sürtünme, Güneş ve Ay etkisini ayırır. Enkaz ve roket gövdeleri listeye alınmaz.
* Uydu görevleri önce GCAT kaydından okunur, model yalnızca kayıtta olmayanları tahmin eder. Başarısı hiç görmediği uydu ailelerinde ölçülür.
* Yörünge türleri makine öğrenmesi yerine sabit fiziksel kurallarla belirlenir.
* İstasyon kapasitesi, karşılanamayan temas süresiyle ölçülür.

**Altyapı**

* Uzun hesaplar arka planda çalışır, veritabanı şeması kendiliğinden güncellenir.
* Sunucuya dışarıdan erişim API anahtarıyla korunur.
* Testler ve kod denetimi her push'ta çalışır.

## v2.0.0 (8 Temmuz 2026)

* **Bakım planı:** Bir istasyonu kapatmanın en az temas kaybettireceği saatler önümüzdeki yedi günde aranır.
* Uzun listeler sayfalara bölündü.
* Formasyon uçuşları çarpışma uyarılarından ayrıldı.
* Konya aday istasyonlara eklendi.

## v1.4.0 (21 Haziran 2026)

* **Yer istasyonu planlama:** Uydu geçişleri, istasyon kapasitesi ve önerilen yeni istasyonlar.

> **Düzeltme:** Bu sürümle yayımlanan "Kutup İstasyonu Darboğazı" bulgusu yanlıştı. Kayıp ölçüsü, istasyon eklendikçe artan geçişleri kayıp sayıyordu. Doğru ölçüyle ilk kutup istasyonu en büyük kazancı sağlar, sonuçlar [teknik belgededir](docs/TEKNIK.md#yer-istasyonları).

## v1.3.0 (19 Haziran 2026)

* **Manevra tespiti:** Uyduların geçmiş yörünge değişiklikleri arşivlenen verilerden bulunur.
* Çarpışma ve manevra hesapları için ilk otomatik testler.
* Haritadaki uydu izi süresi dolmadan yenilenir.

## v1.2.0 (4 Haziran 2026)

* Yörünge verisi birden çok CelesTrak listesinden alınır, aynı uydu iki kez kaydedilmez.
* Çarpışma uyarılarının geçmişi saklanır.
* Hız ve sürtünme katsayısı hesaplarındaki hatalar giderildi.

## v1.1.0 (21 Aralık 2025)

* **Sınıflandırma:** Uyduların görevini ve sıra dışı yörüngeleri bulan ilk makine öğrenmesi modeli.

> **Düzeltme:** İlk sürümlerde yayımlanan %90 dolayındaki model başarısı geçerli değildir. Aynı uydu ailesi hem eğitimde hem sınavda yer aldığı için sonuç olduğundan yüksek çıkıyordu.

## v1.0.0 (9 Aralık 2025)

* İlk sürüm: çarpışma taraması, kaçınma manevrası, uydu kataloğu ve canlı harita.
