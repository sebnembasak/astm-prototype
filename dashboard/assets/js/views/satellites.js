import { apiJson } from '../api.js';
import { formatUtcDateTime, html } from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown } from '../navigation.js';
import { onSearch, PAGE_LIMIT, renderPagination, showError, showTableMessage } from '../ui.js';
import { showEncountersOf } from './conjunctions.js';
import { loadDashboardStats } from './dashboard.js';
import { goToMapWithSat } from './map.js';

const TABLE = 'sat-table-body';
const MIN_QUERY_LENGTH = 2;
const HOUR_MS = 3600000;
const REGIME_NAMES = {
    VLEO: 'Çok alçak yörünge (VLEO)', LEO: 'Alçak yörünge (LEO)', MEO: 'Orta yörünge (MEO)',
    GEO: 'Yer eşzamanlı (GEO)', HEO: 'Yüksek eliptik (HEO)', OTHER: 'Diğer',
};

const table = document.getElementById(TABLE);
const detail = document.getElementById('sat-detail');
let searchQuery = '';
let currentPage = 1;
let latestRequest = 0;
let satellites = [];
let selected = null;
let globe = null;
let shownTime = null;

const number = (value, digits = 0) =>
    value.toLocaleString('tr-TR', { minimumFractionDigits: digits, maximumFractionDigits: digits });

async function loadSatellites(page = currentPage) {
    currentPage = page;
    const request = ++latestRequest;
    const params = new URLSearchParams({ page, limit: PAGE_LIMIT });
    const isSearch = searchQuery.length >= MIN_QUERY_LENGTH;
    if (isSearch) params.set('q', searchQuery);
    try {
        const data = await apiJson(`/tle/${isSearch ? 'search' : 'list'}?${params}`);
        if (request !== latestRequest) return;
        satellites = data.items;
        renderPagination('sat-pagination', data.page, data.pages, data.total, loadSatellites);
        if (!satellites.length) {
            showTableMessage(TABLE, isSearch ? `"${searchQuery}" için kayıt bulunamadı.` : 'Katalog boş. TLE güncelleyin.');
            return;
        }
        table.innerHTML = html`${satellites.map(renderRow)}`;
        select(satellites.find(({ norad_id: id }) => id === selected?.norad_id) ?? satellites[0]);
    } catch (e) {
        if (request === latestRequest) showTableMessage(TABLE, 'Uydu listesi yüklenemedi', e);
    }
}

/** Lowest and highest altitude, or one value for a nearly circular orbit. */
function formatAltitude({ perigee_km: perigee, apogee_km: apogee }) {
    const [low, high] = [number(perigee), number(apogee)];
    return low === high ? low : `${low} – ${high}`;
}

function formatPeriod(minutes) {
    return minutes < 200 ? `${number(minutes, 1)} dk` : `${number(minutes / 60, 1)} sa`;
}

function formatAge(epoch) {
    const hours = (Date.now() - Date.parse(epoch)) / HOUR_MS;
    return Math.abs(hours) < 48 ? `${Math.round(hours)} saat` : `${number(hours / 24)} gün`;
}

function renderRow(satellite, index) {
    const elements = satellite.regime ? [
        satellite.regime, `${formatAltitude(satellite)} km`,
        `${number(satellite.inclination_deg, 1)}°`, formatPeriod(satellite.period_min),
    ] : ['—', '—', '—', '—'];
    return html`
        <tr data-index="${index}">
            <td><button type="button" class="row-button">${satellite.sat_name}</button></td>
            <td class="number">${satellite.norad_id}</td>
            ${elements.map((text, i) => html`<td class="${i ? 'number' : ''}">${text}</td>`)}
            <td class="number">${formatAge(satellite.epoch)}</td>
        </tr>`;
}

async function select(satellite) {
    selected = satellite;
    [...table.rows].forEach((row, i) => row.classList.toggle('selected', satellites[i] === satellite));
    renderDetail(satellite, null);
    try {
        const orbit = await apiJson(`/orbit/current/${satellite.norad_id}`);
        if (selected !== satellite) return;
        renderDetail(satellite, orbit);
        shownTime = Date.parse(orbit.time);
        (await openGlobe())?.showOrbit(orbit, shownTime);
    } catch (e) {
        if (selected === satellite) showError('Yörünge çizilemedi', e);
    }
}

function renderDetail(satellite, orbit) {
    const facts = [];
    if (satellite.regime) {
        facts.push(
            ['Yörünge', REGIME_NAMES[satellite.regime]],
            ['İrtifa', `${formatAltitude(satellite)} km`],
            ['Eğim', `${number(satellite.inclination_deg, 2)}°`],
            ['Bir tur', formatPeriod(satellite.period_min)],
        );
    }
    if (orbit) {
        const latitude = `${number(Math.abs(orbit.lat), 1)}° ${orbit.lat < 0 ? 'G' : 'K'}`;
        const longitude = `${number(Math.abs(orbit.lon), 1)}° ${orbit.lon < 0 ? 'B' : 'D'}`;
        facts.push([orbit.is_current ? 'Şu an üzerinde' : 'TLE anında üzerinde', `${latitude}, ${longitude}`]);
    }
    facts.push(['TLE zamanı', `${formatUtcDateTime(satellite.epoch)} UTC`], ['Kaynak', satellite.source ?? '—']);
    detail.innerHTML = html`
        <h2>${satellite.sat_name}</h2>
        <p>NORAD ${satellite.norad_id}</p>
        ${orbit && !orbit.is_current ? html`<p class="data-age">TLE eski; uydu, TLE'nin ölçüldüğü andaki yerinde gösteriliyor.</p>` : ''}
        <dl class="facts">${facts.map(([term, value]) => html`<dt>${term}</dt><dd>${value}</dd>`)}</dl>
        <div class="row-actions">
            <button type="button" class="btn btn-primary" data-sat-action="map">Haritada izle</button>
            <button type="button" class="btn btn-secondary" data-sat-action="encounters">Yakınlaşmaları</button>
        </div>`;
}

/** Creates the globe on first use; null if it cannot be shown. */
async function openGlobe() {
    if (globe) return globe;
    try {
        const { Globe } = await import('../globe.js');
        if (globe) return globe;
        const container = document.getElementById('sat-globe');
        globe = new Globe(container);
        const draw = () => {
            requestAnimationFrame(draw);
            if (container.offsetWidth) globe.render(shownTime);
        };
        requestAnimationFrame(draw);
    } catch (e) {
        showError('3B görünüm açılamadı', e);
    }
    return globe;
}

export function updateTLEs() {
    return startJob('/tle/refresh');
}

registerJob('tle-refresh', {
    label: 'Celestrak güncellemesi',
    done: result => { loadSatellites(1); loadDashboardStats(); return result.message; },
});

table.addEventListener('click', event => {
    const row = event.target.closest('tr[data-index]');
    if (row) select(satellites[Number(row.dataset.index)]);
});
detail.addEventListener('click', event => {
    const action = event.target.closest('[data-sat-action]')?.dataset.satAction;
    if (action === 'map') goToMapWithSat(selected.norad_id, selected.sat_name);
    else if (action === 'encounters') showEncountersOf(selected.norad_id);
});
onSearch('sat-list-search', query => {
    searchQuery = query;
    loadSatellites(1);
});
onSectionShown('satellites', () => loadSatellites());
