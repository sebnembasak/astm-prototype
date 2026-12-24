import { apiJson } from '../api.js';
import { chartAxis, chartOptions, dayAxis } from '../charts.js';
import { formatNumber, formatUtcDay, formatUtcTime, html } from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown } from '../navigation.js';
import { showError } from '../ui.js';

const COLORS = { best: '#8fc79a', worst: '#e2503f' };
const SECONDS_PER_MINUTE = 60;
const MAX_TLE_AGE_DAYS = 3;

const $ = id => document.getElementById(id);
const form = $('maint-form');
let analysis = null;
let selected = null;
let chart = null;

async function loadStations() {
    if (form.station.options.length) return;
    try {
        const stations = await apiJson('/ground-scheduling/candidate-stations');
        form.station.innerHTML = html`${stations.map(({ name }) => html`<option>${name}</option>`)}`;
    } catch (e) {
        showError('Yer istasyonları yüklenemedi', e);
    }
}

export function runMaintenanceAnalysis() {
    if (!form.reportValidity()) return;
    return startJob('/maintenance/analyze', {
        station_name: form.station.value,
        duration_hours: form.hours.valueAsNumber,
        satellite_limit: form.satellites.valueAsNumber,
    });
}

const shortTime = value => formatUtcTime(value).slice(0, 5);

/** Time span of a window; the closing day is named only when it differs. */
function formatWindow({ start_utc: start, end_utc: end }) {
    const [startDay, endDay] = [formatUtcDay(start), formatUtcDay(end)];
    return `${startDay} ${shortTime(start)} - ${startDay === endDay ? '' : `${endDay} `}${shortTime(end)}`;
}

function describeLoss({ passes_lost: passes, contact_minutes_lost: minutes }) {
    return passes ? `${passes} geçiş, ${formatNumber(minutes)} dk` : 'kayıp yok';
}

function renderAnalysis(result) {
    analysis = result;
    $('maint-empty').hidden = true;
    $('maint-results').hidden = false;
    const [best, worst] = [result.best_windows[0], result.worst_windows[0]];
    $('maint-summary').innerHTML = html`
        <p class="big-number">${formatWindow(best)} <small>UTC</small></p>
        <p>${result.station_name} istasyonunda ${formatNumber(result.duration_hours, result.duration_hours % 1 ? 1 : 0)} saatlik bakım için
            en uygun aralık: ${describeLoss(best)}. En kötü aralıkta kayıp ${describeLoss(worst)} olurdu.</p>
        ${result.oldest_tle_days > MAX_TLE_AGE_DAYS ? html`<p class="data-age">TLE'ler ${formatNumber(result.oldest_tle_days)}
            güne kadar eski, bu yüzden saatlere güvenmeyin. Önce TLE'leri güncelleyin.</p>` : ''}`;
    renderCosts(result);
    renderWindows('best');
    renderWindows('worst');
    renderWeights(result.satellite_weight_details);
    select('best', 0);
}

/** Weighted contact lost by a maintenance that starts at each time, with the ranked windows marked. */
function renderCosts({ window_costs: costs, best_windows: best, worst_windows: worst }) {
    const point = ({ start_utc: start, cost_score: cost }) => ({ x: Date.parse(start), y: cost / SECONDS_PER_MINUTE });
    const marks = (label, windows, color) => ({
        type: 'scatter', label, data: windows.map(point), backgroundColor: color, borderColor: '#08090a', borderWidth: 2, pointRadius: 7,
    });
    const curve = costs.map(point);
    chart?.destroy();
    chart = new Chart($('maint-costs'), {
        type: 'line',
        data: {
            datasets: [
                marks('En iyi başlangıçlar', best, COLORS.best),
                marks('En kötü başlangıçlar', worst, COLORS.worst),
                {
                    label: 'Bakım bu saatte başlarsa', data: curve, borderColor: '#d9d3c3', backgroundColor: '#d9d3c318',
                    borderWidth: 1.5, pointRadius: 0, pointStyle: 'line', fill: 'origin',
                },
            ],
        },
        options: chartOptions(
            dayAxis(curve[0].x, curve.at(-1).x),
            chartAxis('Kaybedilen temas (ağırlıklı dk)', { beginAtZero: true }),
        ),
    });
}

function renderWindows(kind) {
    $(`maint-${kind}`).innerHTML = html`${analysis[`${kind}_windows`].map((window, i) => html`
        <button type="button" class="event" data-kind="${kind}" data-index="${i}">
            <b>${formatWindow(window)}</b><span>${describeLoss(window)}</span>
        </button>`)}`;
}

function select(kind, index) {
    selected = analysis[`${kind}_windows`][index];
    document.querySelectorAll('#maint-results .event').forEach(button => {
        button.classList.toggle('selected', button.dataset.kind === kind && Number(button.dataset.index) === index);
    });
    const passes = selected.passes_lost_detail;
    $('maint-passes').innerHTML = html`
        <h2>${formatWindow(selected)} arasında kaybedilen geçişler</h2>
        ${passes.length ? html`
            <div class="table-responsive"><table class="table table-space data-table">
                <thead><tr><th>Uydu</th><th class="number">Başlangıç (UTC)</th><th class="number">Süre</th>
                    <th class="number">En yüksek açı</th><th class="number">Ağırlık</th></tr></thead>
                <tbody>${passes.map(pass => html`<tr>
                    <td><b>${pass.sat_name}</b> <small>${pass.sat_norad_id}</small></td>
                    <td class="number">${formatUtcDay(pass.aos)} ${shortTime(pass.aos)}</td>
                    <td class="number">${formatNumber(pass.duration_s / SECONDS_PER_MINUTE, 1)} dk</td>
                    <td class="number">${formatNumber(pass.max_elevation_deg)}°</td>
                    <td class="number">${formatNumber(pass.satellite_weight)}</td>
                </tr>`)}</tbody>
            </table></div>` : html`<p class="hint">Bu aralıkta istasyonun üzerinden hiçbir uydu geçmiyor.</p>`}`;
}

function renderWeights(details) {
    $('maint-weights').innerHTML = html`${details.map(detail => html`
        <tr>
            <td><b>${detail.sat_name}</b> <small>${detail.norad_id}</small></td>
            <td class="number">${formatNumber(detail.altitude_km)} km</td>
            <td class="number">${detail.bstar.toExponential(1).replace('.', ',')}</td>
            <td>${detail.bstar_source === 'regression' ? `${detail.bstar_history_points} kaydın gidişi` : 'Son TLE'}</td>
            <td class="number">${detail.estimated_lifetime_days === null ? 'ölçülemiyor' : `${formatNumber(detail.estimated_lifetime_days)} gün`}</td>
            <td class="number">${formatNumber(detail.weight)}</td>
        </tr>`)}`;
}

registerJob('maintenance-analysis', {
    label: 'Bakım analizi',
    done: result => { renderAnalysis(result); return 'Bakım analizi hazır.'; },
});

form.addEventListener('submit', event => {
    event.preventDefault();
    runMaintenanceAnalysis();
});
$('maint-results').addEventListener('click', event => {
    const button = event.target.closest('.event');
    if (button) select(button.dataset.kind, Number(button.dataset.index));
});
onSectionShown('maintenance-analysis', loadStations);
