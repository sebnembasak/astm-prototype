import { apiJson } from '../api.js';
import { createMap } from '../base_map.js';
import { formatUtcTime, html } from '../format.js';
import { onSectionShown, showSection } from '../navigation.js';
import { NEON_COLORS, showError, showLoading, showNotice } from '../ui.js';

const PATH_RETRY_MS = 30000;

let map;
let activeLayers = {};
let searchTimeout;
let realtimeInterval = null;
let colorCounter = 0;

export function initMap() {
    map = createMap('map', [20, 0]);

    document.getElementById('map-sat-search').addEventListener('input', (e) => {
        clearTimeout(searchTimeout);
        const query = e.target.value;
        if (query.length < 2) {
            document.getElementById('search-results').style.display = 'none';
            return;
        }
        searchTimeout = setTimeout(async () => {
            try {
                const data = await apiJson(`/tle/search?q=${encodeURIComponent(query)}&limit=8`);
                renderMapSearchResults(data.items);
            } catch (e) {
                showError('Arama yapılamadı', e);
            }
        }, 300);
    });
}

function updateMapLiveBadge() {
    const badge = document.getElementById('map-live-badge');
    if (!badge) return;
    if (realtimeInterval && Object.keys(activeLayers).length > 0) {
        badge.textContent = '● CANLI TAKİP';
        badge.className = 'badge bg-danger bg-opacity-25 text-danger border border-danger';
    } else {
        badge.textContent = 'Henüz uydu eklenmedi';
        badge.className = 'badge bg-secondary';
    }
}

function startRealtimeTracking() {
    if (realtimeInterval) return;
    realtimeInterval = setInterval(() => {
        const now = Date.now();
        Object.entries(activeLayers).forEach(([id, layer]) => {
            if (!layer.pathData || !layer.marker) return;
            const data = layer.pathData;

            // Fetch the next track segment shortly before the current one runs out;
            // `refreshing` prevents duplicate requests.
            const lastTime = new Date(data[data.length - 1].time).getTime();
            if (!layer.refreshing && now >= lastTime - 10000 && now >= (layer.retryAt ?? 0)) {
                refreshSatellitePath(id);
            }

            let i = 0;
            for (; i < data.length - 1; i++) {
                if (new Date(data[i + 1].time).getTime() >= now) break;
            }
            const p0 = data[i];
            const p1 = data[Math.min(i + 1, data.length - 1)];

            const t0 = new Date(p0.time).getTime();
            const t1 = new Date(p1.time).getTime();
            const frac = t1 > t0 ? Math.min((now - t0) / (t1 - t0), 1) : 0;

            const lat = p0.lat + frac * (p1.lat - p0.lat);
            const lon = p0.lon + frac * (p1.lon - p0.lon);
            const alt = p0.alt_km + frac * (p1.alt_km - p0.alt_km);

            layer.marker.setLatLng([lat, lon]);
            layer.marker.setPopupContent(html`<strong>${layer.meta.sat_name}</strong><br>
                Anlık: ${lat.toFixed(3)}°, ${lon.toFixed(3)}°<br>
                Yükseklik: ${alt.toFixed(1)} km<br>
                <span class="text-muted" style="font-size:0.8em">${formatUtcTime(now)} UTC</span>`.toString());
        });
    }, 1000);
    updateMapLiveBadge();
}

function stopRealtimeTracking() {
    if (realtimeInterval) { clearInterval(realtimeInterval); realtimeInterval = null; }
    updateMapLiveBadge();
}

function renderMapSearchResults(data) {
    const container = document.getElementById('search-results');
    container.innerHTML = '';
    if(data.length === 0) { container.style.display = 'none'; return; }

    data.slice(0, 8).forEach(sat => {
        const div = document.createElement('div');
        div.className = 'search-item';
        div.innerHTML = html`<i class="fas fa-satellite me-2"></i><strong>${sat.sat_name}</strong> <small class="ms-1 opacity-50">(${sat.norad_id})</small>`;
        div.onclick = () => {
            addSatelliteToMap(sat.norad_id, sat.sat_name);
            container.style.display = 'none';
            document.getElementById('map-sat-search').value = '';
        };
        container.appendChild(div);
    });
    container.style.display = 'block';
}

function fetchOrbitPath(id) {
    return apiJson(`/orbit/propagate/${id}?duration_minutes=100&step_seconds=10`);
}

function buildOrbitSegments(pathData) {
    const latlngs = pathData.map(p => [p.lat, p.lon]);

    // Split the track at the antimeridian so Leaflet does not draw a line
    // across the whole map between ±180° neighbours.
    const segments = [[latlngs[0]]];
    for (let i = 1; i < latlngs.length; i++) {
        const prevLon = latlngs[i - 1][1];
        const currLon = latlngs[i][1];
        if (Math.abs(currLon - prevLon) > 180) {
            segments.push([]);
        }
        segments[segments.length - 1].push(latlngs[i]);
    }
    return segments;
}

async function refreshSatellitePath(id) {
    const layer = activeLayers[id];
    if (!layer || layer.refreshing) return;
    layer.refreshing = true;
    try {
        const pathData = await fetchOrbitPath(id);
        if (activeLayers[id] !== layer) return;  // Removed in the meantime.
        layer.pathData = pathData;
        if (layer.isGeo) return;  // The ring is not a track.

        const newPolyline = L.polyline(buildOrbitSegments(pathData), {
            color: layer.color,
            weight: 3,
            opacity: 0.8,
            smoothFactor: 1
        }).addTo(map);
        map.removeLayer(layer.polyline);
        layer.polyline = newPolyline;
    } catch (e) {
        layer.retryAt = Date.now() + PATH_RETRY_MS;
        showError(`${layer.meta.sat_name} yörüngesi yenilenemedi`, e);
    } finally {
        layer.refreshing = false;
    }
}

async function addSatelliteToMap(id, name, forcedColor = null) {
    if(activeLayers[id]) {
        showNotice(`${name} zaten haritada.`, 'failed');
        return;
    }

    showLoading(true, "Yörünge hesaplanıyor...");
    try {
        const color = forcedColor || NEON_COLORS[colorCounter % NEON_COLORS.length];
        colorCounter++;

        const meta = await apiJson(`/tle/${id}`);

        const pathData = await fetchOrbitPath(id);
        const latlngs = pathData.map(p => [p.lat, p.lon]);
        const currentPt = latlngs[0];
        const currentData = pathData[0];

        // GEO objects barely move within the window: show a marker and a global
        // view instead of a track, since fitBounds on a near-zero box zooms past
        // the tile range and renders a black map.
        const isGeo = currentData.alt_km > 33000;

        let polyline;
        if (isGeo) {
            // Symbolic ring to keep the position visible; not an orbit.
            polyline = L.circle(currentPt, {
                radius: 200000,
                color: color,
                weight: 2,
                opacity: 0.7,
                fill: false,
                dashArray: '6 4'
            }).addTo(map);
        } else {
            polyline = L.polyline(buildOrbitSegments(pathData), {
                color: color,
                weight: 3,
                opacity: 0.8,
                smoothFactor: 1
            }).addTo(map);
        }

        const icon = L.divIcon({
            className: 'custom-icon',
            html: `<div style="width:14px;height:14px;background:${color};border-radius:50%;box-shadow:0 0 12px ${color};border:2px solid white;animation:pulse 1.5s infinite;"></div>`,
            iconSize: [14, 14]
        });
        const geoNote = isGeo ? html`<br><span style="color:#a78bfa;font-size:0.8em">♦ Jeostasyon — yer izine sabit</span>` : '';
        const marker = L.marker(currentPt, {icon: icon}).addTo(map)
            .bindPopup(html`<strong>${name}</strong><br>
                Anlık: ${currentPt[0].toFixed(3)}°, ${currentPt[1].toFixed(3)}°<br>
                Yükseklik: ${currentData.alt_km.toFixed(1)} km${geoNote}
                <br><span class="text-muted" style="font-size:0.8em">${formatUtcTime(currentData.time)} UTC</span>`.toString());

        activeLayers[id] = { polyline, marker, color, meta, pathData, isGeo };
        updateActiveSatList();

        if (isGeo) {
            map.setView(currentPt, 2);
        } else {
            const bounds = polyline.getBounds ? polyline.getBounds() : null;
            if (bounds && bounds.isValid()) {
                const latSpan = bounds.getNorth() - bounds.getSouth();
                const lonSpan = bounds.getEast() - bounds.getWest();
                if (latSpan < 5 && lonSpan < 5) {
                    // Degenerate bounds would zoom beyond the tile range.
                    map.setView(currentPt, 4);
                } else {
                    map.fitBounds(bounds, {padding: [50, 50]});
                }
            }
        }

        showSatDetails(id);
        startRealtimeTracking();

    } catch (e) {
        showError(`${name} haritaya eklenemedi`, e);
    } finally {
        showLoading(false);
    }
}

function removeSatellite(id) {
    if(activeLayers[id]) {
        map.removeLayer(activeLayers[id].polyline);
        map.removeLayer(activeLayers[id].marker);
        delete activeLayers[id];
        updateActiveSatList();
        document.getElementById('sat-details-panel').classList.add('d-none');
        if (Object.keys(activeLayers).length === 0) stopRealtimeTracking();
    }
}

export function clearMap() {
    stopRealtimeTracking();
    colorCounter = 0;
    Object.keys(activeLayers).forEach(id => removeSatellite(id));
    map.eachLayer(layer => {
        if (layer instanceof L.Marker || layer instanceof L.Polyline) {
           if(!layer._tiles) map.removeLayer(layer);
        }
    });
    activeLayers = {};
    updateActiveSatList();
}

function updateActiveSatList() {
    const list = document.getElementById('active-sat-list');
    const ids = Object.keys(activeLayers);

    if(ids.length === 0) {
        list.innerHTML = `<div class="text-center small mt-4"><i class="fas fa-satellite fa-2x mb-2 opacity-25"></i><br>Henüz bir uydu seçilmedi.</div>`;
        return;
    }

    list.innerHTML = '';
    ids.forEach(id => {
        const sat = activeLayers[id];
        const div = document.createElement('div');
        div.className = 'active-sat-item animate__animated animate__fadeIn';
        div.style.borderLeftColor = sat.color;
        div.innerHTML = html`
            <div class="active-sat-select" style="cursor:pointer; flex-grow:1;">
                <span class="sat-color-dot" style="color:${sat.color}"></span>
                <span class="fw-bold small">${sat.meta.sat_name}</span>
                <small class="ms-2">${id}</small>
            </div>
            <button class="btn btn-sm btn-link text-secondary p-0 active-sat-remove"><i class="fas fa-times"></i></button>
        `;
        div.querySelector('.active-sat-select').addEventListener('click', () => showSatDetails(id));
        div.querySelector('.active-sat-remove').addEventListener('click', () => removeSatellite(id));
        list.appendChild(div);
    });
}

function showSatDetails(id) {
    const sat = activeLayers[id];
    if(!sat) return;

    const panel = document.getElementById('sat-details-panel');
    panel.classList.remove('d-none');
    panel.classList.add('animate__animated', 'animate__fadeInUp');

    document.getElementById('detail-name').innerText = sat.meta.sat_name;
    document.getElementById('detail-name').style.color = sat.color;
    document.getElementById('detail-id').innerText = sat.meta.norad_id;
    document.getElementById('detail-tle').innerText = `${sat.meta.line1}\n${sat.meta.line2}`;
}

export async function visualizeConjunction(sat1Id, sat1Name, sat2Id, sat2Name, tcaStr) {
    showSection('map-view');

    clearMap();
    showLoading(true, "Çarpışma Senaryosu Oluşturuluyor...");

    try {
        await addSatelliteToMap(sat1Id, sat1Name, '#00f3ff');
        await addSatelliteToMap(sat2Id, sat2Name, '#ff0055');
        if (!activeLayers[sat1Id] || !activeLayers[sat2Id]) return;  // The failure is already shown.
        const tcaTime = new Date(tcaStr).getTime();

        const sat1Data = activeLayers[sat1Id].pathData;
        let closestPoint = null;
        let minDiff = Infinity;

        sat1Data.forEach(p => {
            const pTime = new Date(p.time).getTime();
            const diff = Math.abs(pTime - tcaTime);
            if(diff < minDiff) {
                minDiff = diff;
                closestPoint = p;
            }
        });

        if(closestPoint) {
            const dangerIcon = L.divIcon({
                className: 'pulsating-marker',
                iconSize: [20, 20]
            });

            L.marker([closestPoint.lat, closestPoint.lon], {icon: dangerIcon}).addTo(map)
                .bindPopup(`<strong class="text-danger">TAHMİNİ ÇARPIŞMA NOKTASI</strong><br>TCA: ${formatUtcTime(tcaStr)} UTC`)
                .openPopup();

            map.setView([closestPoint.lat, closestPoint.lon], 4);
        }

    } catch (e) {
        showError('Yakınlaşma haritada gösterilemedi', e);
    } finally {
        showLoading(false);
    }
}

export function goToMapWithSat(id, name) {
    showSection('map-view');
    clearMap();
    addSatelliteToMap(id, name);
}

onSectionShown('map-view', () => setTimeout(() => map.invalidateSize(), 200));
