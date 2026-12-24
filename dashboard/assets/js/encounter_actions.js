import { apiFetch, apiJson } from './api.js';
import { formatDistance, formatProbability, formatUtcDateTime, formatUtcTime, html } from './format.js';
import { showError, showLoading } from './ui.js';

let selectedAlert = null;

export async function downloadCdm(alertId) {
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

export function openManeuverModal(alertData) {
    selectedAlert = alertData;
    document.getElementById('m-sat1').innerText = `${alertData.sat1_name} (${alertData.sat1_norad_id})`;
    document.getElementById('m-sat2').innerText = `${alertData.sat2_name} (${alertData.sat2_norad_id})`;
    document.getElementById('m-tca').innerText = formatUtcDateTime(alertData.tca) + " UTC";
    document.getElementById('m-miss').innerText = formatDistance(alertData.miss_distance_km);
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
    show('res-burn', result.burn_time ? `${formatUtcTime(result.burn_time)} UTC` : 'yok');
    show('res-dv', `${result.dv_magnitude_m_s.toFixed(3)} m/s`);
    show('res-dv-rtn', `R ${radial.toFixed(3)}, T ${alongTrack.toFixed(3)}, N ${crossTrack.toFixed(3)}`);
    show('res-dist', `${result.predicted_miss_km.toFixed(2)} km`);
    show('res-pc', html`${formatProbability(result.probability_after)} <small>(önce ${formatProbability(result.probability_before)})</small>`);
}
