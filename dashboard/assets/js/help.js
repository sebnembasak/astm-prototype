import { html } from './format.js';

const LIMITATIONS_URL = 'https://github.com/sebnembasak/astm-prototype/blob/main/KNOWN_LIMITATIONS.md';

/** Explanation of every page, always with the same four parts. */
const PAGES = {
    dashboard: {
        title: 'Durum',
        purpose: [
            'Katalogdaki nesnelerin Dünya çevresindeki hareketini ve son taramada bulunan yakınlaşmaları tek ekranda gösterir.',
            'Listeden ya da zaman çizgisinden bir yakınlaşma seçin: kamera buluşma noktasına gider, iki nesne en yakın geçişe kadar izlenir.',
        ],
        method: [
            'Konumlar, TLE verisinden SGP4 yörünge modeliyle sunucuda hesaplanır. Üç dakikada bir hesaplanan konumların arası, konum ve hız birlikte kullanılarak doldurulur; bu adım alçak yörüngede en fazla 40 metre kadar fark yaratır.',
            'Dünya WGS84 elipsoidi olarak çizilir. Dönüşü yıldız zamanından, gece ve gündüz sınırı Güneş\'in o anki konumundan hesaplanır.',
            'Yalnızca TLE\'si en fazla 3 günlük olan nesneler çizilir. Dünya\'nın gölgesindekiler daha soluk görünür.',
            'Zaman çizgisinde olasılığı en yüksek 500 yakınlaşma yer alır. Yukarıdaki nokta daha olası bir çarpışmayı gösterir.',
        ],
        terms: [
            ['Öncelikli', 'Tahmini çarpışma olasılığı 10⁻⁴ (on binde bir) ve üstü. Operatörler kaçınma manevrasını genelde bu sınırda değerlendirir.'],
            ['İzleniyor', 'Olasılığı 10⁻⁷ ile 10⁻⁴ arasında olan yakınlaşma.'],
            ['1 / 530', 'Aynı koşullar 530 kez tekrarlansa ortalama bir çarpışma beklenir.'],
            ['Konum belirsizliği (1σ)', 'Mesafe tahmininin tipik hatası. Mesafeden büyükse gerçek geçiş çok daha yakın ya da uzak olabilir.'],
            ['LEO, MEO, GEO, HEO', 'Alçak (2.000 km altı), orta, yer eşzamanlı ve yüksek eliptik yörünge.'],
        ],
        limits: [
            'Noktaların boyutu gerçek ölçekte değildir; gerçek ölçekte hiçbiri görünmezdi.',
            'TLE\'ler hata bilgisi taşımaz. Olasılıklar varsayılan konum hatasıyla hesaplanır; sıralama içindir, operasyon kararı için yeterli değildir.',
            'Yüzey görüntüsü sabittir; bulutlar ve mevsim canlı değildir.',
        ],
    },
    conjunctions: {
        title: 'Yakınlaşmalar',
        purpose: [
            'Önümüzdeki iki saatte birbirine yaklaşacak nesne çiftlerini çarpışma olasılığına göre sıralar.',
            'Her satırdan yakınlaşmayı kürede izleyebilir, kaçınma manevrası hesaplayabilir ve uyarıyı CDM dosyası olarak indirebilirsiniz.',
        ],
        method: [
            'TLE\'si en fazla 3 günlük nesneler iki saat boyunca birbirine karşı taranır. Her çift, en yakın olduğu anla bir kez listelenir.',
            'Çarpışma olasılığı, iki nesnenin varsayılan konum hataları bağıl hıza dik düzleme yansıtılarak hesaplanır (Chan yöntemi).',
            'Çok yavaş yaklaşan çiftler ayrı sekmelerdedir, çünkü bunlar çoğunlukla bilerek birlikte uçan uydulardır.',
        ],
        terms: [
            ['Çarpışma olasılığı', '1 / 530 yazıyorsa aynı koşullar 530 kez tekrarlandığında ortalama bir çarpışma beklenir. 10⁻⁴ (on binde bir) ve üstü "öncelikli" sayılır.'],
            ['En yakın geçiş', 'İki nesnenin birbirine en çok yaklaştığı an, UTC. İngilizce kısaltması TCA.'],
            ['Mesafe', 'En yakın geçiş anında iki nesne arasındaki tahmini uzaklık.'],
            ['CDM', 'Yakınlaşma uyarılarının kurumlar arasında paylaşıldığı standart dosya (CCSDS 508.0-B-1).'],
            ['Kenetlenme', 'Mesafe 5 km\'den, bağıl hız 100 m/s\'den az: kenetli modüller ve randevular.'],
            ['Formasyon', 'Mesafe 5–15 km, bağıl hız 100 m/s\'den az: aynı yörüngede birlikte uçan uydular.'],
        ],
        limits: [
            'TLE konum hatası bir kilometreyi bulabilir ve her gün büyür. Toplam yarıçap her çift için 20 m varsayılır.',
            'Uzay istasyonu modülleri arasında birkaç kilometre varmış gibi görünebilir. Bu gerçek bir ayrılma değil, modül TLE\'lerinin farklı zamanlarda yayımlanmasının sonucudur.',
            'İndirilen CDM bir TLE tahminidir, operatörlerin yayımladığı resmi CDM\'nin yerini tutmaz.',
        ],
    },
    satellites: {
        title: 'Katalog',
        purpose: [
            'Sistemdeki bütün nesneleri yörüngeleriyle listeler. Ada ya da NORAD numarasına göre aranabilir.',
            'Bir satır seçildiğinde nesnenin bir turluk yörüngesi kürede çizilir. Oradan haritaya ya da nesnenin yakınlaşmalarına geçebilirsiniz.',
        ],
        method: [
            'Yörünge verileri CelesTrak\'ın herkese açık TLE gruplarından indirilir ve NORAD numarasına göre birleştirilir.',
            'Yeni bir TLE geldiğinde eskisi silinmez, arşive taşınır. Manevra tespiti bu arşivi kullanır.',
        ],
        terms: [
            ['NORAD ID', 'Her uzay nesnesine verilen benzersiz numara. Aynı adı taşıyan birden fazla nesne olabilir, bu yüzden kimlik numaradır.'],
            ['TLE', 'Bir nesnenin yörüngesini iki satırda anlatan standart veri (Two-Line Element set).'],
            ['İrtifa', 'Yörüngenin en alçak ve en yüksek noktası, km. Ekvator yarıçapına göre ölçülür.'],
            ['Eğim', 'Yörünge düzleminin ekvatorla yaptığı açı.'],
            ['Kaynak', 'Nesnenin indirildiği CelesTrak grubu.'],
        ],
        limits: [
            'Katalog ağırlıkla aktif uydulardan oluşur; izlenen enkazın küçük bir bölümünü içerir.',
            'TLE\'si 3 günden eski nesneler bugünkü yerlerinde değil, TLE\'nin ölçüldüğü andaki yerlerinde gösterilir.',
            'Veri, son güncelleme anına aittir. Güncel sonuç için önce "TLE güncelle" düğmesini kullanın.',
        ],
    },
    'map-view': {
        title: 'Harita',
        purpose: ['Seçtiğiniz uyduların yeryüzündeki izini düz harita üzerinde çizer. Birden fazla uydu farklı renklerle karşılaştırılabilir.'],
        method: [
            'Çizgi, uydunun şu andan başlayarak bir tur boyunca izleyeceği yoldur ve SGP4 ile hesaplanır. İşaret saniyede bir ilerler.',
            'Koyu bölge o anda gece olan yerlerdir. Sınırı, Güneş\'in tam ufukta göründüğü noktalardan geçer.',
            'Konumlar Dünya\'nın basıklığını hesaba katan WGS84 enlem ve boylamıdır.',
        ],
        terms: [
            ['Yer izi', 'Uydunun tam altında kalan noktaların yeryüzünde çizdiği yol.'],
            ['Eğim', 'Yörünge düzleminin ekvatorla yaptığı açı. Uydu kabaca bu enlemden daha kuzeye ve güneye çıkmaz.'],
            ['Jeostasyoner', 'Dünya ile aynı hızda dönen uydu; haritada neredeyse sabit durur.'],
        ],
        limits: [
            'Harita Mercator izdüşümü kullanır. Kutuplara yaklaştıkça ölçek büyür, bu yüzden yörüngeler orada daha dik görünür.',
            'TLE eskidikçe konum hatası büyür. 3 günden eski TLE\'lerde uydunun yörünge üzerindeki yeri güvenilir değildir; bu durum listede belirtilir.',
        ],
    },
    'ssa-panel': {
        title: 'Sınıflandırma',
        purpose: ['Katalogdaki her nesnenin yörünge türünü, görevini ve olağan dışı bir yörüngede olup olmadığını belirler.'],
        method: [
            'Görev önce UCS uydu kaydına, sonra aynı adı taşıyan uydu ailesine (örneğin Starlink) bakılarak bulunur. Model yalnızca geriye kalan uydular için tahmin yapar.',
            'Model bir Random Forest\'tır: çok sayıda karar ağacı uydunun yörüngesine bakarak oy verir. Yaklaşık 7.500 kayıtlı uyduyla eğitilir.',
            'Yörünge rejimi öğrenilmez, sabit fiziksel kurallarla hesaplanır.',
        ],
        terms: [
            ['Güven', 'Modelin kendi tahminine verdiği olasılık. Yalnızca model tahminlerinde görünür.'],
            ['Sıra dışı yörünge', 'Yörüngesi katalogdan en çok ayrışan %3\'lük bölüm. Arıza ya da tehdit anlamına gelmez.'],
            ['Sönümlenme riski', 'İrtifa 350 km\'nin altında ve sürtünme katsayısı yüksekse "yüksek" olarak işaretlenir.'],
            ['Yörünge rejimleri', 'VLEO 450 km altı, LEO 2.000 km altı, MEO LEO ile GEO arası, GEO bir günlük periyot, HEO dış merkezliği 0,25 ve üstü.'],
        ],
        limits: [
            'Yörünge tek başına görevi belirlemez. Eğitimde hiç görülmemiş uydu ailelerinde doğruluk yaklaşık %52\'dir.',
            'Sönümlenme riski basit bir kuraldır, atmosfer modeli kullanmaz.',
            'Roket gövdesi, enkaz ve kimliği belirsiz nesnelere görev atanmaz.',
        ],
    },
    'maneuver-detection': {
        title: 'Manevralar',
        purpose: ['Uyduların geçmişte yaptığı yörünge değişikliklerini, arşivdeki TLE\'leri karşılaştırarak bulur.'],
        method: [
            'Aynı uydunun art arda gelen iki TLE\'si karşılaştırılır.',
            'Atmosfer sürtünmesi ile Güneş ve Ay\'ın etkisi SGP4 ile hesaplanıp çıkarılır. Geriye doğal kuvvetlerin açıklamadığı değişim kalır.',
            'Bu değişim eşiği aşarsa manevra sayılır. Eşik, manevra yapamayan roket gövdeleri ve enkaz üzerinde ölçülmüştür.',
        ],
        terms: [
            ['Δa', 'Yörünge yüksekliğindeki (yarı büyük eksen) değişim, km.'],
            ['Δi', 'Yörünge eğimindeki değişim, derece.'],
            ['Δe', 'Dış merkezlikteki değişim; yörüngenin ne kadar basıklaştığını gösterir.'],
            ['ΔV', 'Manevra için gereken tahmini hız değişimi, m/s.'],
            ['Güven', 'Değişimin eşiğin kaç katı olduğu; üç kat ve üstü %100. Bir olasılık değildir.'],
        ],
        limits: [
            'İki TLE arasında birkaç ateşleme yapıldıysa tek olay olarak görünür.',
            'Manevra yapamayan roket gövdesi ve enkaz (adında R/B ya da DEB geçenler) listedeyse yanlış alarmdır.',
            'Güneş yelkeni gibi sürekli itki alan uydular da listeye girebilir.',
            'Eşikler aynı veriyle ayarlandığı için bağımsız bir doğruluk oranı yoktur.',
        ],
    },
    'ground-scheduling': {
        title: 'İstasyonlar',
        purpose: [
            'Büyüyen bir uydu filosu için kaç yer istasyonu gerektiğini hesaplar.',
            'Uyduların günlük temas ihtiyacının ne kadarının karşılandığını ve açığı yarıya indirmek için hangi istasyonların ekleneceğini gösterir.',
        ],
        method: [
            'Katalogdan, 525 km yükseklikteki Güneş eşzamanlı yörüngeye en yakın gerçek uydular seçilir ve istasyonlardan geçişleri hesaplanır.',
            'Bir istasyon aynı anda tek uyduyla, bir uydu da tek istasyonla konuşur. Bu kurallarla sağlanabilecek en uzun toplam temas süresi bulunur.',
            'Ek istasyonlar, her adımda en çok temas süresi kazandıran aday seçilerek eklenir. Kutup istasyonları bu uyduları neredeyse her turda gördüğü için öne çıkar.',
        ],
        terms: [
            ['Geçiş', 'Uydunun istasyonun ufkunda göründüğü (AOS) andan kaybolduğu (LOS) ana kadar geçen süre.'],
            ['Görüş yok', 'Karşılanamayan ihtiyacın, uyduyu gören istasyon olmadığı için oluşan bölümü.'],
            ['İstasyon dolu', 'İstasyonların o sırada başka uydularla meşgul olduğu bölüm.'],
            ['Havuz yetersiz', 'Adayların tamamı eklense bile hedefe ulaşılamıyor.'],
        ],
        limits: [
            'Uydu başına günde 30 dakika temas bir varsayımdır, formdan değiştirilebilir.',
            'Uydu değiştirme süresi sıfır sayılır. Sonuç, gerçek bir çizelgenin ulaşabileceği üst sınırdır.',
        ],
    },
    'maintenance-analysis': {
        title: 'Bakım',
        purpose: ['Bir yer istasyonunun bakımı için en az uydu teması kaybettiren zaman aralığını önerir ve kaçınılması gereken saatleri gösterir.'],
        method: [
            'Önümüzdeki 7 gün 30 dakikalık adımlarla taranır. Her olası bakım aralığı için kaybedilecek geçişler toplanır.',
            'Maliyet puanı, kaybedilen süre ile uydunun ağırlığının çarpımıdır. Ömrü kısa kalan uyduların teması daha değerlidir.',
            'Uydunun ömrü, yörünge yüksekliğinden ve sürtünme katsayısının arşivdeki gidişinden tahmin edilir. En az 3 eski kayıt yoksa güncel değer kullanılır.',
        ],
        terms: [
            ['Maliyet puanı', 'Kayıp temasın ağırlıklı toplamı; düşük olan daha iyidir.'],
            ['Ağırlık', 'Tahmini ömür 180 günden azsa 3, 180–365 gün ise 2, daha uzunsa 1.'],
            ['B*', 'TLE\'deki atmosfer sürtünmesi katsayısı.'],
        ],
        limits: [
            'Ömür tahmini Güneş etkinliğini hesaba katmaz; bir tarih değil, büyüklük mertebesidir.',
            'Öneriler birbiriyle çakışmaz; uzun bakımlarda üçten az olabilir.',
        ],
    },
};

const paragraphs = items => items.map(text => html`<p>${text}</p>`);
const definitions = terms => html`<dl>${terms.map(([term, meaning]) => html`<dt>${term}</dt><dd>${meaning}</dd>`)}</dl>`;

const card = (title, content, isOpen = false) => html`
    <details class="help-card" ${isOpen ? html`open` : ''}><summary>${title}</summary><div>${content}</div></details>`;

/** Opens the explanation of a page. */
export function openHelp(sectionId) {
    const { title, purpose, method, terms, limits } = PAGES[sectionId];
    document.getElementById('help-title').textContent = title;
    document.getElementById('help-body').innerHTML = html`
        ${card('Bu sayfa ne işe yarar?', paragraphs(purpose), true)}
        ${card('Nasıl çalışır?', paragraphs(method))}
        ${card('Terimler', definitions(terms))}
        ${card('Sonuçlar ne kadar güvenilir?', html`${paragraphs(limits)}
            <p><a href="${LIMITATIONS_URL}" target="_blank" rel="noopener">Bilinen sınırlamaların tamamı</a></p>`)}`;
    bootstrap.Modal.getOrCreateInstance(document.getElementById('helpModal')).show();
}
