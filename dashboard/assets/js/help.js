import { html } from './format.js';
import { helpArt } from './help_art.js';

const REPOSITORY_URL = 'https://github.com/sebnembasak/astm-prototype';
const LIMITATIONS_URL = `${REPOSITORY_URL}/blob/main/KNOWN_LIMITATIONS.md`;
const REPORT_URL = '/assets/ASTM_Teknik_Rapor.pdf';

// Measured against SGP4 and Astropy; KNOWN_LIMITATIONS.md describes how.
const TLE_ERROR = ['1 km', 'TLE verisinin kendi hatası, üretildiği anda bile bu kadar olabilir. En büyük hata kaynağı budur.'];
const SUN_ERROR = ['0,01°', 'Güneş\'in yönü bu kadar bile sapmıyor. 2026\'nın 73 farklı gününde Astropy ile karşılaştırıldı.'];
const PASS_ERROR = ['3 saniye', 'Geçiş başlangıç ve bitişlerinin %95\'i bu payın içinde. Saniye saniye yapılan hesapla karşılaştırıldı.'];

/**
 * Explanation of every page and of the globe: `caption` belongs to the drawing, `measured` lists [value, meaning]
 * pairs that were checked, and `limits` says what the page cannot know.
 */
const PAGES = {
    dashboard: {
        title: 'Durum',
        caption: 'Yörünge yükseklikleri bu çizimde de Dünya ile aynı ölçekte.',
        purpose: 'Katalogdaki nesnelerin hareketini ve son taramada bulunan yakınlaşmaları tek ekranda gösterir. Bir yakınlaşma seçtiğinizde kamera buluşma noktasına gider ve iki nesneyi en yakın geçişe kadar izler.',
        method: [
            'Tarayıcınız her nesnenin konumunu TLE verisinden SGP4 modeliyle hesaplar. TLE\'ler zaten bu model için üretilir.',
            'Hesap üç dakikalık adımlarla yapılır. Aradaki konumlar hem yer hem hız bilgisi kullanılarak doldurulur.',
            'TLE\'si 3 günden eski olan nesneler hiç çizilmez.',
            'Bir noktanın üstüne gelince adı ve yüksekliği görünür, tıklayınca yörüngesi çizilir. Beyaz noktalar uydu, mavi noktalar enkaz ve roket gövdesidir.',
            'Zaman çizgisinde olasılığı en yüksek 500 yakınlaşma bulunur. Yukarıdaki noktalar daha olası çarpışmalardır.',
        ],
        terms: [
            ['Öncelikli', 'Çarpışma olasılığı on binde bir (10⁻⁴) ve üstü. Operatörler kaçınma manevrasını genelde bu sınırda değerlendirir.'],
            ['İzleniyor', 'Çarpışma olasılığı on milyonda bir ile on binde bir arasında.'],
            ['1 / 530', 'Aynı durum 530 kez yaşansa ortalama bir çarpışma beklenir.'],
            ['Konum belirsizliği (1σ)', 'Mesafe tahmininin tipik hatası. Mesafeden büyükse nesneler çok daha yakından ya da uzaktan geçebilir.'],
            ['LEO, MEO, GEO, HEO', 'Sırasıyla alçak (2.000 km altı), orta, yer eşzamanlı ve yüksek eliptik yörünge.'],
        ],
        measured: [
            ['100 metre', 'Alçak yörüngedeki nesnelerin hesaplama sapması yaklaşık bu kadar. Ayrıntısı küre kartında.'],
            TLE_ERROR,
        ],
        limits: [
            'Noktalar görülebilsin diye büyütülmüştür. Gerçek boyutlarıyla hiçbiri görünmezdi.',
            'Olasılıklar varsayılan konum hatalarıyla hesaplanır. Yakınlaşmaları sıralamaya yarar, operasyon kararı için yeterli değildir.',
        ],
    },
    globe: {
        title: 'Küre nasıl çalışır?',
        caption: 'Kuzey kutbunun üstünden bakış. Uydu Dünya\'nın gölgesine girince soluklaşır, kürede de öyle.',
        purpose: 'Bu Dünya hazır bir model ya da video değil. Her karesi, ekrandaki saate göre yeniden hesaplanıp çiziliyor.',
        method: [
            'Şekil: Dünya tam yuvarlak değildir, kutuplardan yaklaşık 21 km basıktır. Küre bu gerçek biçimle çizilir.',
            'Yüzey: Gündüz tarafında NASA\'nın Blue Marble görüntüsü, gece tarafında yine NASA\'nın şehir ışıkları görüntüsü vardır.',
            'Dönüş: Dünya\'nın o andaki açısı yıldız zamanından hesaplanır. Uydular bu yüzden doğru ülkelerin üstünde görünür.',
            'Gece ve gündüz: Güneş\'in o anki yönü hesaplanır. İki görüntü alacakaranlık kuşağında birbirine karışır.',
            'Uydular: Tarayıcınız her nesnenin yerini SGP4 ile üç dakikalık adımlarla hesaplar. Aradaki hareketi ekran kartı konum ve hız bilgisinden tamamlar.',
            'Gölge: Güneş ile arasına Dünya giren nesneler soluklaşır. Gerçekte de o sırada Güneş ışığı almazlar.',
        ],
        terms: [
            ['WGS84', 'Dünya\'nın basık biçimini tanımlayan standart. GPS de bunu kullanır.'],
            ['Yıldız zamanı', 'Dünya\'nın yıldızlara göre dönüş açısı. Bir tam dönüş 23 saat 56 dakika sürer.'],
            ['SGP4', 'TLE verisinden uydu konumu hesaplayan standart model.'],
            ['Alacakaranlık', 'Güneş\'in ufka yakın olduğu kuşak. Gece ile gündüz burada yumuşakça birleşir.'],
        ],
        measured: [
            ['45 metre', 'Alçak yörüngede ara konumların SGP4\'ten en büyük sapması. 15.251 nesnede iki saat boyunca ölçüldü.'],
            ['60 metre', 'Dünya\'nın dönüşünde Astropy ile en büyük fark. 2026\'nın 73 farklı gününde ölçüldü.'],
            SUN_ERROR,
            TLE_ERROR,
        ],
        limits: [
            'Noktalar görülebilsin diye büyütülmüştür. Gerçek boyutlarıyla hiçbiri görünmezdi.',
            'Yüzey görüntüleri sabittir. Bulutlar ve mevsimler canlı değildir.',
            'Hava tabakasının parıltısı görsel bir efekttir, ölçüme dayanmaz.',
        ],
    },
    conjunctions: {
        title: 'Yakınlaşmalar',
        caption: 'İki nesnenin yeri tam olarak bilinmez. Risk, olası yerlerin ne kadar örtüştüğüne bağlıdır.',
        purpose: 'İki saatlik tarama penceresinde birbirine yaklaşan nesne çiftlerini çarpışma olasılığına göre sıralar. Her satırdan geçişi kürede izleyebilir, kaçınma manevrası hesaplayabilir ya da uyarıyı CDM dosyası olarak indirebilirsiniz.',
        method: [
            'TLE\'si en fazla 3 günlük olan bütün nesneler iki saat boyunca birbirine karşı taranır.',
            'Her çift, birbirine en çok yaklaştığı anla bir kez listelenir.',
            'İki nesnenin konum hataları, bağıl hıza dik düzlemde birleştirilir. Çarpışma olasılığı bu düzlemde Chan yöntemiyle bulunur.',
            'Çok yavaş yaklaşan çiftler ayrı sekmelerdedir. Bunlar çoğunlukla bilerek birlikte uçan uydulardır.',
        ],
        terms: [
            ['Çarpışma olasılığı', '1 / 530, aynı durum 530 kez yaşansa ortalama bir çarpışma beklendiği anlamına gelir. On binde bir (10⁻⁴) ve üstü öncelikli sayılır.'],
            ['En yakın geçiş', 'İki nesnenin birbirine en çok yaklaştığı an. İngilizce kısaltması TCA, saatler UTC.'],
            ['Mesafe', 'En yakın geçiş anında iki nesne arasındaki tahmini uzaklık.'],
            ['CDM', 'Yakınlaşma uyarılarının kurumlar arasında paylaşıldığı standart dosya (CCSDS 508.0-B-1).'],
            ['Kenetlenme', 'Mesafesi 5 km\'den, bağıl hızı 100 m/s\'den az olan çiftler. Kenetli modüller ve buluşmalar buraya girer.'],
            ['Formasyon', 'Mesafesi 5 ile 15 km arasında, bağıl hızı 100 m/s\'den az olan çiftler. Aynı yörüngede birlikte uçarlar.'],
        ],
        measured: [
            ['%6\'dan az', 'Olasılık formülünün sayısal integralden en büyük farkı. Rastgele üretilen 1.341 yakınlaşmada ölçüldü.'],
            TLE_ERROR,
        ],
        limits: [
            'TLE hatası her gün büyür. Ayrıca her çiftin toplam yarıçapı 20 metre varsayılır, çünkü TLE boyut bilgisi taşımaz.',
            'Uzay istasyonu modülleri arasında birkaç kilometre varmış gibi görünebilir. Modüller gerçekte ayrılmamıştır, TLE\'leri farklı zamanlarda yayımlanmıştır.',
            'İndirilen CDM bir TLE tahminidir. Operatörlerin yayımladığı resmi CDM\'nin yerini tutmaz.',
        ],
    },
    satellites: {
        title: 'Katalog',
        caption: 'Uydu, Dünya\'ya yaklaştıkça hızlanır. Buradaki hareket Kepler denkleminden hesaplanıyor.',
        purpose: 'Sistemdeki bütün nesneleri yörüngeleriyle listeler. Bir satır seçtiğinizde nesnenin bir turluk yörüngesi kürede çizilir. Oradan haritaya ya da yakınlaşmalarına geçebilirsiniz.',
        method: [
            'Yörünge verileri CelesTrak\'ın herkese açık listelerinden CSV olarak indirilir ve NORAD numarasına göre birleştirilir.',
            'Yükseklik, eğim ve tur süresi doğrudan TLE\'deki yörünge elemanlarından hesaplanır.',
            'Yeni bir TLE geldiğinde eskisi silinmez, arşive taşınır. Manevralar sayfası bu arşivi kullanır.',
        ],
        terms: [
            ['NORAD numarası', 'Her uzay nesnesine verilen benzersiz numara. Aynı adı taşıyan nesneler olabildiği için kimlik olarak bu kullanılır. Temmuz 2026\'dan beri yeni nesneler altı haneli numara alıyor.'],
            ['TLE', 'Bir nesnenin yörüngesini iki satırda anlatan standart veri. Açılımı Two-Line Element set.'],
            ['İrtifa', 'Yörüngenin en alçak ve en yüksek noktası. Ekvator yarıçapına göre ölçülür.'],
            ['Eğim', 'Yörünge düzleminin ekvatorla yaptığı açı.'],
            ['Kaynak', 'Nesnenin indirildiği CelesTrak listesi.'],
        ],
        measured: [
            ['Ölçekli', 'Küredeki yörünge ile Dünya aynı ölçekte çizilir. Dünya WGS84 elipsoididir.'],
            TLE_ERROR,
        ],
        limits: [
            'Katalog çoğunlukla çalışan uydulardan oluşur. İzlenen enkazın küçük bir bölümünü içerir.',
            'TLE\'si 3 günden eski nesneler bugünkü yerlerinde değil, TLE\'nin ait olduğu andaki yerlerinde gösterilir.',
        ],
    },
    'map-view': {
        title: 'Harita',
        caption: 'Bir turluk yer izi ve şu anda gece olan bölge. Dünya döndüğü için iz başladığı yerde bitmez.',
        purpose: 'Seçtiğiniz uyduların yeryüzündeki izini düz harita üzerinde çizer. Birden fazla uydu ekleyip yollarını karşılaştırabilirsiniz.',
        method: [
            'Çizgi, uydunun şu andan başlayarak bir tur boyunca üzerinden geçeceği yoldur. SGP4 ile hesaplanır.',
            'İşaret uydunun o anki yerini gösterir ve saniyede bir yenilenir.',
            'Koyu bölgede şu an gecedir. Sınırı, Güneş\'in tam ufukta olduğu noktalardan geçer.',
        ],
        terms: [
            ['Yer izi', 'Uydunun tam altında kalan noktaların yeryüzünde çizdiği yol.'],
            ['Eğim', 'Yörünge düzleminin ekvatorla yaptığı açı. Uydu kabaca bu enlemden daha kuzeye ya da güneye çıkmaz.'],
            ['Jeostasyoner', 'Dünya ile aynı hızda dönen uydu. Haritada neredeyse yerinde durur.'],
        ],
        measured: [
            SUN_ERROR,
            ['WGS84', 'Enlem ve boylamlar Dünya\'nın basıklığını hesaba katar. Dönüşümü Astropy yapar.'],
            TLE_ERROR,
        ],
        limits: [
            'Mercator haritasında kutuplara yaklaştıkça ölçek büyür. Yörüngeler bu yüzden orada daha dik görünür.',
            'TLE eskidikçe hata büyür. 3 günden eski TLE\'lerde uydunun yörünge üzerindeki yerine güvenmeyin. Listede bunun için uyarı çıkar.',
        ],
    },
    'ssa-panel': {
        title: 'Sınıflandırma',
        caption: 'Model, yörüngeye bakan çok sayıda karar ağacının oyunu toplar. Çizimde üç tanesi var.',
        purpose: 'Katalogdaki her nesnenin yörünge türünü ve görevini belirler, alışılmadık yörüngeleri işaretler.',
        method: [
            'Görev ve ülke önce Jonathan McDowell\'ın uydu kaydı GCAT\'te aranır. Bulunamazsa Starlink gibi aynı adı taşıyan uydu ailesine bakılır.',
            'Geriye kalan uydular için tahmini model yapar. Model bir Random Forest\'tır ve yaklaşık 19.000 kayıtlı uyduyla eğitilir.',
            'Yörünge türü tahmin edilmez, yüksekliğe ve tur süresine bakan sabit kurallarla bulunur.',
        ],
        terms: [
            ['Model güveni', 'Modelin kendi tahminine verdiği olasılık. Yalnızca model tahminlerinde görünür.'],
            ['Sıra dışı yörünge', 'Yörüngesi katalogdan en çok ayrışan %3\'lük bölüm. Arıza ya da tehdit anlamına gelmez.'],
            ['Sönümlenme riski', 'İrtifası 350 km\'nin altında ve sürtünme katsayısı yüksek olan nesneler yüksek riskli sayılır.'],
            ['VLEO ve LEO', 'Ortalama irtifası 450 km ve 2.000 km\'nin altındaki yörüngeler.'],
            ['MEO ve GEO', 'MEO, LEO ile GEO arasında kalır. GEO uyduları bir turu yaklaşık bir günde tamamlar.'],
            ['HEO', 'Dış merkezliği 0,25 ve üstünde olan, belirgin biçimde basık yörüngeler.'],
        ],
        measured: [
            ['%44', 'Eğitimde hiç görülmemiş uydu ailelerinde doğru tahmin oranı.'],
            ['%26', 'Hepsine en yaygın görevi söyleyen basit bir tahminin aynı sınavdaki oranı.'],
        ],
        limits: [
            'Yörünge tek başına görevi belirlemez. Aynı yörüngede çok farklı işler yapan uydular bulunur.',
            'Sönümlenme riski basit bir kuraldır, atmosfer modeli kullanmaz.',
            'Roket gövdesi, enkaz ve kimliği belirsiz nesnelere görev atanmaz.',
        ],
    },
    'maneuver-detection': {
        title: 'Manevralar',
        caption: 'Doğal alçalma hesaplanıp çıkarılır. Geriye kalan fark uydunun kendi yaptığıdır.',
        purpose: 'Arşivdeki TLE\'leri karşılaştırarak uyduların geçmişte yaptığı yörünge değişikliklerini bulur.',
        method: [
            'Aynı uydunun art arda gelen iki TLE\'si karşılaştırılır.',
            'Atmosfer sürtünmesinin, Güneş\'in ve Ay\'ın etkisi SGP4 ile hesaplanıp çıkarılır.',
            'Kalan değişim eşiği aşarsa manevra sayılır. Eşik, manevra yapamayan roket gövdeleri ve enkaz üzerinde ölçülmüştür.',
            'Kenetli nesneler aynı TLE\'yi paylaşır, bu yüzden tek olay olarak gösterilir. Enkaz ve roket gövdeleri listeye alınmaz.',
        ],
        terms: [
            ['Δa', 'Yörünge yüksekliğindeki (yarı büyük eksen) değişim.'],
            ['Δi', 'Yörünge eğimindeki değişim.'],
            ['Δe', 'Dış merkezlikteki değişim. Yörüngenin ne kadar basıklaştığını gösterir.'],
            ['ΔV', 'Manevra için gereken tahmini hız değişimi.'],
            ['Güven', 'Değişimin eşiği kaç kat aştığını gösterir. Üç kat ve üstü %100 sayılır. Bir olasılık değildir.'],
        ],
        measured: [
            ['0,06 m/s', 'Fark edilebilen en küçük yükseklik manevrası. TLE\'ler arasında bir haftadan fazla varsa bu sınır büyür.'],
            ['0,5 m/s', 'Fark edilebilen en küçük eğim manevrası.'],
            ['%0,9', 'Yanlış alarm oranı. Manevra yapamayan 2.299 enkaz parçasının 21\'i eşiği aştı (Aralık 2026).'],
        ],
        limits: [
            'İki TLE arasında birkaç ateşleme yapıldıysa hepsi tek olay olarak görünür.',
            'Aralarında 14 günden fazla olan TLE\'ler karşılaştırılmaz.',
            'Yanlış alarm oranı ölçüldü, gözden kaçan manevraların oranı bilinmiyor.',
        ],
    },
    'ground-scheduling': {
        title: 'İstasyonlar',
        caption: '525 km yükseklikteki bir uydunun geçişi. Çizim ölçeklidir, görüş sınırı ufkun 10 derece üstüdür.',
        purpose: 'Uydu filonuz için kaç yer istasyonu gerektiğini hesaplar. Temas ihtiyacının ne kadarının karşılandığını ve yeni istasyonu nereye kurmanın en çok kazandıracağını gösterir.',
        method: [
            'Katalogdan, 525 km yükseklikteki Güneş eşzamanlı yörüngeye en yakın gerçek uydular seçilir.',
            'Bu uyduların istasyonların üzerinden geçişleri hesaplanır.',
            'Bir istasyon aynı anda tek uyduyla, bir uydu da tek istasyonla konuşabilir. Bu kurallarla mümkün olan en uzun toplam temas bulunur.',
            'Yeni istasyonlar tek tek eklenir. Her adımda en çok temas kazandıran aday seçilir.',
        ],
        terms: [
            ['Geçiş', 'Uydunun ufkun 10 derece üstüne çıktığı andan tekrar altına indiği ana kadar geçen süre.'],
            ['Uyduyu gören istasyon yok', 'İhtiyacın, uydu hiçbir istasyonun görüşünde olmadığı için karşılanamayan bölümü.'],
            ['İstasyonlar meşgul', 'İhtiyacın, istasyonlar o sırada başka uyduyla konuştuğu için karşılanamayan bölümü.'],
            ['Adaylar yetmiyor', 'Sıradaki en iyi 10 aday eklense bile açık yarıya inmiyor.'],
        ],
        measured: [
            ['En iyi çözüm', 'Toplam temas yaklaşık bir çizelgeden değil, maksimum akış yönteminden gelir. Aynı kurallarla daha iyisi bulunamaz.'],
            PASS_ERROR,
        ],
        limits: [
            'Uydu başına günde 30 dakika temas bir varsayımdır. Formdan değiştirebilirsiniz.',
            'Antenin bir uydudan diğerine dönme süresi sıfır sayılır. Gerçek bir çizelge bu sonucun biraz altında kalır.',
        ],
    },
    'maintenance-analysis': {
        title: 'Bakım',
        caption: 'Sarı kutular uydu geçişleri. Bakım, geçişlerin en az olduğu aralığa yerleşir.',
        purpose: 'Bir yer istasyonunun bakımı için en az uydu teması kaybettiren zamanı bulur ve kaçınılması gereken saatleri gösterir.',
        method: [
            'Önümüzdeki 7 gün, 30 dakikalık adımlarla taranır.',
            'Her olası bakım aralığında kaybedilecek geçişler toplanır.',
            'Aralıklar, kaybedilen süre ile uydunun ağırlığının çarpımına göre sıralanır. Ömrü az kalan uyduların teması daha değerlidir.',
            'Uydunun kalan ömrü, yüksekliğinden ve sürtünme katsayısının arşivdeki gidişinden tahmin edilir.',
        ],
        terms: [
            ['Ağırlıklı dakika', 'Kaybedilen temas süresinin uydu ağırlığıyla çarpımı. Düşük olan daha iyidir.'],
            ['Ağırlık', 'Tahmini ömür 180 günden azsa 3, bir yıldan azsa 2, daha uzunsa 1.'],
            ['B*', 'TLE\'deki atmosfer sürtünmesi katsayısı.'],
        ],
        measured: [
            PASS_ERROR,
            TLE_ERROR,
        ],
        limits: [
            'TLE\'ler günlerce eskiyse geçiş saatleri kayar. Bakımı planlamadan önce TLE\'leri güncelleyin.',
            'Bir dakikadan kısa geçişler gözden kaçabilir.',
            'Ömür tahmini Güneş etkinliğini hesaba katmaz. Kesin bir tarih değil, kabaca bir büyüklüktür.',
            'Öneriler birbiriyle çakışmaz. Uzun bakımlarda bu yüzden üçten az öneri çıkabilir.',
        ],
    },
};

/** Collapsible card; opening one closes the others. */
const card = (title, content, isOpen = false) => html`
    <details class="help-card" name="help" ${isOpen ? html`open` : ''}><summary>${title}</summary><div>${content}</div></details>`;

const steps = items => html`<ol class="help-steps">${items.map(item => html`<li>${item}</li>`)}</ol>`;
const definitions = terms => html`<dl>${terms.map(([term, meaning]) => html`<dt>${term}</dt><dd>${meaning}</dd>`)}</dl>`;
const measurements = items => html`<dl class="help-measured">${items.map(([value, meaning]) => html`<div><dt>${value}</dt><dd>${meaning}</dd></div>`)}</dl>`;

function showHelp(title, content) {
    document.getElementById('help-title').textContent = title;
    document.getElementById('help-body').innerHTML = content;
    bootstrap.Modal.getOrCreateInstance(document.getElementById('helpModal')).show();
}

/** Explains what the public demo leaves out and how to run the full version. */
export function openDemoNote() {
    showHelp('Tanıtım sürümü', html`
        <p class="help-purpose">Bu site projeyi hızlıca göstermek için ücretsiz bir sunucuda çalışır. Veriler gerçektir ve günde iki kez yenilenir.</p>
        <table class="table table-space demo-comparison">
            <thead><tr><th></th><th>Bu site</th><th>Docker ile kendi bilgisayarınız</th></tr></thead>
            <tbody>
                <tr><th>Kurulum</th><td>Yok</td><td>Docker ve tek komut</td></tr>
                <tr><th>TLE güncelleme</th><td>Günde iki kez, kendiliğinden</td><td>İstediğiniz zaman</td></tr>
                <tr><th>Model eğitimi</th><td>Hazır gelir</td><td>Düğmeyle yeniden yapılır</td></tr>
                <tr><th>Yer istasyonu eklemek</th><td>Kapalı</td><td>Açık</td></tr>
                <tr><th>Sonuçlarınız</th><td>Sunucu uyuyunca silinir</td><td>Bilgisayarınızda kalır</td></tr>
                <tr><th>Hız</th><td>Uzun taramalar dakikalar sürebilir</td><td>Bilgisayarınızın hızında</td></tr>
            </tbody>
        </table>
        <p>Projeyi düzenli kullanacaksanız Docker sürümünü öneririm.
            <a href="${REPOSITORY_URL}#kendi-bilgisayarınızda-çalıştırın" target="_blank" rel="noopener">Kurulum adımları</a></p>`);
}

/** Opens the explanation of a page. */
export function openHelp(sectionId) {
    const { title, caption, purpose, method, terms, measured, limits } = PAGES[sectionId];
    showHelp(title, html`
        <p class="help-purpose">${purpose}</p>
        <figure class="help-art"><div>${helpArt(sectionId)}</div><figcaption>${caption}</figcaption></figure>
        ${card('Nasıl hesaplanıyor?', steps(method), true)}
        ${card('Ne kadar doğru?', html`${measurements(measured)}
            <h3>Bilmeniz gerekenler</h3>
            <ul>${limits.map(item => html`<li>${item}</li>`)}</ul>
            <p><a href="${LIMITATIONS_URL}" target="_blank" rel="noopener">Bütün sınırlamalar ve ölçümler</a></p>`)}
        ${card('Terimler', definitions(terms))}
        <p class="help-report"><a href="${REPORT_URL}" target="_blank" rel="noopener">Bütün projeyi anlatan teknik rapor (PDF)</a></p>`);
}
