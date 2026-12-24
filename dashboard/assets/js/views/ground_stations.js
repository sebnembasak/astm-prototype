import { apiJson } from '../api.js';
import { createMap } from '../base_map.js';
import { chartAxis, chartOptions } from '../charts.js';
import { html } from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown } from '../navigation.js';
import { SERIES_COLORS, showError } from '../ui.js';

let gsMap;
let scenarioChart = null;

async function initGroundStationMap() {
    gsMap = createMap('gs-map', [20, 20]);

    try {
        const stations = await apiJson('/ground-scheduling/candidate-stations');
        stations.forEach(s => {
            L.circleMarker([s.lat_deg, s.lon_deg], {
                radius: 7, color: SERIES_COLORS[0], fillColor: SERIES_COLORS[0], fillOpacity: 0.6, weight: 2
            }).addTo(gsMap).bindPopup(html`<strong>${s.name}</strong><br>Yer İstasyonu (Aday)`.toString());
        });
    } catch (e) {
        showError('Yer istasyonları yüklenemedi', e);
    }

    try {
        const { items: sats } = await apiJson('/tle/list?limit=15');
        for (const sat of sats) {
            try {
                const [position] = await apiJson(`/orbit/propagate/${sat.norad_id}?duration_minutes=1&step_seconds=60`);
                L.circleMarker([position.lat, position.lon], {
                    radius: 3, color: SERIES_COLORS[2], fillColor: SERIES_COLORS[2], fillOpacity: 0.8, weight: 1
                }).addTo(gsMap).bindPopup(html`<strong>${sat.sat_name}</strong><br>Uydu`.toString());
            } catch (e) {
                if (e.status !== 422) throw e;  // 422: the orbit cannot be propagated to now.
            }
        }
    } catch (e) {
        showError('Uydular haritada gösterilemedi', e);
    }
}

function renderGroundScenarioStats(result) {
    const setText = (id, text) => { document.getElementById(id).innerText = text; };
    const minutes = value => `${Math.round(value).toLocaleString()} dk`;
    setText('gs-demand', minutes(result.demand_minutes));
    setText('gs-demand-note', `${result.actual_satellites_used} uydu, ${result.total_passes} geçiş`);
    setText('gs-delivered', minutes(result.delivered_minutes));
    setText('gs-unmet-pct', `%${result.unmet_pct.toFixed(1)}`);
    setText('gs-unmet-note', `Görüş yok: ${minutes(result.out_of_view_minutes)} · İstasyon dolu: ${minutes(result.stations_busy_minutes)}`);

    const unreachable = (result.additional_stations_for_target === null || result.additional_stations_for_target === undefined);
    const extraEl = document.getElementById('gs-extra-stations');
    extraEl.innerText = unreachable ? 'Havuz Yetersiz' : `+${result.additional_stations_for_target} İstasyon`;
    // Green when the target is reachable, amber when the candidate pool is insufficient.
    extraEl.className = `h3 fw-bold my-1 ${unreachable ? 'text-warning' : 'text-success'}`;

    const noteEl = document.getElementById('gs-extra-stations-note');
    const path = result.additional_stations_path;
    if (!path || path.length === 0) {
        noteEl.innerText = '';
    } else if (unreachable) {
        noteEl.innerText = `En iyi sırayla (${path.join(' → ')}) bile mevcut ${path.length} adayla ulaşılamıyor`;
    } else {
        noteEl.innerText = `Seçilen sıra: ${path.join(' → ')}`;
    }
}

export function runGroundScenario() {
    const intValue = id => parseInt(document.getElementById(id).value, 10);
    return startJob('/ground-scheduling/scenario', {
        num_satellites: intValue('gs-num-satellites'),
        num_stations: intValue('gs-num-stations'),
        duration_hours: intValue('gs-duration-hours'),
        contact_minutes_per_day: intValue('gs-contact-minutes'),
    });
}

export function runGroundScenarioGrid() {
    return startJob('/ground-scheduling/scenarios', {
        contact_minutes_per_day: parseInt(document.getElementById('gs-contact-minutes').value, 10),
    });
}

function renderGroundScenarioTable(results) {
    const body = document.getElementById('gs-scenario-table-body');
    body.innerHTML = "";
    results.forEach((r, i) => {
        const unreachable = (r.additional_stations_for_target === null || r.additional_stations_for_target === undefined);
        const extra = unreachable ? html`<span class="text-secondary">Havuz Yetersiz</span>` : `+${r.additional_stations_for_target}`;
        const path = r.additional_stations_path;

        let pathCell;
        if (!path || path.length === 0) {
            pathCell = html`<span class="opacity-50">—</span>`;
        } else {
            const steps = path.map((name, idx) => html`<span class="badge bg-secondary me-1 mb-1">${idx + 1}. ${name}</span>`);
            pathCell = html`<div class="station-steps">${steps}</div>`;
        }

        body.innerHTML += html`
            <tr>
                <td>${r.num_satellites}</td>
                <td>${r.num_stations}</td>
                <td>${Math.round(r.demand_minutes).toLocaleString()}</td>
                <td class="text-info">${Math.round(r.delivered_minutes).toLocaleString()}</td>
                <td class="text-warning">%${r.unmet_pct.toFixed(1)}</td>
                <td>${extra}</td>
                <td>${pathCell}</td>
            </tr>`;
    });
}

function renderGroundScenarioChart(results) {
    const canvas = document.getElementById('gsScenarioChart');
    if (!canvas) return;

    const satCounts = [...new Set(results.map(r => r.num_satellites))].sort((a, b) => a - b);
    const stationCounts = [...new Set(results.map(r => r.num_stations))].sort((a, b) => a - b);

    const datasets = stationCounts.map((stationCount, idx) => ({
        label: `${stationCount} İstasyon`,
        data: satCounts.map(satCount => {
            const match = results.find(r => r.num_satellites === satCount && r.num_stations === stationCount);
            return match ? match.unmet_pct : null;
        }),
        backgroundColor: SERIES_COLORS[idx % SERIES_COLORS.length],
        borderColor: SERIES_COLORS[idx % SERIES_COLORS.length],
        borderWidth: 1
    }));

    scenarioChart?.destroy();
    scenarioChart = new Chart(canvas, {
        type: 'bar',
        data: { labels: satCounts.map(c => `${c} Uydu`), datasets },
        options: chartOptions(chartAxis(''), chartAxis('Karşılanamayan İhtiyaç (%)')),
    });
}

registerJob('ground-scenario', {
    label: 'Yer istasyonu senaryosu',
    done: result => { renderGroundScenarioStats(result); return 'Yer istasyonu senaryosu hazır.'; },
});

registerJob('ground-scenario-grid', {
    label: 'Senaryo karşılaştırması',
    done: results => {
        renderGroundScenarioTable(results);
        renderGroundScenarioChart(results);
        return 'Senaryo karşılaştırması hazır.';
    },
});

onSectionShown('ground-scheduling', () => {
    if (gsMap) setTimeout(() => gsMap.invalidateSize(), 200);
    else initGroundStationMap();
});
