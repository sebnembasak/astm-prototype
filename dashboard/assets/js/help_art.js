import { nightOutline } from './astronomy.js';
import { html } from './format.js';

const WIDTH = 640;
const HEIGHT = 240;
const DEG = Math.PI / 180;
const EARTH_RADIUS_KM = 6371;
const INK = '#f2f1ee';
const MUTED = '#a3a6a8';
const AMBER = '#ffc24d';
const BLUE = '#7fb2d9';
const GREEN = '#8fc79a';
const RED = '#e2503f';
const EARTH = '#17303f';

const isMoving = () => !matchMedia('(prefers-reduced-motion: reduce)').matches;
const round = value => Math.round(value * 10) / 10;
const polyline = points => points.map(point => point.map(round).join(',')).join(' ');
const range = (count, value) => Array.from({ length: count }, (_, i) => value(i));

const text = (x, y, label, { color = MUTED, anchor = 'middle' } = {}) =>
    html`<text x="${x}" y="${y}" fill="${color}" text-anchor="${anchor}">${label}</text>`;

const line = (x1, y1, x2, y2, color, dash = '') =>
    html`<line x1="${round(x1)}" y1="${round(y1)}" x2="${round(x2)}" y2="${round(y2)}" stroke="${color}" stroke-dasharray="${dash}"/>`;

/** Dot that visits the points at equal time steps; it rests on `rest` when motion is unwanted. */
function movingDot(points, seconds, color, rest = 0) {
    const track = (name, i) => html`<animate attributeName="${name}" dur="${seconds}s" repeatCount="indefinite"
        values="${points.map(point => round(point[i])).join(';')}"/>`;
    const [x, y] = points[rest];
    return html`<circle cx="${round(x)}" cy="${round(y)}" r="5" fill="${color}">
        ${isMoving() ? [track('cx', 0), track('cy', 1)] : ''}</circle>`;
}

/** Arc around the centre of the Earth, from one angle to another, measured from straight up. */
function arc(centerY, radius, from, to, count = 60) {
    return range(count + 1, i => {
        const angle = (from + (to - from) * i / count) * DEG;
        return [WIDTH / 2 + radius * Math.sin(angle), centerY - radius * Math.cos(angle)];
    });
}

function overview() {
    const radius = 300;
    const center = 130 + radius;
    const orbit = altitudeKm => radius * (1 + altitudeKm / EARTH_RADIUS_KM);
    const [low, high] = [arc(center, orbit(550), -57, 57), arc(center, orbit(1400), 57, -57)];
    return html`
        <defs><linearGradient id="art-day"><stop offset="0.3" stop-color="#0a1218"/><stop offset="0.62" stop-color="#2b5a73"/></linearGradient></defs>
        <circle cx="${WIDTH / 2}" cy="${center}" r="${radius}" fill="url(#art-day)"/>
        <polyline points="${polyline(low)}" stroke="${BLUE}" fill="none" opacity="0.6"/>
        <polyline points="${polyline(high)}" stroke="${AMBER}" fill="none" opacity="0.6"/>
        ${movingDot(low, 11, BLUE, 22)}${movingDot(high, 14, AMBER, 24)}
        <circle cx="600" cy="50" r="15" fill="#ffe6ae"/>
        ${text(600, 86, 'Güneş')}${text(235, 205, 'gece')}${text(420, 205, 'gündüz', { color: INK })}
        ${text(320, 42, '1.400 km', { color: AMBER })}${text(320, 92, '550 km', { color: BLUE })}`;
}

/** Seen from above the north pole, with an orbit 1,400 km high and the Sun far to the right. */
function dayAndShadow() {
    const [x, y, radius] = [320, 120, 78];
    const orbitRadius = radius * (1 + 1400 / EARTH_RADIUS_KM);
    const orbit = range(73, i => {
        const angle = 2 * Math.PI * i / 72;
        return [x + orbitRadius * Math.cos(angle), y - orbitRadius * Math.sin(angle)];
    });
    const brightness = orbit.map(([ox, oy]) => ox < x && Math.abs(oy - y) < radius ? 0.25 : 1);
    const move = (name, values) => html`<animate attributeName="${name}" dur="12s" repeatCount="indefinite" values="${values.join(';')}"/>`;
    const [startX, startY] = orbit[9];
    return html`
        <rect x="0" y="${y - radius}" width="${x}" height="${2 * radius}" fill="#ffffff" opacity="0.05"/>
        ${line(0, y - radius, x, y - radius, '#ffffff40', '4 4')}${line(0, y + radius, x, y + radius, '#ffffff40', '4 4')}
        ${[60, 90, 150, 180].map(rayY => line(600, rayY, 450, rayY, '#ffe6ae66'))}
        <circle cx="${x}" cy="${y}" r="${radius}" fill="#0f1c26"/>
        <path d="M${x} ${y - radius}A${radius} ${radius} 0 0 1 ${x} ${y + radius}Z" fill="#2b5a73"/>
        <polyline points="${polyline(orbit)}" stroke="${AMBER}" fill="none" opacity="0.6"/>
        <circle cx="${round(startX)}" cy="${round(startY)}" r="6" fill="${INK}">
            ${isMoving() ? [move('cx', orbit.map(point => round(point[0]))), move('cy', orbit.map(point => round(point[1]))), move('opacity', brightness)] : ''}</circle>
        ${text(285, 125, 'gece')}${text(355, 125, 'gündüz', { color: INK })}
        ${text(110, 125, 'Dünya\'nın gölgesi')}${text(525, 125, 'Güneş ışığı', { color: '#ffe6ae' })}`;
}

function encounter() {
    // Both objects are at the same fraction of their track when they are closest.
    const track = (x, y, slope, start, length) => range(41, i => {
        const at = start + length * i / 40;
        return [at, y + (at - x) * slope];
    });
    const first = track(280, 134, -0.23, 40, 540);
    const second = track(368, 138, 0.33, 155, 480);
    const cloud = (x, y, slope, color) => html`
        <ellipse cx="${x}" cy="${y}" rx="62" ry="17" fill="${color}" fill-opacity="0.16" stroke="${color}" stroke-dasharray="3 3"
            transform="rotate(${round(Math.atan(slope) / DEG)} ${x} ${y})"/>`;
    return html`
        <polyline points="${polyline(first)}" stroke="${INK}" fill="none" opacity="0.4"/>
        <polyline points="${polyline(second)}" stroke="${AMBER}" fill="none" opacity="0.4"/>
        ${cloud(280, 134, -0.23, INK)}${cloud(368, 138, 0.33, AMBER)}
        ${line(280, 134, 368, 138, RED)}
        <circle cx="280" cy="134" r="3" fill="${INK}"/><circle cx="368" cy="138" r="3" fill="${AMBER}"/>
        ${movingDot(first, 9, INK, 8)}${movingDot(second, 9, AMBER, 8)}
        ${line(324, 130, 324, 62, MUTED, '2 3')}${text(324, 50, 'en yakın geçişteki mesafe', { color: INK })}
        ${line(262, 158, 215, 200, MUTED, '2 3')}${text(200, 220, 'konumun olası yerleri')}`;
}

/** Points of an elliptical orbit at equal time steps, from Kepler's equation; perigee on the left. */
function keplerOrbit(focusX, focusY, semiMajor, eccentricity, count) {
    return range(count + 1, i => {
        const mean = 2 * Math.PI * i / count;
        let anomaly = mean;
        for (let k = 0; k < 8; k++) {
            anomaly -= (anomaly - eccentricity * Math.sin(anomaly) - mean) / (1 - eccentricity * Math.cos(anomaly));
        }
        return [
            focusX - semiMajor * (Math.cos(anomaly) - eccentricity),
            focusY - semiMajor * Math.sqrt(1 - eccentricity ** 2) * Math.sin(anomaly),
        ];
    });
}

function elements() {
    const orbit = keplerOrbit(165, 120, 112, 0.35, 60);
    const inclination = 52;
    const [cos, sin] = [Math.cos(inclination * DEG), Math.sin(inclination * DEG)];
    const angle = range(16, i => {
        const at = inclination * DEG * i / 15;
        return [500 + 88 * Math.cos(at), 120 - 88 * Math.sin(at)];
    });
    return html`
        <polyline points="${polyline(orbit)}" stroke="${AMBER}" fill="none"/>
        <circle cx="165" cy="120" r="44" fill="${EARTH}"/>${text(165, 125, 'Dünya', { color: INK })}
        ${movingDot(orbit, 10, INK, 9)}
        ${text(82, 125, 'en alçak', { anchor: 'end' })}${text(326, 125, 'en yüksek', { anchor: 'start' })}
        <circle cx="500" cy="120" r="62" fill="${EARTH}"/>
        ${line(405, 120, 612, 120, MUTED, '4 4')}
        ${line(500 - 112 * cos, 120 + 112 * sin, 500 + 112 * cos, 120 - 112 * sin, AMBER)}
        <polyline points="${polyline(angle)}" stroke="${GREEN}" fill="none"/>
        ${text(588, 82, 'eğim', { color: GREEN, anchor: 'start' })}${text(612, 140, 'ekvator', { anchor: 'end' })}`;
}

function groundTrack() {
    const project = (lat, lon) => [WIDTH / 2 + lon * 1.7, HEIGHT / 2 - lat * 1.25];
    const inclination = 51.6 * DEG;
    const turnPerOrbit = 360 * 92.9 / 1436.07;
    const points = range(241, i => {
        const along = 2 * Math.PI * i / 240;
        const lon = Math.atan2(Math.cos(inclination) * Math.sin(along), Math.cos(along)) / DEG - turnPerOrbit * i / 240 - 60;
        return [Math.asin(Math.sin(inclination) * Math.sin(along)) / DEG, ((lon + 900) % 360) - 180];
    });
    const lines = [[]];
    points.forEach(([lat, lon], i) => {
        if (i && Math.abs(lon - points[i - 1][1]) > 180) lines.push([]);
        lines.at(-1).push(project(lat, lon));
    });
    const [left, top] = project(90, -180);
    const [right, bottom] = project(-90, 180);
    return html`
        <rect x="${left}" y="${top}" width="${right - left}" height="${bottom - top}" fill="#234454"/>
        <polygon points="${polyline(nightOutline(Date.now(), -180, 180).map(([lat, lon]) => project(lat, lon)))}" fill="#05080a" opacity="0.72"/>
        ${[-120, -60, 0, 60, 120].map(lon => line(...project(90, lon), ...project(-90, lon), '#ffffff1c'))}
        ${[-60, -30, 30, 60].map(lat => line(...project(lat, -180), ...project(lat, 180), '#ffffff1c'))}
        ${line(...project(0, -180), ...project(0, 180), '#ffffff55')}
        ${lines.map(points => html`<polyline points="${polyline(points)}" stroke="${AMBER}" stroke-width="2" fill="none"/>`)}
        ${movingDot(points.map(point => project(...point)), 16, INK, 60)}
        ${text(left + 8, HEIGHT / 2 - 7, 'ekvator', { color: INK, anchor: 'start' })}`;
}

function votes() {
    const inputs = ['Yükseklik', 'Eğim', 'Dış merkezlik'];
    const tree = (x, path) => {
        const nodes = [[0, 60], [-26, 105], [26, 105], [-39, 150], [-13, 150], [13, 150], [39, 150]].map(([dx, y]) => [x + dx, y]);
        const edges = [[0, 1], [0, 2], [1, 3], [1, 4], [2, 5], [2, 6]];
        const isUsed = node => path.includes(node);
        return html`
            ${edges.map(([a, b]) => line(...nodes[a], ...nodes[b], isUsed(a) && isUsed(b) ? AMBER : '#ffffff40'))}
            ${nodes.map(([cx, cy], i) => html`<circle cx="${cx}" cy="${cy}" r="5" fill="${isUsed(i) ? AMBER : '#4b5053'}"/>`)}`;
    };
    return html`
        ${inputs.map((label, i) => text(24, 80 + i * 34, label, { color: INK, anchor: 'start' }))}
        ${line(140, 108, 164, 108, MUTED)}
        ${tree(218, [0, 1, 4])}${tree(318, [0, 2, 5])}${tree(418, [0, 1, 3])}
        ${text(218, 182, 'yer gözlemi', { color: AMBER })}${text(318, 182, 'iletişim')}${text(418, 182, 'yer gözlemi', { color: AMBER })}
        ${line(470, 108, 494, 108, MUTED)}
        ${text(508, 104, 'Yer gözlemi', { color: INK, anchor: 'start' })}${text(508, 126, '3 oyun 2\'si', { anchor: 'start' })}`;
}

function maneuver() {
    const decay = 0.17;  // Drop per horizontal unit, the same before and after the burn
    const course = (x, y, xs) => xs.map(at => [at, y + (at - x) * decay]);
    const before = course(60, 112, [60, 130, 200, 250]);
    const after = course(320, 62, [320, 390, 460, 530, 590]);
    const [burnX, burnY] = before.at(-1);
    const [[, expected]] = course(burnX, burnY, [320]);
    return html`
        ${line(40, 214, 610, 214, '#ffffff40')}${text(610, 234, 'zaman', { anchor: 'end' })}
        ${text(40, 30, 'yükseklik', { anchor: 'start' })}
        <polyline points="${polyline([...before, ...after])}" stroke="${AMBER}" fill="none"/>
        <polyline points="${polyline(course(burnX, burnY, [burnX, 590]))}" stroke="${MUTED}" stroke-dasharray="5 4" fill="none"/>
        ${[...before, ...after].map(([x, y]) => html`<circle cx="${x}" cy="${round(y)}" r="4.5" fill="${AMBER}"/>`)}
        ${line(320, 70, 320, expected, GREEN)}
        ${text(332, 122, 'manevranın etkisi', { color: GREEN, anchor: 'start' })}
        ${text(590, 88, 'ölçülen', { color: AMBER, anchor: 'end' })}
        ${text(590, 176, 'manevra olmasaydı', { anchor: 'end' })}`;
}

function stationPass() {
    const radius = 900;
    const center = 175 + radius;
    const orbitRadius = radius * (1 + 525 / EARTH_RADIUS_KM);
    const minElevation = 10;
    const reach = Math.acos(radius * Math.cos(minElevation * DEG) / orbitRadius) / DEG - minElevation;
    const visible = arc(center, orbitRadius, -reach, reach);
    const [[riseX, riseY], [setX, setY]] = [visible[0], visible.at(-1)];
    return html`
        <circle cx="${WIDTH / 2}" cy="${center}" r="${radius}" fill="${EARTH}"/>
        <polygon points="${polyline([[WIDTH / 2, 175], ...visible])}" fill="${AMBER}" fill-opacity="0.12"/>
        <polyline points="${polyline(arc(center, orbitRadius, -21, 21))}" stroke="#ffffff50" stroke-dasharray="4 4" fill="none"/>
        <polyline points="${polyline(visible)}" stroke="${AMBER}" stroke-width="2" fill="none"/>
        ${line(WIDTH / 2, 175, riseX, riseY, '#ffffff40')}${line(WIDTH / 2, 175, setX, setY, '#ffffff40')}
        ${movingDot(visible, 7, INK, 20)}
        <circle cx="${WIDTH / 2}" cy="175" r="6" fill="${AMBER}"/>
        ${text(WIDTH / 2, 204, 'istasyon', { color: INK })}
        ${text(riseX, riseY - 18, 'geçiş başlar')}${text(setX, setY - 18, 'geçiş biter')}
        ${text(WIDTH / 2, 74, 'temas süresi', { color: AMBER })}`;
}

function quietWindow() {
    const at = hour => 90 + hour * 21.5;
    const passes = [
        ['1. uydu', [[1, 1.6], [2.8, 3.3], [9, 9.5], [10.6, 11.2], [20, 20.6], [21.8, 22.2]]],
        ['2. uydu', [[0.2, 0.7], [4, 4.5], [8.2, 8.8], [11.8, 12.2], [19, 19.6], [22.6, 23.2]]],
        ['3. uydu', [[2, 2.6], [5.2, 5.6], [9.8, 10.4], [12.4, 13], [18.6, 19], [20.8, 21.4]]],
    ];
    const [start, end] = [13.8, 17.8];
    return html`
        <rect x="${at(start)}" y="42" width="${at(end) - at(start)}" height="146" fill="${GREEN}" fill-opacity="0.18" stroke="${GREEN}"/>
        ${text((at(start) + at(end)) / 2, 30, 'bakım', { color: GREEN })}
        ${passes.map(([name, spans], row) => html`
            ${text(76, 75 + row * 46, name, { anchor: 'end' })}${line(at(0), 70 + row * 46, at(24), 70 + row * 46, '#ffffff26')}
            ${spans.map(([from, to]) => html`<rect x="${round(at(from))}" y="${60 + row * 46}" width="${round(at(to) - at(from))}" height="20" fill="${AMBER}"/>`)}`)}
        ${[0, 6, 12, 18, 24].map(hour => text(at(hour), 214, `${String(hour).padStart(2, '0')}:00`))}`;
}

const DRAWINGS = {
    dashboard: overview,
    globe: dayAndShadow,
    conjunctions: encounter,
    satellites: elements,
    'map-view': groundTrack,
    'ssa-panel': votes,
    'maneuver-detection': maneuver,
    'ground-scheduling': stationPass,
    'maintenance-analysis': quietWindow,
};

/** Illustration of what a page or the globe computes, as decorative markup; the caption next to it carries the meaning. */
export function helpArt(sectionId) {
    return html`<svg viewBox="0 0 ${WIDTH} ${HEIGHT}" aria-hidden="true">${DRAWINGS[sectionId]()}</svg>`;
}
