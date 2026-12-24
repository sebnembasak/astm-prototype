import { apiJson } from '../api.js';
import { formatUtcDateTime, html } from '../format.js';
import { registerJob, startJob } from '../jobs.js';
import { onSectionShown } from '../navigation.js';
import { PAGE_LIMIT, renderPagination, showError, showTableMessage } from '../ui.js';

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

let currentPage = 1;
let heatmapChart = null;
let radarChart = null;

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
                <button type="button" style="
                    padding:5px 14px;border-radius:6px;border:1px solid #ffae00;
                    background:rgba(255,174,0,0.15);color:#ffae00;font-size:12px;cursor:pointer
                ">Şimdi Sınıflandır</button>
            `;
            banner.querySelector('button').addEventListener('click', runSSAAnalysis);
        } else {
            banner.style.display = 'none';
            banner.innerHTML = '';
        }
    } catch (e) {
        console.error('Sınıflandırma durumu alınamadı', e);
    }
}

async function fetchAndRenderSSAResults(page = currentPage) {
    currentPage = page;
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
        heatmapChart?.destroy();
        heatmapChart = new Chart(ctx, {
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

export async function loadPerformanceReport() {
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
        radarChart?.destroy();
        radarChart = new Chart(ctxRadar, {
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

export function trainSSA() {
    return startJob('/ssa/train');
}

export function runSSAAnalysis() {
    return startJob('/ssa/run-analysis');
}

function refreshSSA() {
    fetchAndRenderSSAResults();
    renderSpaceRegimeHeatmap();
    checkSSAClassificationStatus();
}

registerJob('ssa-training', {
    label: 'SSA model eğitimi',
    done: result => result.message,
});

registerJob('ssa-analysis', {
    label: 'SSA sınıflandırması',
    done: result => {
        refreshSSA();
        return `${result.processed_satellites} uydu sınıflandırıldı.`;
    },
});

onSectionShown('ssa-panel', refreshSSA);
