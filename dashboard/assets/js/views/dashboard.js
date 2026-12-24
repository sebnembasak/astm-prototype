import { apiJson } from '../api.js';
import { formatUtcTime, html, PC_ACTION } from '../format.js';
import { showTableMessage } from '../ui.js';

export async function loadAppVersion() {
    try {
        const { version } = await apiJson('/health');
        document.getElementById('app-version').innerText = `v${version}`;
    } catch(e) { console.error("Sürüm bilgisi alınamadı:", e); }
}

export async function loadDashboardStats() {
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
