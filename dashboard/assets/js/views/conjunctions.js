import { apiFetch, apiJson } from '../api.js';
import { formatProbability, formatUtcDateTime, formatUtcTime, html, PC_ACTION, PC_WATCH } from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown } from '../navigation.js';
import { PAGE_LIMIT, renderPagination, showError, showLoading, showTableMessage } from '../ui.js';
import { loadDashboardStats } from './dashboard.js';
import { visualizeConjunction } from './map.js';

let alertCurrentPage = 1;
let currentAlertType = "COLLISION";
let selectedAlert = null;

export function switchAlertType(type) {
    alertCurrentPage = 1;
    currentAlertType = type;
    const card = document.getElementById('conj-card');
    const headerText = document.getElementById('conj-header-text');

    if (type === 'COLLISION') {
        card.className = "card-glass border-danger border-opacity-25";
        headerText.className = "card-header-glass text-danger";
        headerText.innerHTML = '<span><i class="fas fa-exclamation-triangle me-2"></i>Kritik Yakınlaşmalar</span>';
    } else if (type === 'FORMATION') {
        card.className = "card-glass border-warning border-opacity-25";
        headerText.className = "card-header-glass text-warning";
        headerText.innerHTML = '<span><i class="fas fa-circle-nodes me-2"></i>Formasyon Uçuşu — Eş Yörüngeli Nesneler</span>';
    } else {
        card.className = "card-glass border-info border-opacity-25";
        headerText.className = "card-header-glass text-info";
        headerText.innerHTML = '<span><i class="fas fa-link me-2"></i>Tespit Edilen Kenetlenme</span>';
    }
    loadAlerts();
}

async function downloadCdm(alertId) {
    try {
        const res = await apiFetch(`/conjunctions/alerts/${alertId}/cdm`);
        const link = document.createElement('a');
        link.href = URL.createObjectURL(await res.blob());
        link.download = res.headers.get('Content-Disposition').match(/filename="(.+)"/)[1];
        link.click();
        URL.revokeObjectURL(link.href);
    } catch (e) {
        showError('CDM indirilemedi', e);
    }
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
                badge = html`<span class="badge text-white" style="background:#7c3aed;">GEO KOMŞU</span>`;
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
                <tr class="animate__animated animate__fadeIn">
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

function openManeuverModal(alertData) {
    selectedAlert = alertData;
    document.getElementById('m-sat1').innerText = `${alertData.sat1_name} (${alertData.sat1_norad_id})`;
    document.getElementById('m-sat2').innerText = `${alertData.sat2_name} (${alertData.sat2_norad_id})`;
    document.getElementById('m-tca').innerText = formatUtcDateTime(alertData.tca) + " UTC";
    document.getElementById('m-miss').innerText = alertData.miss_distance_km.toFixed(4);
    document.getElementById('maneuver-result').classList.add('d-none');
    const modal = new bootstrap.Modal(document.getElementById('maneuverModal'));
    modal.show();
}

export async function calculateManeuver() {
    if (!selectedAlert) return;
    const panel = document.getElementById('maneuver-result');
    const show = (id, content) => { document.getElementById(id).innerHTML = html`${content}`; };
    let result;
    showLoading(true);
    try {
        result = await apiJson('/maneuver/calculate', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                primary_norad_id: selectedAlert.sat1_norad_id,
                secondary_norad_id: selectedAlert.sat2_norad_id,
                tca: selectedAlert.tca,
                target_miss_km: parseFloat(document.getElementById('target-miss').value)
            })
        });
    } catch (e) {
        console.error('Manevra hesaplanamadı', e);
        result = { success: false, message: e.message };
    } finally {
        showLoading(false);
    }

    panel.classList.remove('d-none');
    panel.classList.toggle('border-danger', !result.success);
    panel.classList.toggle('border-success', result.success);
    document.getElementById('res-details').classList.toggle('d-none', !result.success);
    show('res-msg', result.message);
    if (!result.success) return;

    const { radial, along_track: alongTrack, cross_track: crossTrack } = result.dv_rtn_m_s;
    show('res-burn', result.burn_time ? `${formatUtcTime(result.burn_time)} UTC` : '—');
    show('res-dv', `${result.dv_magnitude_m_s.toFixed(3)} m/s`);
    show('res-dv-rtn', `R ${radial.toFixed(3)} · T ${alongTrack.toFixed(3)} · N ${crossTrack.toFixed(3)}`);
    show('res-dist', `${result.predicted_miss_km.toFixed(2)} km`);
    show('res-pc', html`${formatProbability(result.probability_before)} → ${formatProbability(result.probability_after)}`);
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
