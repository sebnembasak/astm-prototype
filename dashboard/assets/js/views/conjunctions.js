import { apiJson } from '../api.js';
import { downloadCdm, openManeuverModal } from '../encounter_actions.js';
import {
    COMPANION_LABELS, formatDistance, formatOdds, formatProbability, formatSpeed, formatUtcDateTime, formatUtcTime,
    html, PC_ACTION, PC_WATCH,
} from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown, showSection } from '../navigation.js';
import { onSearch, PAGE_LIMIT, probabilityScale, renderPagination, showTableMessage } from '../ui.js';
import { loadDashboardStats, watchEncounter } from './dashboard.js';

const TABLE = 'conj-table-body';
const LEVELS = { all: null, watched: PC_WATCH, priority: PC_ACTION };

const filters = { types: 'COLLISION', level: 'all', query: '' };
let currentPage = 1;
let latestRequest = 0;
let alerts = [];

async function loadAlerts(page = currentPage) {
    currentPage = page;
    const request = ++latestRequest;
    const params = new URLSearchParams({ limit: PAGE_LIMIT, page, type: filters.types });
    const isRisk = filters.types === 'COLLISION';
    if (filters.query) params.set('q', filters.query);
    if (isRisk && LEVELS[filters.level]) params.set('min_probability', LEVELS[filters.level]);

    document.getElementById('conj-levels').hidden = !isRisk;
    document.getElementById('conj-first-column').textContent = isRisk ? 'Çarpışma olasılığı' : 'Tür';
    try {
        const data = await apiJson(`/conjunctions/alerts?${params}`);
        if (request !== latestRequest) return;
        alerts = data.items;
        renderPagination('conj-pagination', data.page, data.pages, data.total, loadAlerts);
        document.getElementById('conj-screened-at').textContent = alerts.length
            ? `Son tarama: ${formatUtcDateTime(alerts[0].created_at)} UTC` : '';
        if (alerts.length) document.getElementById(TABLE).innerHTML = html`${alerts.map(renderRow)}`;
        else showTableMessage(TABLE, filters.query ? `"${filters.query}" için kayıt bulunamadı.` : 'Bu türde kayıt yok.');
    } catch (e) {
        if (request === latestRequest) showTableMessage(TABLE, 'Yakınlaşmalar yüklenemedi', e);
    }
}

function renderProbability(probability) {
    if (probability === null) return html`<small>Hesaplanmadı</small>`;
    return html`
        <div class="probability-cell">
            <b class="${probability >= PC_ACTION ? 'priority' : ''}">${formatOdds(probability)}</b>
            <small>${formatProbability(probability)}</small>
            ${probabilityScale(probability)}
        </div>`;
}

function renderRow(alert, index) {
    const isRisk = alert.event_type === 'COLLISION';
    const action = (name, label) =>
        html`<button type="button" class="btn btn-sm btn-secondary" data-row-action="${name}">${label}</button>`;
    return html`
        <tr data-index="${index}">
            <td>${isRisk ? renderProbability(alert.collision_probability) : COMPANION_LABELS[alert.event_type]}</td>
            <td class="pair">${alert.sat1_name} <small>${alert.sat1_norad_id}</small><br>${alert.sat2_name} <small>${alert.sat2_norad_id}</small></td>
            <td class="number">${formatUtcTime(alert.tca)}</td>
            <td class="number">${formatDistance(alert.miss_distance_km)}</td>
            <td class="number">${formatSpeed(alert.rel_velocity_km_s)}</td>
            <td><div class="row-actions">
                ${action('watch', 'Kürede izle')}
                ${isRisk ? html`${action('maneuver', 'Manevra')}${action('cdm', 'CDM')}` : ''}
            </div></td>
        </tr>`;
}

/** Opens the page with the encounters of one satellite. */
export function showEncountersOf(noradId) {
    document.getElementById('conj-search').value = noradId;
    filters.query = String(noradId);
    currentPage = 1;
    showSection('conjunctions');
}

export function runScreening() {
    return startJob('/conjunctions/run-screening');
}

registerJob('conjunction-screening', {
    label: 'Çarpışma taraması',
    done: result => {
        loadAlerts(1);
        loadDashboardStats();
        const skipped = result.stale_objects
            ? ` TLE'si 3 günden eski ${result.stale_objects} nesne atlandı.` : '';
        return `${result.screened_objects} nesne tarandı, ${result.alerts_saved} yakınlaşma kaydedildi.${skipped}`;
    },
});

document.getElementById('conj-filters').addEventListener('change', ({ target }) => {
    if (!(target.name in filters)) return;
    filters[target.name] = target.value;
    loadAlerts(1);
});
onSearch('conj-search', query => {
    filters.query = query;
    loadAlerts(1);
});
document.getElementById(TABLE).addEventListener('click', event => {
    const action = event.target.closest('[data-row-action]')?.dataset.rowAction;
    if (!action) return;
    const alert = alerts[Number(event.target.closest('tr').dataset.index)];
    if (action === 'watch') watchEncounter(alert);
    else if (action === 'maneuver') openManeuverModal(alert);
    else downloadCdm(alert.id);
});
onSectionShown('conjunctions', () => loadAlerts());
