import { apiJson } from '../api.js';
import { createMap } from '../base_map.js';
import { formatNumber, html } from '../format.js';
import { visibilityOutline } from '../geodesy.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown } from '../navigation.js';
import { showError } from '../ui.js';

// Reference orbit and lowest usable elevation, as in ground_scheduling_config.py.
const REFERENCE_ALTITUDE_KM = 525;
const MIN_ELEVATION_DEG = 10;
const OVERVIEW_ZOOM = 2;
const COLORS = { used: '#ffc24d', suggested: '#8fc79a', idle: '#888888' };

const $ = id => document.getElementById(id);
const form = $('gs-form');
let map = null;
let markers = null;
let stations = [];

async function openMap() {
    if (map) {
        map.invalidateSize();
        return;
    }
    map = createMap('gs-map', [25, 15]);
    markers = L.layerGroup().addTo(map);
    try {
        stations = await apiJson('/ground-scheduling/candidate-stations');
        form.stations.max = stations.length;
        showStations();
    } catch (e) {
        showError('Yer istasyonları yüklenemedi', e);
    }
}

/** Shows the first stations of the pool as in use, and the given ones as suggestions in their order. */
function showStations(suggested = []) {
    markers.clearLayers();
    const shown = [];
    stations.forEach(({ name, lat_deg: lat, lon_deg: lon }, i) => {
        const order = suggested.indexOf(name) + 1;
        const role = i < form.stations.valueAsNumber ? 'used' : order ? 'suggested' : 'idle';
        const color = COLORS[role];
        if (role !== 'idle') {
            shown.push([lat, lon]);
            L.polygon(visibilityOutline(lat, lon, REFERENCE_ALTITUDE_KM, MIN_ELEVATION_DEG), {
                color, weight: 1, fillOpacity: 0.12, interactive: false, smoothFactor: 0.2,
            }).addTo(markers);
        }
        L.circleMarker([lat, lon], { radius: 5, color: '#030405', weight: 2, fillColor: color, fillOpacity: 1 })
            .bindTooltip(order ? `${order}. ${name}` : name, {
                permanent: role !== 'idle', direction: 'right', offset: [7, 0], className: 'map-name',
            }).addTo(markers);
    });
    map.fitBounds(shown, { padding: [90, 90], maxZoom: OVERVIEW_ZOOM });
}

const percent = value => `%${formatNumber(value)}`;
const minutes = value => `${formatNumber(value)} dk`;

/** Names the extra stations that halve the gap, or says why there are none. */
function describeExtra({ additional_stations_for_target: count, additional_stations_path: path }) {
    if (count === 0) return 'Ek istasyon gerekmiyor.';
    if (count === null) return path ? `Sıradaki en iyi ${path.length} aday eklense bile açık yarıya inmiyor.` : 'Eklenecek aday kalmadı.';
    return `Açığı yarıya indirmek için ${count} istasyon ekleyin:`;
}

function renderScenario(result) {
    const share = value => value / result.demand_minutes * 100;
    const parts = [
        ['delivered', 'Karşılanan', result.delivered_minutes],
        ['out-of-view', 'Uyduyu gören istasyon yok', result.out_of_view_minutes],
        ['busy', 'İstasyonlar başka uyduyla meşgul', result.stations_busy_minutes],
    ];
    const reachesTarget = result.additional_stations_for_target > 0;
    $('gs-result').innerHTML = html`
        <p class="big-number">${percent(share(result.delivered_minutes))}</p>
        <p>${formatNumber(result.actual_satellites_used)} uydunun toplam ${minutes(result.demand_minutes)} temas ihtiyacından
            ${formatNumber(result.num_stations)} istasyonla karşılanabilen pay.</p>
        <div class="share-bar" role="img" aria-label="Temas ihtiyacının dağılımı">
            ${parts.map(([key, , value]) => html`<i class="${key}" style="width: ${share(value)}%"></i>`)}</div>
        <dl class="facts share-legend">${parts.map(([key, label, value]) => html`
            <dt><i class="${key}"></i>${label}</dt><dd>${minutes(value)}</dd>`)}</dl>
        <p>${describeExtra(result)}</p>
        ${reachesTarget ? html`<ol>${result.additional_stations_path.map(name => html`<li>${name}</li>`)}</ol>` : ''}`;
    form.stations.value = result.num_stations;
    showStations(reachesTarget ? result.additional_stations_path : []);
}

/** Unmet share for every fleet size (row) and number of stations (column). */
function renderGrid(results) {
    const values = key => [...new Set(results.map(result => result[key]))].sort((a, b) => a - b);
    const stationCounts = values('num_stations');
    const cell = result => {
        const { additional_stations_for_target: count, additional_stations_path: path } = result;
        const extra = count === 0 ? 'ek istasyon gerekmiyor'
            : count === null ? 'adaylar yetmiyor' : `+${count}: ${path.join(', ')}`;
        return html`<td style="--share: ${result.unmet_pct / 100}"><b>${percent(result.unmet_pct)}</b><small>${extra}</small></td>`;
    };
    $('gs-grid').innerHTML = html`
        <table class="scenario-grid">
            <thead><tr><td></td>${stationCounts.map(count => html`<th scope="col">${count} istasyon</th>`)}</tr></thead>
            <tbody>${values('num_satellites').map(satellites => html`
                <tr><th scope="row">${satellites} uydu</th>${stationCounts.map(count => cell(
                    results.find(result => result.num_satellites === satellites && result.num_stations === count)))}</tr>`)}</tbody>
        </table>`;
}

const sharedParameters = () => ({
    duration_hours: form.hours.valueAsNumber,
    contact_minutes_per_day: form.contact.valueAsNumber,
});

export function runGroundScenario() {
    if (!form.reportValidity()) return;
    return startJob('/ground-scheduling/scenario', {
        num_satellites: form.satellites.valueAsNumber,
        num_stations: form.stations.valueAsNumber,
        ...sharedParameters(),
    });
}

export function runGroundScenarioGrid() {
    if (!form.reportValidity()) return;
    return startJob('/ground-scheduling/scenarios', sharedParameters());
}

registerJob('ground-scenario', {
    label: 'İstasyon hesabı',
    done: result => { renderScenario(result); return 'İstasyon hesabı hazır.'; },
});

registerJob('ground-scenario-grid', {
    label: 'Büyüme karşılaştırması',
    done: results => { renderGrid(results); return 'Büyüme karşılaştırması hazır.'; },
});

form.addEventListener('submit', event => {
    event.preventDefault();
    runGroundScenario();
});
form.stations.addEventListener('input', () => {
    if (form.stations.validity.valid) showStations();
});
onSectionShown('ground-scheduling', openMap);
