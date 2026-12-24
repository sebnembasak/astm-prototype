import { apiJson } from '../api.js';
import { chartAxis, chartOptions, dayAxis } from '../charts.js';
import { formatNumber, formatUtcDateTime, formatUtcDay, html } from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown } from '../navigation.js';
import { PAGE_LIMIT, renderPagination, showError, showTableMessage } from '../ui.js';
import { loadDashboardStats } from './dashboard.js';
import { goToMapWithSat } from './map.js';

const TABLE = 'maneuver-events-body';
const HOURS_PER_DAY = 24;

const table = document.getElementById(TABLE);
const facts = document.getElementById('maneuver-facts');
let currentPage = 1;
let latestRequest = 0;
let events = [];
let selected = null;
let chart = null;

async function loadEvents(page = currentPage) {
    currentPage = page;
    const request = ++latestRequest;
    try {
        const data = await apiJson(`/maneuver-detection/events?limit=${PAGE_LIMIT}&page=${page}`);
        if (request !== latestRequest) return;
        events = data.items;
        renderPagination('maneuver-pagination', data.page, data.pages, data.total, loadEvents);
        document.getElementById('maneuver-detail').hidden = !events.length;
        if (!events.length) {
            showTableMessage(TABLE, 'Kayıtlı manevra yok. Arşivdeki TLE\'leri karşılaştırmak için manevraları tarayın.');
            return;
        }
        table.innerHTML = html`${events.map(renderRow)}`;
        select(events.find(({ id }) => id === selected?.id) ?? events[0]);
    } catch (e) {
        if (request === latestRequest) showTableMessage(TABLE, 'Manevralar yüklenemedi', e);
    }
}

const signed = (value, digits) => `${value > 0 ? '+' : ''}${formatNumber(value, digits)}`;

/** What the maneuver did to the orbit, in words. */
function describeChange({ maneuver_type: type, delta_semi_major_km: km, delta_inclination_deg: degrees }) {
    const altitude = `${formatNumber(Math.abs(km), 2)} km ${km < 0 ? 'alçaldı' : 'yükseldi'}`;
    const inclination = `eğimi ${formatNumber(Math.abs(degrees), 3)}° ${degrees < 0 ? 'azaldı' : 'arttı'}`;
    if (type === 'ALTITUDE_CHANGE' || Math.abs(degrees) < 0.0005) return altitude;
    return type === 'INCLINATION_CHANGE' ? inclination : `${altitude}, ${inclination}`;
}

function renderRow(event, index) {
    const docked = event.sat_names.length - 1;
    return html`
        <tr data-index="${index}">
            <td><button type="button" class="row-button">${event.sat_name}</button>
                <small>${docked ? `ve kenetli ${docked} nesne` : event.norad_id}</small></td>
            <td>${describeChange(event)}</td>
            <td class="number">${formatNumber(event.estimated_dv_m_s, 2)} m/s</td>
            <td class="number">${formatUtcDay(event.epoch_before)} - ${formatUtcDay(event.epoch_after)}</td>
            <td class="number">%${formatNumber(event.confidence * 100)}</td>
        </tr>`;
}

async function select(event) {
    selected = event;
    [...table.rows].forEach((row, i) => row.classList.toggle('selected', events[i] === event));
    renderFacts(event);
    try {
        const altitude = await apiJson(`/maneuver-detection/events/${event.id}/altitude`);
        if (selected === event) renderAltitude(event, altitude);
    } catch (e) {
        if (selected === event) showError('Yükseklik geçmişi yüklenemedi', e);
    }
}

function renderFacts(event) {
    document.getElementById('maneuver-name').textContent = event.sat_name;
    const docked = event.sat_names.filter(name => name !== event.sat_name);
    const rows = [
        ['Yükseklik (Δa)', `${signed(event.delta_semi_major_km, 3)} km`],
        ['Eğim (Δi)', `${signed(event.delta_inclination_deg, 4)}°`],
        ['Dış merkezlik (Δe)', signed(event.delta_eccentricity, 6)],
        ['Hız değişimi (ΔV)', `${formatNumber(event.estimated_dv_m_s, 2)} m/s`],
        ['Önceki TLE', `${formatUtcDateTime(event.epoch_before)} UTC`],
        ['Sonraki TLE', `${formatUtcDateTime(event.epoch_after)} UTC`],
    ];
    facts.innerHTML = html`
        <p>Manevra, iki TLE arasındaki ${formatNumber(event.dt_hours / HOURS_PER_DAY, 1)} gün içinde yapıldı. Tam anı bilinmiyor.</p>
        ${docked.length ? html`<p>Kenetli olanlar: ${docked.join(', ')}.</p>` : ''}
        <dl class="facts">${rows.map(([term, value]) => html`<dt>${term}</dt><dd>${value}</dd>`)}</dl>
        <button type="button" class="btn btn-secondary" id="maneuver-map">Haritada izle</button>`;
}

/** Measured altitudes against the course that SGP4 predicts without the maneuver. */
function renderAltitude(event, { measured, predicted }) {
    const points = series => series.map(({ time, altitude_km: y }) => ({ x: Date.parse(time), y }));
    const altitudeAxis = chartAxis('Ortalama yükseklik (km)', { grace: '10%' });
    altitudeAxis.ticks.callback = value => formatNumber(value, 1);
    chart?.destroy();
    chart = new Chart(document.getElementById('maneuver-altitude'), {
        type: 'line',
        data: {
            datasets: [
                { label: 'Ölçülen', data: points(measured), borderColor: '#ffc24d', backgroundColor: '#ffc24d', borderWidth: 1, pointRadius: 4 },
                { label: 'Manevra olmasaydı', data: points(predicted), borderColor: '#a3a6a8', backgroundColor: '#a3a6a8', borderDash: [5, 4], borderWidth: 2, pointRadius: 0, pointStyle: 'line' },
            ],
        },
        options: chartOptions(dayAxis(Date.parse(measured[0].time), Date.parse(measured.at(-1).time)), altitudeAxis),
    });
}

export function runManeuverDetection() {
    return startJob('/maneuver-detection/run');
}

registerJob('maneuver-detection', {
    label: 'Manevra taraması',
    done: result => {
        loadEvents(1);
        loadDashboardStats();
        return result.new_events ? `${formatNumber(result.new_events)} yeni manevra bulundu.` : 'Yeni manevra bulunmadı.';
    },
});

table.addEventListener('click', event => {
    const row = event.target.closest('tr[data-index]');
    if (row) select(events[Number(row.dataset.index)]);
});
facts.addEventListener('click', event => {
    if (event.target.id === 'maneuver-map') goToMapWithSat(selected.norad_id, selected.sat_name);
});
onSectionShown('maneuver-detection', () => loadEvents());
