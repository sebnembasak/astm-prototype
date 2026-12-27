import { apiJson } from '../api.js';
import { chartAxis, chartOptions } from '../charts.js';
import { countryName, formatNumber, formatUtcDateTime, html } from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown } from '../navigation.js';
import { onSearch, PAGE_LIMIT, percentBar, renderPagination, showError, showTableMessage } from '../ui.js';

const TABLE = 'ssa-results-body';
const REGIMES = {
    VLEO: { name: 'Çok alçak (VLEO)', color: '#e08e6d' },
    LEO: { name: 'Alçak (LEO)', color: '#7fb2d9' },
    MEO: { name: 'Orta (MEO)', color: '#ffc24d' },
    GEO: { name: 'Yer eşzamanlı (GEO)', color: '#c49bd6' },
    HEO: { name: 'Yüksek eliptik (HEO)', color: '#8fc79a' },
    OTHER: { name: 'Diğer', color: '#888888' },
};
/** Purposes of the payload registry, and object types for objects without a purpose. */
const PURPOSES = {
    'Communications': 'İletişim',
    'Earth Observation': 'Yer görüntüleme',
    'Technology': 'Teknoloji denemesi',
    'Navigation': 'Konum belirleme',
    'Signals Intelligence': 'Sinyal istihbaratı',
    'Meteorology': 'Meteoroloji',
    'Space Science': 'Uzay bilimi',
    'Earth Science': 'Yer bilimi',
    'Astronomy': 'Astronomi',
    'Early Warning': 'Füze erken uyarı',
    'Calibration': 'Kalibrasyon',
    'Geodesy': 'Yer ölçümü',
    'Spaceship': 'İnsanlı uçuş ve ikmal',
    'Other': 'Diğer',
    'ROCKET_BODY': 'Roket gövdesi',
    'DEBRIS': 'Enkaz',
    'UNIDENTIFIED': 'Kimliği belirsiz',
};
const SOURCES = { REGISTRY: 'GCAT kaydı', FAMILY: 'Uydu ailesi', MODEL: 'Model tahmini' };
const DECAY_RISKS = { 'YÜKSEK': 'Yüksek', 'ORTA': 'Orta', 'DÜŞÜK': 'Düşük' };
const FEATURES = {
    inclination_deg: 'Eğim', eccentricity: 'Dış merkezlik', period_min: 'Bir tur süresi',
    perigee_km: 'En alçak nokta', apogee_km: 'En yüksek nokta',
};
const NOT_FOUND = 404;

const $ = id => document.getElementById(id);
const purposeName = key => PURPOSES[key] ?? key;
const percent = share => `%${formatNumber(share * 100)}`;

const filters = { query: '', regime: '', purpose: '', anomaliesOnly: false };
let currentPage = 1;
let latestRequest = 0;
let purposes = {};
let chart = null;

async function loadResults(page = currentPage) {
    currentPage = page;
    const request = ++latestRequest;
    const params = new URLSearchParams({ limit: PAGE_LIMIT, page });
    if (filters.query) params.set('q', filters.query);
    if (filters.regime) params.set('regime', filters.regime);
    if (filters.purpose) params.set('purpose', filters.purpose);
    if (filters.anomaliesOnly) params.set('anomalies_only', 'true');
    try {
        const data = await apiJson(`/ssa/results?${params}`);
        if (request !== latestRequest) return;
        renderPagination('ssa-pagination', data.page, data.pages, data.total, loadResults);
        if (data.items.length) $(TABLE).innerHTML = html`${data.items.map(renderRow)}`;
        else showTableMessage(TABLE, 'Bu seçime uyan kayıt yok.');
    } catch (e) {
        if (request === latestRequest) showTableMessage(TABLE, 'Sınıflandırma sonuçları yüklenemedi', e);
    }
}

function renderRow(item) {
    return html`
        <tr>
            <td><b>${item.sat_name}</b> <small>${item.norad_id}</small></td>
            <td>${item.country ? countryName(item.country) : 'Bilinmiyor'}</td>
            <td>${REGIMES[item.regime].name}${item.is_anomaly ? html` <span class="unusual">sıra dışı</span>` : ''}</td>
            <td>${purposeName(item.category ?? item.category_source)}
                <small>${item.category ? SOURCES[item.category_source] : ''}</small></td>
            <td>${item.category_source === 'MODEL' ? percentBar(Math.round(item.confidence * 100), 'bg-info') : ''}</td>
            <td class="${item.decay_risk === 'YÜKSEK' ? 'priority' : ''}">${DECAY_RISKS[item.decay_risk]}</td>
        </tr>`;
}

async function loadStatus() {
    try {
        const status = await apiJson('/ssa/status');
        purposes = status.purposes;
        const isEmpty = status.pending === status.total;
        $('ssa-pending').hidden = status.pending === 0;
        $('ssa-pending').textContent = isEmpty
            ? 'Katalog henüz sınıflandırılmadı. Önce modeli eğitin, sonra kataloğu sınıflandırın.'
            : `${formatNumber(status.pending)} yeni nesne henüz sınıflandırılmadı.`;
        $('ssa-results').hidden = isEmpty;
        $('ssa-anomaly-count').textContent = formatNumber(status.anomalies);
        renderPurposes();
    } catch (e) {
        showError('Sınıflandırma durumu alınamadı', e);
    }
}

function renderPurposes() {
    const entries = Object.entries(purposes);
    if (!entries.length) {
        $('ssa-purposes').innerHTML = html`<p class="hint">Dağılım, katalog sınıflandırıldıktan sonra burada görünür.</p>`;
        return;
    }
    const total = entries.reduce((sum, [, count]) => sum + count, 0);
    $('ssa-purposes').innerHTML = html`${entries.map(([key, count]) => html`
        <button type="button" data-purpose="${key}" aria-pressed="${key === filters.purpose}">
            <span>${purposeName(key)}</span><span>${formatNumber(count)}</span>
            <i style="width: ${count / total * 100}%"></i>
        </button>`)}`;
}

async function renderRegimes() {
    try {
        const points = await apiJson('/ssa/heatmap');
        const datasets = Object.entries(REGIMES).map(([key, { name, color }]) => ({
            label: name,
            data: points.filter(point => point.regime === key),
            backgroundColor: color,
            borderWidth: 0,
            pointRadius: 2,
        })).filter(({ data }) => data.length);
        chart?.destroy();
        chart = new Chart($('ssa-regimes'), {
            type: 'scatter',
            data: { datasets },
            options: chartOptions(
                chartAxis('Eğim (derece)', { min: 0, max: 180 }),
                // Most objects are in LEO and would collapse onto the axis of a linear scale.
                chartAxis('Ortalama irtifa (km, logaritmik)', { type: 'logarithmic', min: 150 }),
            ),
        });
    } catch (e) {
        showError('Yörünge dağılımı yüklenemedi', e);
    }
}

async function loadReport() {
    try {
        renderReport(await apiJson('/ssa/performance-report'));
    } catch (e) {
        if (e.status !== NOT_FOUND) showError('Model raporu yüklenemedi', e);
        $('ssa-report').innerHTML = html`<p>Rapor, model eğitildikten sonra burada görünür.</p>`;
    }
}

function renderReport(report) {
    const features = Object.entries(report.feature_importance).sort((a, b) => b[1] - a[1]);
    $('ssa-report').innerHTML = html`
        <p>Model, eğitimde hiç görmediği uydu ailelerinin <b>${percent(report.accuracy)}</b> kadarında görevi doğru
            bildi. Hepsine en yaygın görevi söyleyen basit bir tahmin ${percent(report.baseline_accuracy)} tutardı.
            Her aile bir kez sayılır. Yoksa sonuç yalnızca Starlink'i tanımayı ölçerdi.</p>
        <div class="report-parts">
            <div>
                <h3>Satırda gerçek görev, sütunda modelin tahmini</h3>
                <div class="table-responsive">${renderConfusion(report)}</div>
            </div>
            <div>
                <h3>Karara etkisi</h3>
                <dl class="facts">${features.map(([key, share]) => html`<dt>${FEATURES[key]}</dt><dd>${percent(share)}</dd>`)}</dl>
            </div>
        </div>
        <p>${formatNumber(report.sample_size)} uydu ve ${formatNumber(report.family_count)} aileyle
            ${formatUtcDateTime(report.timestamp)} UTC'de eğitildi. Makro F1 ${formatNumber(report.f1_score, 2)}.</p>`;
}

/** Share of each actual purpose (row) that was predicted as each purpose (column). */
function renderConfusion({ classes, confusion_matrix: matrix }) {
    const cell = (share, isCorrect) => html`
        <td class="${isCorrect ? 'correct' : ''}" style="--share: ${share}">${share >= 0.005 ? percent(share) : ''}</td>`;
    return html`
        <table class="confusion">
            <thead><tr><td></td>${classes.map(name => html`<th scope="col">${purposeName(name)}</th>`)}</tr></thead>
            <tbody>${matrix.map((row, i) => {
                const total = row.reduce((sum, count) => sum + count, 0) || 1;
                return html`<tr><th scope="row">${purposeName(classes[i])}</th>
                    ${row.map((count, j) => cell(count / total, i === j))}</tr>`;
            })}</tbody>
        </table>`;
}

export function trainSSA() {
    return startJob('/ssa/train');
}

export function runSSAAnalysis() {
    return startJob('/ssa/run-analysis');
}

function refresh() {
    loadStatus();
    loadResults();
}

registerJob('ssa-training', {
    label: 'Model eğitimi',
    done: result => { loadReport(); return result.message; },
});

registerJob('ssa-analysis', {
    label: 'Sınıflandırma',
    done: result => { refresh(); return `${formatNumber(result.processed_satellites)} nesne sınıflandırıldı.`; },
});

$('ssa-purposes').addEventListener('click', event => {
    const key = event.target.closest('[data-purpose]')?.dataset.purpose;
    if (!key) return;
    filters.purpose = key === filters.purpose ? '' : key;
    renderPurposes();
    loadResults(1);
});
$('ssa-filters').addEventListener('change', ({ target }) => {
    if (target.name === 'regime') filters.regime = target.value;
    else if (target.name === 'anomalies') filters.anomaliesOnly = target.checked;
    else return;
    loadResults(1);
});
onSearch('ssa-search', query => {
    filters.query = query;
    loadResults(1);
});
onSectionShown('ssa-panel', () => {
    refresh();
    renderRegimes();
    loadReport();
});
