import { apiJson } from '../api.js';
import { html } from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { PAGE_LIMIT, renderPagination, showTableMessage } from '../ui.js';
import { loadDashboardStats } from './dashboard.js';
import { goToMapWithSat } from './map.js';

let searchQuery = '';

export async function loadSatellites(page = 1) {
    try {
        const path = searchQuery.length >= 2
            ? `/tle/search?q=${encodeURIComponent(searchQuery)}&page=${page}&limit=${PAGE_LIMIT}`
            : `/tle/list?page=${page}&limit=${PAGE_LIMIT}`;
        const data = await apiJson(path);
        renderSatTable(data.items);
        renderPagination('sat-pagination', data.page, data.pages, data.total,
            function(p) { loadSatellites(p); });
    } catch (e) {
        showTableMessage('sat-table-body', 'Uydu listesi yüklenemedi', e);
    }
}

export function searchSatellitesForList() {
    searchQuery = document.getElementById('sat-list-search').value;
    loadSatellites(1);
}

function renderSatTable(items) {
    const tbody = document.getElementById('sat-table-body');
    tbody.innerHTML = "";
    if (!items || items.length === 0) {
        showTableMessage('sat-table-body', 'Kayıt bulunamadı.');
        return;
    }
    tbody.innerHTML = html`${items.map((s, i) => html`
            <tr>
                <td class="font-mono small">${s.norad_id}</td>
                <td class="fw-bold">${s.sat_name}</td>
                <td class="small" style="max-width:160px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${s.source || ''}">${s.source || 'N/A'}</td>
                <td>
                    <button class="btn btn-sm btn-outline-info" data-index="${i}">
                        <i class="fas fa-eye"></i> İncele
                    </button>
                </td>
            </tr>
        `)}`;
    tbody.onclick = event => {
        const button = event.target.closest('button[data-index]');
        if (!button) return;
        const sat = items[Number(button.dataset.index)];
        goToMapWithSat(sat.norad_id, sat.sat_name);
    };
}

export function updateTLEs() {
    return startJob('/tle/refresh');
}

registerJob('tle-refresh', {
    label: 'Celestrak güncellemesi',
    done: result => { loadSatellites(); loadDashboardStats(); return result.message; },
});
