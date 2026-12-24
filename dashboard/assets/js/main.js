import { calculateManeuver } from './encounter_actions.js';
import { openHelp } from './help.js';
import { resumeJobs } from './jobs.js';
import { showSection } from './navigation.js';
import { loadAlerts, runScreening, switchAlertType } from './views/conjunctions.js';
import { loadAppVersion, showDashboard } from './views/dashboard.js';
import { runGroundScenario, runGroundScenarioGrid } from './views/ground_stations.js';
import { runMaintenanceAnalysis } from './views/maintenance.js';
import { runManeuverDetection } from './views/maneuvers.js';
import { clearMap, initMap } from './views/map.js';
import { loadSatellites, searchSatellitesForList, updateTLEs } from './views/satellites.js';
import { loadPerformanceReport, runSSAAnalysis, trainSSA } from './views/ssa.js';

const ACTIONS = {
    'refresh-tles': updateTLEs,
    'run-screening': runScreening,
    'search-satellites': searchSatellitesForList,
    'reload-alerts': () => loadAlerts(),
    'clear-map': clearMap,
    'train-ssa': trainSSA,
    'classify-catalogue': runSSAAnalysis,
    'load-model-report': loadPerformanceReport,
    'detect-maneuvers': runManeuverDetection,
    'run-ground-scenario': runGroundScenario,
    'run-ground-scenario-grid': runGroundScenarioGrid,
    'analyze-maintenance': runMaintenanceAnalysis,
    'calculate-maneuver': calculateManeuver,
};

for (const [action, handler] of Object.entries(ACTIONS)) {
    document.querySelector(`[data-action="${action}"]`).addEventListener('click', () => handler());
}
document.querySelectorAll('.nav-item').forEach(item => {
    item.addEventListener('click', () => showSection(item.dataset.section));
});
document.querySelectorAll('[data-help]').forEach(button => {
    button.addEventListener('click', () => openHelp(button.dataset.help));
});
document.querySelectorAll('[data-alert-type]').forEach(input => {
    input.addEventListener('change', () => switchAlertType(input.dataset.alertType));
});

// Bootstrap does not initialise tooltips automatically.
document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(el => new bootstrap.Tooltip(el));

initMap();
loadAppVersion();
showDashboard();
loadSatellites();
resumeJobs();
