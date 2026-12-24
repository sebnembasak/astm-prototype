import { formatUtcDay } from './format.js';

const DAY_MS = 86400000;
const MAX_DAY_TICKS = 8;
const GRID = { color: 'rgba(255,255,255,0.05)' };

/** Axis in the dashboard's colours; `options` adds to it. */
export function chartAxis(title, options = {}) {
    return {
        title: { display: Boolean(title), text: title, color: '#a3a6a8', font: { size: 14, family: 'Archivo' } },
        ticks: { color: '#a3a6a8', font: { size: 13, family: 'Archivo' } },
        grid: GRID,
        ...options,
    };
}

/** Options shared by the charts with an x and a y axis. */
export function chartOptions(x, y) {
    return {
        responsive: true,
        maintainAspectRatio: false,
        scales: { x, y },
        plugins: { legend: { labels: { color: 'rgba(255,255,255,0.7)', font: { size: 14, family: 'Archivo' }, usePointStyle: true, boxWidth: 9, boxHeight: 9 } } },
    };
}

/** Axis in UTC days for points whose x is a time in ms. */
export function dayAxis(start, end) {
    const min = Math.floor(start / DAY_MS) * DAY_MS;
    const max = Math.ceil(end / DAY_MS) * DAY_MS;
    const step = Math.ceil((max - min) / DAY_MS / MAX_DAY_TICKS) * DAY_MS;
    const ticks = Array.from({ length: Math.floor((max - min) / step) + 1 }, (_, i) => ({ value: min + i * step }));
    // Chart.js would place its own steps between uneven first and last ticks.
    const axis = chartAxis('', { type: 'linear', min, max, afterBuildTicks: scale => { scale.ticks = ticks; } });
    axis.ticks.callback = value => formatUtcDay(value);
    return axis;
}
