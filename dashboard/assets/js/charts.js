const GRID = { color: 'rgba(255,255,255,0.05)' };

/** Axis in the dashboard's colours; `options` adds to it. */
export function chartAxis(title, options = {}) {
    return {
        title: { display: Boolean(title), text: title, color: 'rgba(255,255,255,0.6)' },
        ticks: { color: 'rgba(255,255,255,0.5)' },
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
        plugins: { legend: { labels: { color: 'rgba(255,255,255,0.7)', font: { size: 10 } } } },
    };
}
