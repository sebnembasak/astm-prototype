import { apiJson } from '../api.js';
import { nightOutline } from '../astronomy.js';
import { createMap } from '../base_map.js';
import { formatAge, formatNumber, formatPosition, formatUtcDateTime, html } from '../format.js';
import { onSectionShown, showSection } from '../navigation.js';
import { onSearch, SERIES_COLORS, showError } from '../ui.js';

const MIN_QUERY_LENGTH = 2;
const SUGGESTIONS = 8;
const TRACK_POINTS = 600;
const MAX_TRACK_MINUTES = 1440;  // Limit of the API
const MAX_TLE_AGE_MS = 3 * 86400000;
const REFRESH_BEFORE_MS = 10000;
const RETRY_MS = 30000;
const NIGHT_UPDATE_MS = 60000;
const PANEL_WIDTH_PX = 380;
const NARROW_PX = 800;
const CLOSE_ZOOM = 4;
const SMOOTH_FACTOR = 0.2;  // Leaflet's default of 1 leaves visible corners in the curves.

const list = document.getElementById('map-satellites');
const suggestions = document.getElementById('map-suggestions');
const search = document.getElementById('map-sat-search');
const tracked = new Map();  // By NORAD id
let map;
let night;
let nextColor = 0;

/** Track points from now over one revolution, with times in ms. */
async function fetchTrack({ norad_id: noradId, period_min: period }) {
    const minutes = Math.min(Math.ceil(period), MAX_TRACK_MINUTES);
    const step = Math.max(1, Math.round(minutes * 60 / TRACK_POINTS));
    const points = await apiJson(`/orbit/propagate/${noradId}?duration_minutes=${minutes}&step_seconds=${step}`);
    return points.map(({ time, lat, lon, alt_km: altitude }) => ({ time: Date.parse(time), lat, lon, altitude }));
}

/** Track as lines that end at the edges of the map instead of crossing it from side to side. */
function trackLines(points) {
    const lines = [[]];
    points.forEach(({ lat, lon }, i) => {
        const previous = points[i - 1];
        if (previous && Math.abs(lon - previous.lon) > 180) {
            const edge = previous.lon > 0 ? 180 : -180;
            const unwrapped = lon + 2 * edge;
            const crossing = previous.lat + (lat - previous.lat) * (edge - previous.lon) / (unwrapped - previous.lon);
            lines.at(-1).push([crossing, edge]);
            lines.push([[crossing, -edge]]);
        }
        lines.at(-1).push([lat, lon]);
    });
    return lines;
}

function interpolate(points, time) {
    const after = points.findIndex(point => point.time >= time);
    if (after === 0) return points[0];
    if (after < 0) return points.at(-1);
    const [from, to] = [points[after - 1], points[after]];
    const fraction = (time - from.time) / (to.time - from.time);
    const turn = ((to.lon - from.lon + 540) % 360) - 180;  // The short way round
    return {
        lat: from.lat + fraction * (to.lat - from.lat),
        lon: ((from.lon + fraction * turn + 540) % 360) - 180,
        altitude: from.altitude + fraction * (to.altitude - from.altitude),
    };
}

async function addSatellite(noradId, name) {
    if (tracked.has(noradId)) {
        focus(noradId);
        return;
    }
    const entry = { color: SERIES_COLORS[nextColor++ % SERIES_COLORS.length] };
    tracked.set(noradId, entry);  // Reserved, so that a second click does not add it twice.
    try {
        entry.satellite = await apiJson(`/tle/${noradId}`);
        entry.points = await fetchTrack(entry.satellite);
        if (tracked.get(noradId) !== entry) return;
        entry.line = L.polyline(trackLines(entry.points), {
            color: entry.color, weight: 2, smoothFactor: SMOOTH_FACTOR,
        }).addTo(map);
        entry.marker = L.circleMarker([0, 0], {
            radius: 6, color: '#030405', weight: 2, fillColor: entry.color, fillOpacity: 1,
        }).bindTooltip(name, { permanent: true, direction: 'right', offset: [8, 0], className: 'map-name' }).addTo(map);
        addToList(entry);
        updatePositions();
        focus(noradId);
    } catch (e) {
        if (tracked.get(noradId) === entry) tracked.delete(noradId);
        showError(`${name} haritaya eklenemedi`, e);
    }
}

function addToList(entry) {
    const { satellite } = entry;
    const isOld = Date.now() - Date.parse(satellite.epoch) > MAX_TLE_AGE_MS;
    entry.item = document.createElement('li');
    entry.item.style.borderColor = entry.color;
    entry.item.innerHTML = html`
        <button type="button" class="row-button" data-map-action="focus">${satellite.sat_name}</button>
        <button type="button" class="remove" data-map-action="remove" aria-label="${satellite.sat_name} uydusunu kaldır">×</button>
        <span class="live"></span>
        ${isOld ? html`<span class="data-age">TLE ${formatAge(satellite.epoch)} eski, yeri güvenilir değil.</span>` : ''}
        <details><summary>TLE</summary><pre>${satellite.line1}\n${satellite.line2}</pre></details>`;
    entry.item.dataset.id = satellite.norad_id;
    list.append(entry.item);
    showEmptyHint();
}

function showEmptyHint() {
    document.getElementById('map-empty').hidden = tracked.size > 0;
}

function focus(noradId) {
    const { line, marker } = tracked.get(noradId);
    if (!line) return;
    const bounds = line.getBounds();
    const isPoint = bounds.getNorth() - bounds.getSouth() < 5 && bounds.getEast() - bounds.getWest() < 5;
    const left = map.getSize().x > NARROW_PX ? PANEL_WIDTH_PX : 20;
    // A geostationary track is almost a point; fitting it would zoom in to street level.
    if (isPoint) map.setView(marker.getLatLng(), CLOSE_ZOOM);
    else map.fitBounds(bounds, { paddingTopLeft: [left, 20], paddingBottomRight: [20, 20] });
}

function remove(noradId) {
    const entry = tracked.get(noradId);
    tracked.delete(noradId);
    entry.line?.remove();
    entry.marker?.remove();
    entry.item?.remove();
    showEmptyHint();
}

export function clearMap() {
    [...tracked.keys()].forEach(remove);
    nextColor = 0;
}

async function extendTrack(entry) {
    entry.isLoading = true;
    try {
        entry.points = await fetchTrack(entry.satellite);
        entry.line.setLatLngs(trackLines(entry.points));
    } catch (e) {
        entry.retryAt = Date.now() + RETRY_MS;
        showError(`${entry.satellite.sat_name} yörüngesi yenilenemedi`, e);
    } finally {
        entry.isLoading = false;
    }
}

function updatePositions() {
    const now = Date.now();
    document.getElementById('map-clock').textContent = `${formatUtcDateTime(now)} UTC`;
    for (const entry of tracked.values()) {
        if (!entry.item) continue;
        const { lat, lon, altitude } = interpolate(entry.points, now);
        entry.marker.setLatLng([lat, lon]);
        entry.item.querySelector('.live').textContent =
            `${formatPosition(lat, lon)} · ${formatNumber(altitude)} km yükseklikte`;
        const isEnding = now > entry.points.at(-1).time - REFRESH_BEFORE_MS;
        if (isEnding && !entry.isLoading && now >= (entry.retryAt ?? 0)) extendTrack(entry);
    }
}

function updateNight() {
    // Three worlds wide, because the map repeats when it is zoomed out.
    night.setLatLngs(nightOutline(Date.now(), -540, 540));
}

async function suggest(query) {
    if (query.length < MIN_QUERY_LENGTH) {
        suggestions.replaceChildren();
        return;
    }
    try {
        const { items } = await apiJson(`/tle/search?q=${encodeURIComponent(query)}&limit=${SUGGESTIONS}`);
        if (search.value.trim() !== query) return;
        suggestions.innerHTML = items.length
            ? html`${items.map(({ norad_id: id, sat_name: name }) => html`
                <button type="button" data-id="${id}" data-name="${name}">${name} <small>${id}</small></button>`)}`
            : html`<p>"${query}" için uydu bulunamadı.</p>`;
    } catch (e) {
        showError('Arama yapılamadı', e);
    }
}

export function initMap() {
    map = createMap('map', [20, 0]);
    night = L.polygon([], {
        stroke: false, fillColor: '#000', fillOpacity: 0.45, interactive: false, smoothFactor: SMOOTH_FACTOR,
    }).addTo(map);
    updateNight();
    setInterval(updateNight, NIGHT_UPDATE_MS);
    setInterval(updatePositions, 1000);

    onSearch('map-sat-search', suggest);
    suggestions.addEventListener('click', event => {
        const button = event.target.closest('button');
        if (!button) return;
        search.value = '';
        suggestions.replaceChildren();
        addSatellite(Number(button.dataset.id), button.dataset.name);
    });
    list.addEventListener('click', event => {
        const action = event.target.closest('[data-map-action]')?.dataset.mapAction;
        if (!action) return;
        const noradId = Number(event.target.closest('li').dataset.id);
        if (action === 'remove') remove(noradId);
        else focus(noradId);
    });
    onSectionShown('map-view', () => map.invalidateSize());
}

/** Opens the map with one satellite on it. */
export function goToMapWithSat(noradId, name) {
    showSection('map-view');
    clearMap();
    addSatellite(noradId, name);
}
