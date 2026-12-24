import { apiJson } from '../api.js';
import { formatUtcDateTime, html } from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown } from '../navigation.js';
import { PAGE_LIMIT, renderPagination, showTableMessage } from '../ui.js';
import { loadDashboardStats } from './dashboard.js';

let currentPage = 1;

const MANEUVER_TYPE_BADGES = {
    ALTITUDE_CHANGE: { class: 'bg-warning text-dark', label: 'İrtifa Değişimi' },
    INCLINATION_CHANGE: { class: 'bg-danger', label: 'Eğim Değişimi' },
    COMBINED: { class: '', label: 'Kombine', style: 'background-color: var(--accent-magenta);' }
};

async function loadManeuverEvents(page = currentPage) {
    currentPage = page;
    const tbody = document.getElementById('maneuver-events-body');
    try {
        const resp = await apiJson(`/maneuver-detection/events?limit=${PAGE_LIMIT}&page=${page}`);
        const data = resp.items;
        renderPagination('maneuver-pagination', resp.page, resp.pages, resp.total,
            function(p) { loadManeuverEvents(p); });
        tbody.innerHTML = "";

        if (!data || data.length === 0) {
            showTableMessage('maneuver-events-body', 'Tespit edilen manevra yok.');
            return;
        }

        tbody.innerHTML = html`${data.map(ev => {
            const badge = MANEUVER_TYPE_BADGES[ev.maneuver_type] || { class: 'bg-secondary', label: ev.maneuver_type };
            const conf = (ev.confidence * 100).toFixed(0);

            return html`
                <tr class="animate__animated animate__fadeIn">
                    <td>
                        <div class="fw-bold">${ev.sat_name}</div>
                        <div class="small font-mono">${ev.norad_id}</div>
                    </td>
                    <td><span class="badge ${badge.class}" style="${badge.style || ''}">${badge.label}</span></td>
                    <td class="font-mono small">${formatUtcDateTime(ev.epoch_before)} → ${formatUtcDateTime(ev.epoch_after)}</td>
                    <td class="font-mono">${ev.delta_semi_major_km.toFixed(3)}</td>
                    <td class="font-mono">${ev.delta_inclination_deg.toFixed(4)}</td>
                    <td class="font-mono">${ev.delta_eccentricity.toFixed(6)}</td>
                    <td class="font-mono text-warning">${ev.estimated_dv_m_s.toFixed(3)}</td>
                    <td>
                        <div class="d-flex align-items-center">
                            <div class="progress flex-grow-1 me-2" style="height: 4px; background: rgba(255,255,255,0.1);">
                                <div class="progress-bar bg-warning" style="width: ${conf}%"></div>
                            </div>
                            <small class="font-mono">%${conf}</small>
                        </div>
                    </td>
                </tr>`;
        })}`;
    } catch (e) {
        showTableMessage('maneuver-events-body', 'Manevralar yüklenemedi', e);
    }
}

export function runManeuverDetection() {
    return startJob('/maneuver-detection/run');
}

registerJob('maneuver-detection', {
    label: 'Manevra tespiti',
    done: result => {
        loadManeuverEvents();
        loadDashboardStats();
        return `Tarama bitti: ${result.new_events} yeni manevra tespit edildi.`;
    },
});

onSectionShown('maneuver-detection', () => loadManeuverEvents());
