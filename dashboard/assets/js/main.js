        const PAGE_LIMIT = 50;
        // Collision probabilities at which operators usually act on, or keep watching, an encounter.
        const PC_ACTION = 1e-4;
        const PC_WATCH = 1e-7;
        const API_KEY_HEADER = 'X-API-Key';
        const API_KEY_STORAGE = 'astm.apiKey';
        const JOBS_STORAGE = 'astm.jobs';
        const JOB_POLL_MS = 1000;
        const NOTICE_MS = 10000;

        const HTML_ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

        /** Escapes a value for HTML text or a quoted attribute; null and undefined become ''. */
        function escapeHtml(value) {
            return String(value ?? '').replace(/[&<>"']/g, ch => HTML_ESCAPES[ch]);
        }

        /** Markup produced by `html`, inserted into other templates without being escaped again. */
        class SafeHtml {
            constructor(markup) { this.markup = markup; }
            toString() { return this.markup; }
        }

        /**
         * Tagged template for markup: every interpolated value is escaped unless it is itself
         * the result of `html`. Arrays are rendered item by item.
         */
        function html(strings, ...values) {
            const render = value => value instanceof SafeHtml ? value.markup
                : Array.isArray(value) ? value.map(render).join('')
                : escapeHtml(value);
            return new SafeHtml(strings.reduce(
                (out, part, i) => out + part + (i < values.length ? render(values[i]) : ''), ''));
        }

        /** Collision probability in scientific notation, as markup. */
        function formatProbability(value) {
            if (value === null) return '—';
            if (value < 1e-10) return html`&lt;10<sup>-10</sup>`;
            const [mantissa, exponent] = value.toExponential(1).split('e');
            return html`${mantissa.replace('.', ',')}×10<sup>${exponent}</sup>`;
        }

        /** Timestamps are shown in UTC everywhere; the caller labels them as such. */
        function formatUtcDateTime(value) {
            return new Date(value).toLocaleString('tr-TR', { timeZone: 'UTC' });
        }

        function formatUtcTime(value) {
            return new Date(value).toLocaleTimeString('tr-TR', { timeZone: 'UTC' });
        }

        let alertCurrentPage = 1;
        let maneuverCurrentPage = 1;

        /** Renders a pagination control into the given container. */
        function renderPagination(containerId, page, pages, total, onPage) {
            const el = document.getElementById(containerId);
            if (!el) return;

            el.style.cssText = [
                'display:flex', 'justify-content:space-between', 'align-items:center',
                'padding:10px 2px 0', 'border-top:1px solid rgba(255,255,255,0.07)',
                'margin-top:6px'
            ].join(';');

            el.onclick = event => {
                const button = event.target.closest('button[data-page]');
                if (button && !button.disabled) onPage(Number(button.dataset.page));
            };

            if (pages <= 1) {
                el.innerHTML = html`<small style="color:rgba(255,255,255,0.35);font-size:12px">${total.toLocaleString()} kayıt</small><span></span>`;
                return;
            }

            // Always show the first and last page plus the current page ±2.
            const visible = new Set([1, pages]);
            for (let i = Math.max(1, page - 2); i <= Math.min(pages, page + 2); i++) visible.add(i);
            const sorted = [...visible].sort((a, b) => a - b);

            const btnStyle = (active, disabled) => [
                'min-width:30px', 'height:26px', 'padding:0 6px',
                'border-radius:5px', 'font-size:12px', 'cursor:' + (disabled ? 'default' : 'pointer'),
                'transition:all 0.15s', 'margin:0 2px', 'border:1px solid',
                active
                    ? 'border-color:#00f3ff;background:rgba(0,243,255,0.15);color:#00f3ff'
                    : disabled
                        ? 'border-color:rgba(255,255,255,0.08);background:transparent;color:rgba(255,255,255,0.2)'
                        : 'border-color:rgba(255,255,255,0.12);background:transparent;color:rgba(255,255,255,0.6)',
            ].join(';');

            const pageButton = (label, targetPage, active, disabled) =>
                html`<button data-page="${targetPage}" ${disabled ? html`disabled` : ''}
                    style="${btnStyle(active, disabled)}">${label}</button>`;

            const inner = [pageButton('‹', page - 1, false, page === 1)];
            let prev = 0;
            for (const p of sorted) {
                if (prev && p - prev > 1)
                    inner.push(html`<span style="color:rgba(255,255,255,0.25);padding:0 3px;font-size:12px">…</span>`);
                inner.push(pageButton(p, p, p === page, p === page));
                prev = p;
            }
            inner.push(pageButton('›', page + 1, false, page === pages));

            el.innerHTML = html`
                <small style="color:rgba(255,255,255,0.35);font-size:12px">
                    ${total.toLocaleString()} kayıt &nbsp;·&nbsp; sayfa ${page} / ${pages}
                </small>
                <div style="display:flex;align-items:center">${inner}</div>
            `;
        }

        const NEON_COLORS = [
            '#00f3ff',
            '#bc13fe',
            '#0aff60',
            '#ffae00',
            '#ff0055',
            '#ffff00'
        ];

        let map;
        let gsMap;
        let activeLayers = {};
        let selectedAlert = null;
        let searchTimeout;
        let realtimeInterval = null;
        let colorCounter = 0;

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
                    if (!layer.refreshing && now >= lastTime - 10000) {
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

        document.addEventListener('DOMContentLoaded', () => {
            initMap();
            loadAppVersion();
            loadDashboardStats();
            loadSatellites();
            resumeJobs();

            // Bootstrap does not initialise tooltips automatically.
            document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(el => new bootstrap.Tooltip(el));
        });

        function showSection(id, btn) {
            document.querySelectorAll('.content-section').forEach(el => el.classList.add('d-none'));
            document.getElementById(id).classList.remove('d-none');

            if(btn) {
                document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
                btn.classList.add('active');
            }

            if(id === 'conjunctions') loadAlerts();
            if(id === 'map-view' && map) setTimeout(() => map.invalidateSize(), 200);
            if(id === 'ssa-panel') {
                fetchAndRenderSSAResults();
                renderSpaceRegimeHeatmap();
                checkSSAClassificationStatus();
            }
            if(id === 'maneuver-detection') loadManeuverEvents();
            if(id === 'ground-scheduling') {
                if (!gsMap) initGroundStationMap();
                else setTimeout(() => gsMap.invalidateSize(), 200);
            }
        }

        function showLoading(show, text="İşleniyor...") {
            const el = document.getElementById('loadingOverlay');
            document.getElementById('loadingText').innerText = text;
            el.style.display = show ? 'flex' : 'none';
        }

        /** Asks the operator for the API key; resolves to null when cancelled. */
        function requestApiKey(message) {
            return new Promise(resolve => {
                const modalEl = document.getElementById('apiKeyModal');
                const form = document.getElementById('apiKeyForm');
                const input = document.getElementById('apiKeyInput');
                const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
                let key = null;

                const onSubmit = event => {
                    event.preventDefault();
                    key = input.value.trim() || null;
                    modal.hide();
                };

                document.getElementById('apiKeyMessage').textContent = message;
                input.value = '';
                form.addEventListener('submit', onSubmit);
                modalEl.addEventListener('shown.bs.modal', () => input.focus(), { once: true });
                modalEl.addEventListener('hidden.bs.modal', () => {
                    form.removeEventListener('submit', onSubmit);
                    resolve(key);
                }, { once: true });
                modal.show();
            });
        }

        /** Error answer of the API; its message can be shown to the user. */
        class ApiError extends Error {
            constructor(message, status) {
                super(message);
                this.status = status;
            }
        }

        /** Calls the API and returns the response; throws an Error with a readable message on any failure. */
        async function apiFetch(path, options) {
            let res;
            try {
                res = await fetch(path, options);
            } catch (e) {
                throw new Error('Sunucuya ulaşılamadı.', { cause: e });
            }
            if (!res.ok) {
                const body = await res.json().catch(() => ({}));
                // Validation errors carry a list instead of a message.
                const message = typeof body.detail === 'string' ? body.detail : `Sunucu isteği reddetti (${res.status}).`;
                throw new ApiError(message, res.status);
            }
            return res;
        }

        async function apiJson(path, options) {
            return (await apiFetch(path, options)).json();
        }

        /**
         * Calls a protected endpoint with the session's API key and returns the JSON body.
         * Prompts for the key when none is stored or the server rejects it.
         */
        async function authorizedJson(path, options = {}) {
            let message = 'Bu işlem için API anahtarı gerekiyor.';
            for (;;) {
                let key = sessionStorage.getItem(API_KEY_STORAGE);
                if (!key) {
                    key = await requestApiKey(message);
                    if (!key) throw new Error('API anahtarı girilmedi.');
                    sessionStorage.setItem(API_KEY_STORAGE, key);
                }

                try {
                    return await apiJson(path, {
                        ...options,
                        headers: { ...options.headers, [API_KEY_HEADER]: key },
                    });
                } catch (e) {
                    if (e.status !== 401) throw e;
                    sessionStorage.removeItem(API_KEY_STORAGE);
                    message = 'API anahtarı geçersiz, lütfen tekrar girin.';
                }
            }
        }

        /** Shows a card in the corner; the returned object updates or closes it. */
        function showNotice(text, state = 'running') {
            const card = document.createElement('div');
            card.className = 'notice';
            card.setAttribute('role', 'status');
            document.getElementById('toast-container').appendChild(card);
            const close = () => card.remove();

            const update = (newText, newState) => {
                card.dataset.state = newState;
                card.textContent = newText;
                if (newState === 'running') return;
                card.title = 'Kapatmak için tıklayın';
                card.onclick = close;
                if (newState === 'succeeded') setTimeout(close, NOTICE_MS);
            };
            update(text, state);
            return { update, close };
        }

        /** Reports a failed action once, however often it is repeated. */
        function showError(action, error) {
            console.error(action, error);
            const text = `${action}: ${error.message}`;
            const isShown = [...document.querySelectorAll('.notice')].some(card => card.textContent === text);
            if (!isShown) showNotice(text, 'failed');
        }

        /** Replaces the rows of a table with one message, or with the reason they could not be loaded. */
        function showTableMessage(tbodyId, text, error = null) {
            const tbody = document.getElementById(tbodyId);
            const columns = tbody.closest('table').querySelectorAll('thead th').length;
            if (error) console.error(text, error);
            tbody.innerHTML = html`<tr><td colspan="${columns}" class="text-center py-3 ${error ? 'text-danger' : ''}">
                ${error ? `${text}: ${error.message}` : text}</td></tr>`;
        }

        /**
         * Background operations by the server's job kind. `done` renders the result and returns
         * the text of the completion notice.
         */
        const JOBS = {
            'tle-refresh': {
                label: 'Celestrak güncellemesi',
                done: result => { loadSatellites(); loadDashboardStats(); return result.message; },
            },
            'conjunction-screening': {
                label: 'Çarpışma taraması',
                done: result => {
                    loadAlerts();
                    loadDashboardStats();
                    const skipped = result.stale_objects
                        ? ` TLE'si 3 günden eski ${result.stale_objects} nesne atlandı.` : '';
                    return `${result.screened_objects} nesne tarandı, ${result.alerts_saved} yakınlaşma kaydedildi.${skipped}`;
                },
            },
            'ssa-training': {
                label: 'SSA model eğitimi',
                done: result => result.message,
            },
            'ssa-analysis': {
                label: 'SSA sınıflandırması',
                done: result => {
                    fetchAndRenderSSAResults();
                    renderSpaceRegimeHeatmap();
                    checkSSAClassificationStatus();
                    return `${result.processed_satellites} uydu sınıflandırıldı.`;
                },
            },
            'maneuver-detection': {
                label: 'Manevra tespiti',
                done: result => {
                    loadManeuverEvents();
                    loadDashboardStats();
                    return `Tarama bitti: ${result.new_events} yeni manevra tespit edildi.`;
                },
            },
            'ground-scenario': {
                label: 'Yer istasyonu senaryosu',
                done: result => { renderGroundScenarioStats(result); return 'Yer istasyonu senaryosu hazır.'; },
            },
            'ground-scenario-grid': {
                label: 'Senaryo karşılaştırması',
                done: results => {
                    renderGroundScenarioTable(results);
                    renderGroundScenarioChart(results);
                    return 'Senaryo karşılaştırması hazır.';
                },
            },
            'maintenance-analysis': {
                label: 'Bakım analizi',
                started: () => _maintSetState('loading'),
                done: result => {
                    _renderMaintenanceResults(result);
                    _maintSetState('results');
                    return 'Bakım analizi hazır.';
                },
                failed: () => _maintSetState('empty'),
            },
        };

        const trackedJobs = new Set();

        function storedJobs() {
            return JSON.parse(sessionStorage.getItem(JOBS_STORAGE) ?? '[]');
        }

        /** Starts a background operation and follows it until it has finished. */
        async function startJob(path, body = {}) {
            try {
                const job = await authorizedJson(path, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(body),
                });
                await followJob(job);
            } catch (e) {
                showNotice(e.message, 'failed');
            }
        }

        /** Polls a job without blocking the page. Its id is stored so that a reload can resume it. */
        async function followJob(job) {
            if (trackedJobs.has(job.id)) return;  // The server returned a job that is already running.
            const { id, kind } = job;
            const { label, started, done, failed } = JOBS[kind];
            const notice = showNotice(label);
            trackedJobs.add(id);
            sessionStorage.setItem(JOBS_STORAGE, JSON.stringify([...storedJobs().filter(j => j.id !== id), { id, kind }]));
            started?.();

            try {
                while (job.status !== 'succeeded' && job.status !== 'failed') {
                    if (job.status === 'running') {
                        const seconds = Math.max(0, Math.round((Date.now() - new Date(job.started_at)) / 1000));
                        notice.update(`${label} sürüyor (${seconds} sn)`, 'running');
                    } else {
                        notice.update(`${label} sırada bekliyor`, 'running');
                    }
                    await new Promise(resolve => setTimeout(resolve, JOB_POLL_MS));
                    job = await authorizedJson(`/jobs/${id}`);
                }
                if (job.status === 'failed') throw new Error(job.error);
                notice.update(done(job.result), 'succeeded');
            } catch (e) {
                console.error(`${kind}:`, e);
                failed?.();
                notice.update(`${label} başarısız: ${e.message}`, 'failed');
            } finally {
                trackedJobs.delete(id);
                sessionStorage.setItem(JOBS_STORAGE, JSON.stringify(storedJobs().filter(j => j.id !== id)));
            }
        }

        function resumeJobs() {
            storedJobs().forEach(({ id, kind }) => followJob({ id, kind, status: 'queued' }));
        }

        function initMap() {
            map = L.map('map', {zoomControl: false, attributionControl: false}).setView([20, 0], 2);
            L.control.zoom({ position: 'bottomright' }).addTo(map);
            L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
                maxZoom: 19,
                subdomains: 'abcd'
            }).addTo(map);
        }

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
                layer.pathData = pathData;

                const newPolyline = L.polyline(buildOrbitSegments(pathData), {
                    color: layer.color,
                    weight: 3,
                    opacity: 0.8,
                    smoothFactor: 1
                }).addTo(map);
                map.removeLayer(layer.polyline);
                layer.polyline = newPolyline;
            } catch (e) {
                console.error(`Yörünge yenilenemedi (sat ${id}):`, e);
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

                activeLayers[id] = { polyline, marker, color, meta, pathData };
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

        function clearMap() {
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

        async function visualizeConjunction(sat1Id, sat1Name, sat2Id, sat2Name, tcaStr) {
            showSection('map-view');
            document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));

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

        let _satSearchQuery = '';

        async function loadSatellites(page = 1) {
            try {
                const path = _satSearchQuery.length >= 2
                    ? `/tle/search?q=${encodeURIComponent(_satSearchQuery)}&page=${page}&limit=${PAGE_LIMIT}`
                    : `/tle/list?page=${page}&limit=${PAGE_LIMIT}`;
                const data = await apiJson(path);
                renderSatTable(data.items);
                renderPagination('sat-pagination', data.page, data.pages, data.total,
                    function(p) { loadSatellites(p); });
            } catch (e) {
                showTableMessage('sat-table-body', 'Uydu listesi yüklenemedi', e);
            }
        }

        async function searchSatellitesForList() {
            _satSearchQuery = document.getElementById('sat-list-search').value;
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

        function goToMapWithSat(id, name) {
            showSection('map-view');
            clearMap();
            addSatelliteToMap(id, name);
        }

        let currentAlertType = "COLLISION";

        function switchAlertType(type) {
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

        async function loadAlerts(page = alertCurrentPage) {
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

        async function calculateManeuver() {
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

        function updateTLEs() {
            return startJob('/tle/refresh');
        }

        function runScreening() {
            return startJob('/conjunctions/run-screening');
        }

        async function loadAppVersion() {
            try {
                const { version } = await apiJson('/health');
                document.getElementById('app-version').innerText = `v${version}`;
            } catch(e) { console.error("Sürüm bilgisi alınamadı:", e); }
        }

        async function loadDashboardStats() {
            try {
                const { total } = await apiJson('/maneuver-detection/events?limit=1');
                document.getElementById('stat-maneuver-count').innerText = total.toLocaleString();
            } catch (e) {
                console.error('Manevra sayısı alınamadı', e);
                document.getElementById('stat-maneuver-count').innerText = "--";
            }

            try {
                const { count } = await apiJson('/tle/count');
                document.getElementById('stat-sat-count').innerText = count.toLocaleString();
            } catch (e) {
                console.error('Uydu sayısı alınamadı', e);
                document.getElementById('stat-sat-count').innerText = "--";
            }

            try {
                const [critical, latest] = await Promise.all([
                    apiJson(`/conjunctions/alerts?limit=1&min_probability=${PC_ACTION}`),
                    apiJson('/conjunctions/alerts?limit=5'),
                ]);
                const alerts = latest.items;
                document.getElementById('stat-alert-count').innerText = critical.total.toLocaleString();

                const tbody = document.getElementById('dashboard-alerts-body');
                tbody.innerHTML = "";
                if(alerts.length === 0) {
                    showTableMessage('dashboard-alerts-body', 'Aktif uyarı yok.');
                } else {
                    tbody.innerHTML = html`${alerts.map(a => html`
                            <tr>
                                <td class="text-info">${a.sat1_name}</td>
                                <td class="text-warning">${a.sat2_name}</td>
                                <td class="font-mono small">${formatUtcTime(a.tca)}</td>
                                <td><span class="badge bg-danger">${a.miss_distance_km.toFixed(2)} km</span></td>
                            </tr>`)}`;
                }
            } catch (e) {
                document.getElementById('stat-alert-count').innerText = "--";
                showTableMessage('dashboard-alerts-body', 'Uyarılar yüklenemedi', e);
            }
        }


    function trainSSA() {
        return startJob('/ssa/train');
    }

    function runSSAAnalysis() {
        return startJob('/ssa/run-analysis');
    }

    async function checkSSAClassificationStatus() {
        const banner = document.getElementById('ssa-pending-banner');
        if (!banner) return;
        try {
            const { pending, total } = await apiJson('/ssa/status');
            if (pending > 0) {
                const pct = Math.round((pending / total) * 100);
                banner.style.cssText = [
                    'display:flex', 'align-items:center', 'gap:12px',
                    'padding:10px 16px', 'border-radius:8px', 'margin-bottom:12px',
                    'background:rgba(255,174,0,0.1)', 'border:1px solid rgba(255,174,0,0.35)'
                ].join(';');
                banner.innerHTML = `
                    <i class="fas fa-exclamation-triangle" style="color:#ffae00;font-size:18px;flex-shrink:0"></i>
                    <div style="flex:1">
                        <div style="color:#ffae00;font-weight:600;font-size:13px">
                            ${pending.toLocaleString()} uydu sınıflandırılmadı
                        </div>
                        <div style="color:rgba(255,255,255,0.5);font-size:12px">
                            Toplam ${total.toLocaleString()} uydunun %${pct}'i henüz analiz edilmedi.
                            TLE güncellemesinden sonra "Kataloğu Sınıflandır" butonunu çalıştırın.
                        </div>
                    </div>
                    <button onclick="runSSAAnalysis()" style="
                        padding:5px 14px;border-radius:6px;border:1px solid #ffae00;
                        background:rgba(255,174,0,0.15);color:#ffae00;font-size:12px;cursor:pointer
                    ">Şimdi Sınıflandır</button>
                `;
            } else {
                banner.style.display = 'none';
                banner.innerHTML = '';
            }
        } catch (e) {
            console.error('Sınıflandırma durumu alınamadı', e);
        }
    }

    const MANEUVER_TYPE_BADGES = {
        ALTITUDE_CHANGE: { class: 'bg-warning text-dark', label: 'İrtifa Değişimi' },
        INCLINATION_CHANGE: { class: 'bg-danger', label: 'Eğim Değişimi' },
        COMBINED: { class: '', label: 'Kombine', style: 'background-color: var(--accent-magenta);' }
    };

    async function loadManeuverEvents(page = maneuverCurrentPage) {
        maneuverCurrentPage = page;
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

    function runManeuverDetection() {
        return startJob('/maneuver-detection/run');
    }

    const ORBIT_REGIMES = {
        VLEO: { name: "VLEO - Çok Alçak Yörünge", color: "#ff0055", icon: "fa-meteor" },
        LEO: { name: "LEO - Alçak Yörünge", color: "#00f3ff", icon: "fa-layer-group" },
        MEO: { name: "MEO - Orta Yörünge", color: "#ffae00", icon: "fa-satellite-dish" },
        GEO: { name: "GEO - Yer Eşzamanlı Yörünge", color: "#bc13fe", icon: "fa-broadcast-tower" },
        HEO: { name: "HEO - Yüksek Eliptik Yörünge", color: "#0aff60", icon: "fa-shield-alt" },
        OTHER: { name: "Diğer", color: "#888888", icon: "fa-question" }
    };

    const CATEGORY_SOURCES = {
        REGISTRY: "UCS kaydı",
        FAMILY: "Uydu ailesi",
        MODEL: "Model tahmini"
    };

    const OBJECT_TYPES = {
        ROCKET_BODY: "Roket gövdesi",
        DEBRIS: "Enkaz",
        UNIDENTIFIED: "Kimliği belirsiz"
    };

    const DECAY_RISK_CLASSES = {
        "YÜKSEK": "bg-danger",
        "ORTA": "bg-warning text-dark",
        "DÜŞÜK": "bg-success opacity-50"
    };

    let ssaCurrentPage = 1;

    async function fetchAndRenderSSAResults(page = ssaCurrentPage) {
        ssaCurrentPage = page;
        const tbody = document.getElementById('ssa-results-body');
        try {
            const resp = await apiJson(`/ssa/results?limit=${PAGE_LIMIT}&page=${page}`);
            const data = resp.items;
            renderPagination('ssa-pagination', resp.page, resp.pages, resp.total,
                function(p) { fetchAndRenderSSAResults(p); });
            tbody.innerHTML = "";

            tbody.innerHTML = html`${data.map(item => {
                const regime = ORBIT_REGIMES[item.regime];
                const conf = (item.confidence * 100).toFixed(1);
                const confidenceBar = html`
                    <div class="d-flex align-items-center">
                        <div class="progress flex-grow-1 me-2" style="height: 4px; min-width: 40px; background: rgba(255,255,255,0.1);">
                            <div class="progress-bar bg-info" style="width: ${conf}%"></div>
                        </div>
                        <small class="font-mono">%${conf}</small>
                    </div>`;

                return html`
                    <tr class="animate__animated animate__fadeIn">
                        <td>
                            <div class="fw-bold text-white">
                                <i class="fas ${item.is_anomaly ? 'fa-exclamation-triangle text-danger' : 'fa-check text-success'} me-2"></i>
                                ${item.sat_name}
                            </div>
                            <div class="small text-info opacity-75">
                              ${item.country || ''}
                            </div>
                        </td>
                        <td>
                            <div class="small" style="color: ${regime.color}">
                                <i class="fas ${regime.icon} me-1"></i> ${regime.name}
                            </div>
                        </td>
                        <td>${item.category
                            ? html`<span class="badge border border-info text-info">${item.category}</span>
                                <div class="small opacity-50">${CATEGORY_SOURCES[item.category_source]}</div>`
                            : html`<span class="small opacity-50">${OBJECT_TYPES[item.category_source]}</span>`}</td>
                        <td><span class="badge ${DECAY_RISK_CLASSES[item.decay_risk]}" style="font-size:0.65rem">${item.decay_risk}</span></td>
                        <td>${item.category_source === 'MODEL' ? confidenceBar : '—'}</td>
                    </tr>`;
            })}`;
        } catch (e) {
            showTableMessage('ssa-results-body', 'SSA sonuçları yüklenemedi', e);
        }
    }

    async function renderSpaceRegimeHeatmap() {
        const canvas = document.getElementById('regimeHeatmapChart');
        if (!canvas) return;
        try {
            const points = await apiJson('/ssa/heatmap');

            const datasets = {};
            points.forEach(p => {
                if (!datasets[p.regime]) {
                    datasets[p.regime] = {
                        label: ORBIT_REGIMES[p.regime].name,
                        data: [],
                        backgroundColor: ORBIT_REGIMES[p.regime].color,
                        pointRadius: 3
                    };
                }
                datasets[p.regime].data.push({ x: p.x, y: p.y });
            });

            const ctx = canvas.getContext('2d');
            if (window.heatmapChartObj) window.heatmapChartObj.destroy();
            window.heatmapChartObj = new Chart(ctx, {
                type: 'scatter',
                data: { datasets: Object.values(datasets) },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    scales: {
                        x: {
                            title: { display: true, text: 'Eğim (derece)', color: 'rgba(255,255,255,0.6)' },
                            ticks: { color: 'rgba(255,255,255,0.5)' },
                            grid: { color: 'rgba(255,255,255,0.05)' }
                        },
                        y: {
                            // Log scale: LEO dominates the population and would collapse onto the axis.
                            type: 'logarithmic',
                            min: 150,
                            title: { display: true, text: 'İrtifa (km, log ölçek)', color: 'rgba(255,255,255,0.6)' },
                            ticks: { color: 'rgba(255,255,255,0.5)' },
                            grid: { color: 'rgba(255,255,255,0.05)' }
                        }
                    },
                    plugins: {
                        legend: { labels: { color: 'rgba(255,255,255,0.7)', font: { size: 10 } } }
                    }
                }
            });
        } catch (e) {
            showError('Yörünge dağılımı yüklenemedi', e);
        }
    }


    async function loadPerformanceReport() {
        try {
            const data = await apiJson('/ssa/performance-report');
            document.getElementById('performance-report-content').classList.remove('d-none');
            document.getElementById('report-placeholder').classList.add('d-none');
            document.getElementById('m-accuracy').innerText = `%${(data.accuracy * 100).toFixed(1)}`;
            document.getElementById('m-f1').innerText = data.f1_score.toFixed(3);
            document.getElementById('m-samples').innerText = data.sample_size.toLocaleString();
            document.getElementById('m-baseline').innerText = `%${(data.baseline_accuracy * 100).toFixed(1)}`;

            const dbStatsContainer = document.getElementById('db-stats-content');
            if (dbStatsContainer) {
                dbStatsContainer.innerHTML = html`
                    <div class="d-flex justify-content-between mb-1"><span>Veri Kaynağı:</span><span class="text-info font-mono" title="SHA-256: ${data.dataset_sha256}">UCS (${data.dataset_sha256.slice(0, 8)})</span></div>
                    <div class="d-flex justify-content-between mb-1"><span>Uydu Ailesi:</span><span class="text-info font-mono">${data.family_count}</span></div>
                    <div class="d-flex justify-content-between mb-1"><span>Toplam Sınıf:</span><span class="text-info font-mono">${data.classes.length} Birim</span></div>
                    <div class="d-flex justify-content-between mb-1"><span>Özellik (Features):</span><span class="text-info font-mono">${Object.keys(data.feature_importance).length} Parametre</span></div>
                    <div class="d-flex justify-content-between"><span>Eğitim Tarihi:</span><span class="text-info font-mono" style="font-size:0.6rem;">${formatUtcDateTime(data.timestamp)} UTC</span></div>
                `;
            }

            const reportBody = document.getElementById('class-report-body');
            if (reportBody) {
                reportBody.innerHTML = "";
                Object.entries(data.classification_report).forEach(([className, metrics]) => {
                    // Skip aggregate rows such as 'accuracy' and 'macro avg'.
                    if (typeof metrics === 'object' && !['accuracy', 'macro avg', 'weighted avg'].includes(className)) {
                        reportBody.innerHTML += html`
                            <tr class="border-bottom border-secondary border-opacity-10">
                                <td class="fw-bold text-info" style="max-width: 120px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title="${className}">${className}</td>
                                <td class="font-mono">${metrics.precision.toFixed(2)}</td>
                                <td class="font-mono text-warning">${metrics.recall.toFixed(2)}</td>
                                <td class="font-mono text-success">${metrics['f1-score'].toFixed(2)}</td>
                                <td class="font-mono opacity-50">${metrics.support.toFixed(1)}</td>
                            </tr>`;
                    }
                });
            }

            const ctxRadar = document.getElementById('metricsRadarChart').getContext('2d');
            if(window.radarChartObj) window.radarChartObj.destroy();
            window.radarChartObj = new Chart(ctxRadar, {
                type: 'radar',
                data: {
                    labels: ['Doğruluk', 'F1', 'Recall (Ort.)', 'Precision (Ort.)'],
                    datasets: [{
                        label: 'Performans Değerleri',
                        data: [
                            data.accuracy,
                            data.f1_score,
                            data.classification_report['macro avg'].recall,
                            data.classification_report['macro avg'].precision
                        ],
                        backgroundColor: 'rgba(0, 243, 255, 0.2)',
                        borderColor: '#00f3ff',
                        pointBackgroundColor: '#00f3ff',
                        borderWidth: 2
                    }]
                },
                options: {
                    scales: {
                        r: {
                            min: 0, max: 1,
                            ticks: { display: false },
                            grid: { color: 'rgba(255,255,255,0.05)' },
                            angleLines: { color: 'rgba(255,255,255,0.1)' }
                        }
                    },
                    plugins: { legend: { display: false } }
                }
            });

            const cmContainer = document.getElementById('cm-container');
            if (cmContainer) {
                let cmHtml = '<table class="table table-bordered table-sm text-center m-0" style="border-color: #334155; font-size: 0.65rem;"><thead><tr><th></th>';
                data.classes.forEach(c => {
                    const shortName = c.length > 5 ? c.substring(0, 5) + '.' : c;
                    cmHtml += html`<th class="p-1 text-info opacity-75" title="${c}">${shortName}</th>`;
                });
                cmHtml += '</tr></thead><tbody>';

                data.confusion_matrix.forEach((row, i) => {
                    const rowLabel = data.classes[i].length > 5 ? data.classes[i].substring(0, 5) + '.' : data.classes[i];
                    cmHtml += html`<tr><th class="p-1 text-info opacity-75" style="text-align:left" title="${data.classes[i]}">${rowLabel}</th>`;
                    row.forEach((val, j) => {
                        // Diagonal (correct) cells in blue, misclassifications in red.
                        const maxInRow = Math.max(...row) || 1;
                        const intensity = Math.min(val / maxInRow, 1);
                        const bgColor = i === j
                            ? `rgba(0, 243, 255, ${0.1 + intensity * 0.6})`
                            : (val > 0 ? `rgba(255, 0, 85, ${0.1 + intensity * 0.3})` : 'transparent');

                        cmHtml += html`<td style="background: ${bgColor}; color: ${val > 0 ? 'white' : 'rgba(255,255,255,0.1)'}; font-weight: ${i === j ? 'bold' : 'normal'}">${val}</td>`;
                    });
                    cmHtml += '</tr>';
                });
                cmHtml += '</tbody></table>';
                cmContainer.innerHTML = cmHtml;
            }

            const container = document.getElementById("feature-bars");
            if (container) {
                container.innerHTML = "";
                Object.entries(data.feature_importance).sort((a,b) => b[1] - a[1]).forEach(([feat, val]) => {
                    const pct = (val * 100).toFixed(1);
                    container.innerHTML += html`
                        <div class="mb-2">
                            <div class="d-flex justify-content-between small text-white mb-1">
                                <span>${feat}</span>
                                <span class="text-info fw-bold">%${pct}</span>
                            </div>
                            <div class="progress" style="height:5px; background: rgba(255,255,255,0.05)">
                                <div class="progress-bar bg-info" style="width: ${pct}%; box-shadow: 0 0 10px rgba(0,243,255,0.5)"></div>
                            </div>
                        </div>`;
                });
            }

        } catch (e) {
            showError('Model raporu yüklenemedi', e);
        }
    }


    async function initGroundStationMap() {
        gsMap = L.map('gs-map', {zoomControl: true, attributionControl: false}).setView([20, 20], 2);
        L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
            maxZoom: 19,
            subdomains: 'abcd'
        }).addTo(gsMap);

        try {
            const stations = await apiJson('/ground-scheduling/candidate-stations');
            stations.forEach(s => {
                L.circleMarker([s.lat_deg, s.lon_deg], {
                    radius: 7, color: '#00f3ff', fillColor: '#00f3ff', fillOpacity: 0.6, weight: 2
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
                        radius: 3, color: '#0aff60', fillColor: '#0aff60', fillOpacity: 0.8, weight: 1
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

    function runGroundScenario() {
        const intValue = id => parseInt(document.getElementById(id).value, 10);
        return startJob('/ground-scheduling/scenario', {
            num_satellites: intValue('gs-num-satellites'),
            num_stations: intValue('gs-num-stations'),
            duration_hours: intValue('gs-duration-hours'),
            contact_minutes_per_day: intValue('gs-contact-minutes'),
        });
    }

    function runGroundScenarioGrid() {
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
                pathCell = html`<div style="max-width: 360px; line-height: 1.9;">${steps}</div>`;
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
            backgroundColor: NEON_COLORS[idx % NEON_COLORS.length],
            borderColor: NEON_COLORS[idx % NEON_COLORS.length],
            borderWidth: 1
        }));

        const ctx = canvas.getContext('2d');
        if (window.gsScenarioChartObj) window.gsScenarioChartObj.destroy();
        window.gsScenarioChartObj = new Chart(ctx, {
            type: 'bar',
            data: { labels: satCounts.map(c => `${c} Uydu`), datasets },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: { ticks: { color: 'rgba(255,255,255,0.6)' }, grid: { color: 'rgba(255,255,255,0.05)' } },
                    y: {
                        title: { display: true, text: 'Karşılanamayan İhtiyaç (%)', color: 'rgba(255,255,255,0.6)' },
                        ticks: { color: 'rgba(255,255,255,0.5)' },
                        grid: { color: 'rgba(255,255,255,0.05)' }
                    }
                },
                plugins: {
                    legend: { labels: { color: 'rgba(255,255,255,0.7)', font: { size: 10 } } }
                }
            }
        });
    }


    function _maintSetState(state) {
        // state: 'empty' | 'loading' | 'results'
        document.getElementById('maint-empty').classList.toggle('d-none',   state !== 'empty');
        document.getElementById('maint-loading').classList.toggle('d-none', state !== 'loading');
        document.getElementById('maint-results').classList.toggle('d-none', state !== 'results');
    }

    function runMaintenanceAnalysis() {
        const stationName  = document.getElementById('maint-station').value;
        const durationHrs  = parseFloat(document.getElementById('maint-duration').value);
        const satLimit     = parseInt(document.getElementById('maint-sat-limit').value, 10);

        if (!stationName || isNaN(durationHrs) || durationHrs <= 0) {
            showNotice('Geçerli bir istasyon ve süre girin.', 'failed');
            return;
        }
        return startJob('/maintenance/analyze', {
            station_name: stationName,
            duration_hours: durationHrs,
            satellite_limit: satLimit,
        });
    }

    function _fmtWindow(startUtc, endUtc) {
        // Short form, e.g. "26 Haz 14:00 → 18:00 UTC".
        const s = new Date(startUtc);
        const e = new Date(endUtc);
        const dateStr = s.toLocaleDateString('tr-TR', { day:'numeric', month:'short', timeZone:'UTC' });
        const sTime   = s.toISOString().slice(11, 16);
        const eTime   = e.toISOString().slice(11, 16);
        return `${dateStr} ${sTime} → ${eTime} UTC`;
    }

    function _renderMaintenanceResults(data) {
        document.getElementById('maint-stat-passes').textContent  = data.total_passes_in_period;
        document.getElementById('maint-stat-contact').textContent = data.total_contact_minutes.toFixed(0);
        document.getElementById('maint-stat-windows').textContent = data.candidate_windows_evaluated;
        document.getElementById('maint-stat-compute').textContent =
            `${data.total_satellites_analyzed} uydu · ${data.computation_time_s}s`;

        const bestBody = document.getElementById('maint-best-body');
        bestBody.innerHTML = '';
        data.best_windows.forEach(w => {
            const noPassBadge = w.passes_lost === 0
                ? html`<span class="badge bg-success bg-opacity-25 text-success ms-2">Sıfır Kayıp</span>`
                : '';
            bestBody.innerHTML += html`
                <tr style="background: rgba(10,255,96,0.07);">
                    <td class="fw-bold text-success">#${w.rank}</td>
                    <td class="font-mono small">
                        ${_fmtWindow(w.start_utc, w.end_utc)}${noPassBadge}
                    </td>
                    <td class="text-center">
                        <span class="badge ${w.passes_lost === 0 ? 'bg-success' : 'bg-warning text-dark'} bg-opacity-25">
                            ${w.passes_lost}
                        </span>
                    </td>
                    <td class="text-center">
                        <span class="${w.contact_minutes_lost === 0 ? 'text-success' : 'text-warning'}">
                            ${w.contact_minutes_lost.toFixed(1)} dk
                        </span>
                    </td>
                    <td class="text-end font-mono">
                        <span class="text-success fw-bold">${w.cost_score.toFixed(0)}</span>
                    </td>
                </tr>`;
        });
        if (!data.best_windows.length) {
            bestBody.innerHTML = '<tr><td colspan="5" class="text-center opacity-50">Sonuç yok</td></tr>';
        }

        const worstBody = document.getElementById('maint-worst-body');
        worstBody.innerHTML = '';
        data.worst_windows.forEach(w => {
            worstBody.innerHTML += html`
                <tr style="background: rgba(255,42,42,0.07);">
                    <td class="fw-bold text-danger">#${w.rank}</td>
                    <td class="font-mono small">${_fmtWindow(w.start_utc, w.end_utc)}</td>
                    <td class="text-center">
                        <span class="badge bg-danger bg-opacity-25 text-danger">${w.passes_lost}</span>
                    </td>
                    <td class="text-center text-danger">${w.contact_minutes_lost.toFixed(1)} dk</td>
                    <td class="text-end font-mono">
                        <span class="text-danger fw-bold">${w.cost_score.toFixed(0)}</span>
                    </td>
                </tr>`;
        });
        if (!data.worst_windows.length) {
            worstBody.innerHTML = '<tr><td colspan="5" class="text-center opacity-50">Sonuç yok</td></tr>';
        }

        const weightsBody = document.getElementById('maint-weights-body');
        weightsBody.innerHTML = '';
        const weightColor = { 3.0: 'text-danger', 2.0: 'text-warning', 1.0: 'text-success' };
        (data.satellite_weight_details || []).forEach(d => {
            const lifetimeStr = d.estimated_lifetime_days != null
                ? `${d.estimated_lifetime_days.toFixed(0)} gün`
                : html`<span class="opacity-40">—</span>`;
            const srcBadge = d.bstar_source === 'regression'
                ? html`<span class="badge bg-info bg-opacity-25 text-info">Regresyon <span class="opacity-75">${d.bstar_history_points}pt</span></span>`
                : html`<span class="badge bg-secondary bg-opacity-25 text-secondary">Anlık TLE</span>`;
            const wClass = weightColor[d.weight] || 'text-white';
            weightsBody.innerHTML += html`
                <tr>
                    <td>${d.sat_name}</td>
                    <td class="text-center font-mono">${d.altitude_km.toFixed(0)} km</td>
                    <td class="text-center font-mono">${d.bstar.toExponential(2)}</td>
                    <td class="text-center">${lifetimeStr}</td>
                    <td class="text-center fw-bold ${wClass}">${d.weight.toFixed(1)}</td>
                    <td class="text-center">${srcBadge}</td>
                </tr>`;
        });
        if (!data.satellite_weight_details || !data.satellite_weight_details.length) {
            weightsBody.innerHTML = '<tr><td colspan="6" class="text-center opacity-50">Veri yok</td></tr>';
        }
    }
