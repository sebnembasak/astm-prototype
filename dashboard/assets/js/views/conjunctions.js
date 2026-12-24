import { apiJson } from '../api.js';
import { downloadCdm, openManeuverModal } from '../encounter_actions.js';
import { formatProbability, formatUtcDateTime, html, PC_ACTION, PC_WATCH } from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown } from '../navigation.js';
import { PAGE_LIMIT, renderPagination, showTableMessage } from '../ui.js';
import { loadDashboardStats } from './dashboard.js';
import { visualizeConjunction } from './map.js';

let alertCurrentPage = 1;
let currentAlertType = "COLLISION";

const ALERT_TABS = {
    COLLISION: { color: 'danger', icon: 'fa-exclamation-triangle', title: 'Kritik Yakınlaşmalar' },
    FORMATION: { color: 'warning', icon: 'fa-circle-nodes', title: 'Formasyon Uçuşu — Eş Yörüngeli Nesneler' },
    DOCKING: { color: 'info', icon: 'fa-link', title: 'Tespit Edilen Kenetlenme' },
};

export function switchAlertType(type) {
    alertCurrentPage = 1;
    currentAlertType = type;
    const { color, icon, title } = ALERT_TABS[type];
    const header = document.getElementById('conj-header-text');
    document.getElementById('conj-card').className = `panel border-${color} border-opacity-25`;
    header.className = `panel-head text-${color}`;
    header.innerHTML = html`<span><i class="fas ${icon} me-2"></i>${title}</span>`;
    loadAlerts();
}

export async function loadAlerts(page = alertCurrentPage) {
    alertCurrentPage = page;
    try {
        // The formation tab lists both FORMATION and GEO_NEIGHBOR events.
        const fetchType = currentAlertType === 'FORMATION'
            ? 'FORMATION,GEO_NEIGHBOR'
            : currentAlertType;
        const resp = await apiJson(`/conjunctions/alerts?limit=${PAGE_LIMIT}&page=${page}&type=${encodeURIComponent(fetchType)}`);
        const data = resp.items;
        renderPagination('conj-pagination', resp.page, resp.pages, resp.total,
            function(p) { loadAlerts(p); });
        const tbody = document.getElementById('conj-table-body');
        tbody.innerHTML = "";

        if (!data || data.length === 0) {
            showTableMessage('conj-table-body', 'Bu kategoride kayıt bulunamadı.');
            return;
        }

        const viewButton = (i, style, label) =>
            html`<button class="btn btn-sm ${style}" data-action="view" data-index="${i}"><i class="fas fa-eye${label ? html` me-1` : ''}"></i>${label}</button>`;

        tbody.innerHTML = html`${data.map((a, i) => {
            let badge, distClass, actionButtons;

            if (a.event_type === 'DOCKING') {
                badge = html`<span class="badge bg-info text-dark">KENETLENME</span>`;
                distClass = 'text-info';
                actionButtons = viewButton(i, 'btn-outline-info', ' İzle');
            } else if (a.event_type === 'GEO_NEIGHBOR') {
                badge = html`<span class="badge badge-geo">GEO KOMŞU</span>`;
                distClass = 'text-secondary';
                actionButtons = viewButton(i, 'btn-outline-secondary', ' İzle');
            } else if (a.event_type === 'FORMATION') {
                badge = html`<span class="badge bg-warning text-dark">FORMASYON</span>`;
                distClass = 'text-warning';
                actionButtons = viewButton(i, 'btn-outline-warning', ' İzle');
            } else {
                const pc = a.collision_probability;
                const bc = pc === null ? 'bg-secondary'
                    : pc >= PC_ACTION ? 'bg-danger'
                    : pc >= PC_WATCH ? 'bg-warning text-dark' : 'bg-success';
                badge = html`<span class="badge fs-6 fw-normal ${bc}">${formatProbability(pc)}</span>`;
                distClass = 'text-danger';
                actionButtons = html`<div class="btn-group">
                        ${viewButton(i, 'btn-outline-info', '')}
                        <button class="btn btn-sm btn-outline-warning" data-action="maneuver" data-index="${i}"><i class="fas fa-tools"></i></button>
                        <button class="btn btn-sm btn-outline-light" data-action="cdm" data-index="${i}" title="CDM dosyasını indir"><i class="fas fa-file-download"></i></button>
                   </div>`;
            }

            return html`
                <tr>
                    <td>${badge}</td>
                    <td>
                        <div class="fw-bold">${a.sat1_name}</div>
                        <div class="small font-mono">${a.sat1_norad_id}</div>
                    </td>
                    <td>
                        <div class="fw-bold">${a.sat2_name}</div>
                        <div class="small font-mono">${a.sat2_norad_id}</div>
                    </td>
                    <td class="font-mono small">${formatUtcDateTime(a.tca)}</td>
                    <td class="fw-bold ${distClass} font-mono">${a.miss_distance_km.toFixed(4)} km</td>
                    <td>${actionButtons}</td>
                </tr>
            `;
        })}`;

        tbody.onclick = event => {
            const button = event.target.closest('button[data-action]');
            if (!button) return;
            const a = data[Number(button.dataset.index)];
            if (button.dataset.action === 'maneuver') openManeuverModal(a);
            else if (button.dataset.action === 'cdm') downloadCdm(a.id);
            else visualizeConjunction(a.sat1_norad_id, a.sat1_name, a.sat2_norad_id, a.sat2_name, a.tca);
        };
    } catch (e) {
        showTableMessage('conj-table-body', 'Yakınlaşmalar yüklenemedi', e);
    }
}

export function runScreening() {
    return startJob('/conjunctions/run-screening');
}

registerJob('conjunction-screening', {
    label: 'Çarpışma taraması',
    done: result => {
        loadAlerts();
        loadDashboardStats();
        const skipped = result.stale_objects
            ? ` TLE'si 3 günden eski ${result.stale_objects} nesne atlandı.` : '';
        return `${result.screened_objects} nesne tarandı, ${result.alerts_saved} yakınlaşma kaydedildi.${skipped}`;
    },
});

onSectionShown('conjunctions', () => loadAlerts());
