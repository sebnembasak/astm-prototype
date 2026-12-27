import { apiJson } from '../api.js';
import { downloadCdm, openManeuverModal } from '../encounter_actions.js';
import { Ephemeris, positionOf, stateOf } from '../ephemeris.js';
import {
    COMPANION_LABELS, formatDistance, formatNumber, formatOdds, formatProbability, formatSpeed, formatUtcDateTime, formatUtcTime,
    html, PC_ACTION, PC_WATCH,
} from '../format.js';
import { onSectionShown, showSection } from '../navigation.js';
import { heightAbove } from '../geodesy.js';
import { drawTimeline, timeAt } from '../timeline.js';
import { probabilityScale, showError } from '../ui.js';

const LISTED_EVENTS = 500;
const LISTED_ROWS = 60;
const LOOK_AHEAD_MS = 2 * 3600 * 1000;  // Period covered by a screening
const APPROACH_MS = 9 * 60 * 1000;
const FLARE_MS = 5 * 60 * 1000;
const NEAR_MS = 45 * 1000;
const SPEEDS = [1, 60, 300];
const SEEK_MS = 60 * 1000;
const PICK_MS = 80;
const CLICK_PX = 6;  // A longer movement turns the globe.
const TYPE_NAMES = ['Uydu', 'Roket gövdesi', 'Enkaz', 'Kimliği belirsiz'];

const $ = id => document.getElementById(id);
const section = $('dashboard');
const ephemeris = new Ephemeris(error => showError('Uydu konumları alınamadı', error));

let globe = null;
let globeModule = null;
let events = [];
let windowStart = Date.now();
let windowEnd = windowStart + LOOK_AHEAD_MS;
let clock = Date.now();
let speed = 60;
let isPlaying = !matchMedia('(prefers-reduced-motion: reduce)').matches;
let selected = null;
let stopAt = null;
let group = null;
let lastFrame = 0;
let pointer = null;  // Position over the globe, while no button is pressed
let pickedAt = 0;
let hovered = null;  // NORAD ids of the object under the pointer and of the one whose orbit is drawn
let traced = null;
const names = new Map();

export async function loadAppVersion() {
    try {
        const { version, public_demo: isPublicDemo } = await apiJson('/health');
        $('app-version').innerText = `v${version}`;
        $('demo-note').hidden = !isPublicDemo;
    } catch (e) {
        console.error('Sürüm bilgisi alınamadı', e);
    }
}

/** Opens the overview for the first time. */
export async function showDashboard() {
    await loadDashboardStats();
    try {
        // Loaded on demand: the rest of the dashboard also works without WebGL or the 3D library.
        globeModule = await import('../globe.js');
        globe = new globeModule.Globe($('globe'));
        globe.showOverview(clock, true);
        renderGroups();
        requestAnimationFrame(tick);
    } catch (e) {
        showError('3B görünüm açılamadı', e);
    }
}

/** Reads the last screening and restarts the clock. */
export async function loadDashboardStats() {
    try {
        const count = probability => apiJson(`/conjunctions/alerts?limit=1&min_probability=${probability}`);
        const [latest, priority, watched, maneuvers] = await Promise.all([
            apiJson(`/conjunctions/alerts?limit=${LISTED_EVENTS}`),
            count(PC_ACTION), count(PC_WATCH), apiJson('/maneuver-detection/events?limit=1'),
        ]);
        events = latest.items.map(alert => ({ ...alert, time: Date.parse(alert.tca) }));
        // An encounter can precede the end of the screening that found it.
        const screenedAt = events.length ? Date.parse(events[0].created_at) : Date.now();
        const times = events.map(event => event.time);
        windowStart = Math.min(screenedAt, ...times);
        windowEnd = Math.max(screenedAt + LOOK_AHEAD_MS, ...times);
        const isCurrent = Date.now() < windowEnd;
        clock = isCurrent ? Date.now() : screenedAt;
        ephemeris.clear();
        renderSummary({ priority: priority.total, watched: watched.total, total: latest.total, maneuvers: maneuvers.total, isCurrent });
        select(null);
    } catch (e) {
        showError('Durum bilgisi yüklenemedi', e);
    }
}

function renderSummary({ priority, watched, total, maneuvers, isCurrent }) {
    const count = value => value.toLocaleString('tr-TR');
    const hours = [windowStart, windowEnd].map(time => formatUtcTime(time).slice(0, 5)).join(' - ');
    // Alerts saved by early versions have no probability.
    const isRanked = events.some(event => event.collision_probability !== null);
    $('stat-priority').textContent = count(isRanked ? priority : total);
    $('stat-label').textContent = isRanked ? 'öncelikli yakınlaşma' : 'yakınlaşma';
    $('stat-details').textContent = !events.length
        ? 'Kayıtlı yakınlaşma yok. Taramayı başlatın.'
        : isRanked
            ? `${hours} UTC arasında ${count(total)} geçiş, ${count(watched - priority)} tanesi izleniyor. Arşivde ${count(maneuvers)} manevra var.`
            : `${hours} UTC arası. Bu kayıtlarda çarpışma olasılığı yok. TLE'leri güncelleyip taramayı yeniden başlatın.`;
    const age = Math.floor((Date.now() - windowStart) / 86400000);
    $('data-age').textContent = events.length && !isCurrent
        ? `Son tarama ${age ? `${age} gün önce` : 'bugün'} yapıldı, konumlar o ana ait.` : '';
}

function renderEvents() {
    $('event-list').innerHTML = html`${events.slice(0, LISTED_ROWS).map((event, i) => html`
        <button type="button" class="event ${event === selected ? 'selected' : ''}" data-index="${i}">
            <span>${event.sat1_name}</span>
            <span class="${event.collision_probability >= PC_ACTION ? 'priority' : ''}">${event.collision_probability === null ? '' : formatProbability(event.collision_probability)}</span>
            <span>${event.sat2_name}</span>
            <small>${formatUtcTime(event.tca)}</small>
        </button>`)}`;
}

function renderTimeline() {
    drawTimeline($('timeline'), { events, start: windowStart, end: windowEnd, selected });
}

function renderGroups() {
    $('regimes').innerHTML = html`${globeModule.OBJECT_GROUPS.map(({ label }, i) => html`
        <button type="button" data-group="${i}" aria-pressed="${i === group}">${label} <b></b></button>`)}`;
}

/** Objects of each group with a recent TLE, counted in the loaded frame. */
function renderGroupCounts({ from }) {
    const states = Array.from(from.rows.keys(), noradId => stateOf(from, noradId));
    const totals = globeModule.OBJECT_GROUPS.map(({ includes }) => states.filter(includes).length);
    $('regimes').querySelectorAll('b').forEach((el, i) => { el.textContent = totals[i].toLocaleString('tr-TR'); });
}

async function select(event) {
    selected = event;
    traced = null;
    stopAt = null;
    group = null;
    section.classList.toggle('has-selection', Boolean(event));
    renderEvents();
    renderTimeline();
    if (globeModule) renderGroups();
    if (!event) {
        globe?.showOverview(clock);
        return;
    }

    renderEncounter(event, null);
    try {
        const encounter = await apiJson(`/conjunctions/alerts/${event.id}/encounter`);
        if (selected !== event) return;
        renderEncounter(event, encounter);
        clock = Math.max(windowStart, event.time - APPROACH_MS);
        stopAt = event.time;
        isPlaying = true;
        globe?.showEncounter(encounter.objects);
    } catch (e) {
        if (selected === event) showError('Yakınlaşma çizilemedi', e);
    }
}

/** Opens the overview with an alert from another page. */
export function watchEncounter(alert) {
    showSection('dashboard');
    select(events.find(({ id }) => id === alert.id) ?? { ...alert, time: Date.parse(alert.tca) });
}

function renderRisk(probability) {
    return html`
        <div class="odds">${formatOdds(probability)}</div>
        <p>${probability === null
            ? 'çarpışma olasılığı hesaplanmadı' : html`tahmini çarpışma olasılığı (${formatProbability(probability)})`}</p>
        ${probabilityScale(probability)}
        <div class="scale-labels"><span>düşük</span><span>izlenir</span><span>öncelikli</span></div>`;
}

function renderEncounter(event, encounter) {
    const probability = event.collision_probability;
    const range = values => values[0] === values[1] ? values[0] : values.join(' / ');
    const pending = '…';
    const companion = COMPANION_LABELS[event.event_type];
    $('encounter').innerHTML = html`
        <button type="button" class="close-encounter" data-encounter="close" aria-label="Kapat">×</button>
        <h2><i class="first"></i>${event.sat1_name}<br><i class="second"></i>${event.sat2_name}</h2>
        ${companion ? html`<p>${companion}: birlikte uçan çift, çarpışma riski hesaplanmaz.</p>` : renderRisk(probability)}
        <dl class="facts">
            <dt>Tahmini mesafe</dt><dd>${formatDistance(event.miss_distance_km)}</dd>
            <dt>Konum belirsizliği (1σ)</dt><dd>${encounter ? `± ${formatDistance(encounter.miss_sigma_km)}` : pending}</dd>
            <dt>En yakın geçiş</dt><dd>${formatUtcTime(event.tca)} UTC</dd>
            <dt>Bağıl hız</dt><dd>${formatSpeed(event.rel_velocity_km_s)}</dd>
            <dt>İrtifa</dt><dd>${encounter ? `${range(encounter.objects.map(o => Math.round(o.altitude_km).toLocaleString('tr-TR')))} km` : pending}</dd>
            <dt>TLE yaşı</dt><dd>${encounter ? `${range(encounter.objects.map(o => Math.round(o.tle_age_days * 24)))} saat` : pending}</dd>
        </dl>
        ${companion ? '' : html`<div class="encounter-actions">
            <button type="button" class="btn btn-primary" data-encounter="maneuver">Manevra hesapla</button>
            <button type="button" class="btn btn-secondary" data-encounter="cdm">CDM indir</button>
        </div>`}`;
}

function seek(time) {
    clock = Math.min(windowEnd, Math.max(windowStart, time));
    stopAt = null;
}

function advanceClock(elapsedMs) {
    if (!isPlaying) return;
    clock += elapsedMs * speed;
    if (stopAt !== null && clock >= stopAt) {
        clock = stopAt;
        stopAt = null;
        isPlaying = false;
    }
    if (clock > windowEnd) clock = windowStart;
}

function placeLabel(id, positionKm, text) {
    const el = $(id);
    const point = positionKm && text ? globe.project(positionKm) : null;
    el.hidden = !point;
    if (!point) return;
    el.textContent = text;
    el.style.transform = `translate(${point.x + 12}px, ${point.y - 10}px)`;
}

/** Names the selected pair, or marks the priority events that are about to happen. */
function renderLabels(interval) {
    const isNear = selected && Math.abs(clock - selected.time) < NEAR_MS;
    const position = key => selected && positionOf(interval, selected[key]);
    placeLabel('label-first', position('sat1_norad_id'), isNear ? '' : selected?.sat1_name);
    placeLabel('label-second', position('sat2_norad_id'), isNear ? '' : selected?.sat2_name);
    placeLabel('label-meeting', position('sat1_norad_id'), isNear ? 'En yakın geçiş' : '');

    const upcoming = selected || group !== null ? [] : events.filter(event =>
        event.collision_probability >= PC_ACTION && Math.abs(clock - event.time) < FLARE_MS);
    const flares = $('flares');
    while (flares.children.length < upcoming.length) flares.append(document.createElement('i'));
    [...flares.children].forEach((el, i) => {
        const at = upcoming[i] && positionOf(interval, upcoming[i].sat1_norad_id);
        const point = at && globe.project(at);
        el.hidden = !point;
        if (point) el.style.transform = `translate(${point.x}px, ${point.y}px)`;
    });
}

/** Name of an object, or null until it has been read. */
function nameOf(noradId) {
    if (!names.has(noradId)) {
        names.set(noradId, null);
        apiJson(`/tle/${noradId}`).then(({ sat_name: name }) => names.set(noradId, name), () => names.delete(noradId));
    }
    return names.get(noradId);
}

/** Describes the object under the pointer, or else the one whose orbit is drawn. */
function renderObjectLabel(interval, now) {
    if (pointer && now - pickedAt > PICK_MS) {
        pickedAt = now;
        hovered = globe.pick(pointer.x, pointer.y, interval);
        $('globe').classList.toggle('over-object', hovered !== null);
    }
    const noradId = hovered ?? traced;
    const position = noradId && positionOf(interval, noradId);
    const point = position && globe.project(position);
    const label = $('label-object');
    label.hidden = !point;
    if (!point) return;
    const name = nameOf(noradId) ?? `NORAD ${noradId}`;
    const type = TYPE_NAMES[stateOf(interval.from, noradId)[8]];
    label.innerHTML = html`<b>${name}</b><small>${type}, ${formatNumber(heightAbove(position))} km</small>`;
    const isFlipped = point.x > $('globe').clientWidth - 240;
    label.classList.toggle('flipped', isFlipped);
    label.style.transform = `translate(${point.x}px, ${point.y}px)${isFlipped ? ' translateX(-100%)' : ''}`;
}

/** Draws the orbit of the clicked object; a click beside the objects removes it. */
async function trace(noradId) {
    traced = noradId;
    if (noradId === null) {
        globe.traceOrbit(null);
        return;
    }
    try {
        const orbit = await apiJson(`/orbit/current/${noradId}`);
        if (traced === noradId) globe.traceOrbit(orbit);
    } catch (e) {
        showError('Yörünge çizilemedi', e);
    }
}

let countedIndex = null;

function tick(now) {
    requestAnimationFrame(tick);
    const elapsed = Math.min(100, now - lastFrame);
    lastFrame = now;
    if (!section.offsetWidth) return;

    // The clock waits while positions are loading, so nothing is drawn at a wrong place.
    const interval = ephemeris.interval(clock);
    $('globe-loading').hidden = Boolean(interval);
    if (interval) {
        if (interval.index !== countedIndex) {
            countedIndex = interval.index;
            renderGroupCounts(interval);
        }
        globe.render(clock, interval);
        renderLabels(interval);
        renderObjectLabel(interval, now);
        advanceClock(elapsed);
    }
    $('clock').textContent = formatUtcDateTime(clock);
    $('play').textContent = isPlaying ? 'Duraklat' : 'Oynat';
    $('playhead').style.setProperty('--at', (clock - windowStart) / (windowEnd - windowStart));
}

const pointerIn = event => {
    const { left, top } = $('globe').getBoundingClientRect();
    return { x: event.clientX - left, y: event.clientY - top };
};
let pressed = null;
$('globe').addEventListener('pointermove', event => {
    pointer = event.pointerType === 'mouse' && !event.buttons ? pointerIn(event) : null;
});
$('globe').addEventListener('pointerleave', () => { pointer = null; hovered = null; });
$('globe').addEventListener('pointerdown', event => {
    pressed = pointerIn(event);
    pointer = null;
    hovered = null;
});
$('globe').addEventListener('pointerup', event => {
    const { x, y } = pointerIn(event);
    if (selected || !pressed || Math.hypot(x - pressed.x, y - pressed.y) > CLICK_PX) return;
    const interval = ephemeris.interval(clock);
    const noradId = interval && globe?.pick(x, y, interval);
    if (noradId || traced) trace(noradId || null);
});
$('event-list').addEventListener('click', event => {
    const row = event.target.closest('.event');
    if (row) select(events[Number(row.dataset.index)]);
});
$('encounter').addEventListener('click', event => {
    const action = event.target.closest('[data-encounter]')?.dataset.encounter;
    if (action === 'close') select(null);
    else if (action === 'maneuver') openManeuverModal(selected);
    else if (action === 'cdm') downloadCdm(selected.id);
});
$('regimes').addEventListener('click', event => {
    const button = event.target.closest('[data-group]');
    if (!button) return;
    const index = Number(button.dataset.group);
    const next = index === group ? null : index;
    select(null);
    group = next;
    if (next !== null) globe.showGroup(next);
    renderGroups();
    countedIndex = null;
});
$('play').addEventListener('click', () => { isPlaying = !isPlaying; stopAt = null; });
$('speed').addEventListener('click', () => {
    speed = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length];
    $('speed').textContent = speed === 1 ? 'Gerçek hız' : `${speed}× hız`;
});
$('timeline').addEventListener('click', event => {
    const { time, nearest } = timeAt($('timeline'), event, { events, start: windowStart, end: windowEnd });
    if (nearest) select(nearest);
    else seek(time);
});
$('timeline').addEventListener('keydown', event => {
    const step = { ArrowLeft: -SEEK_MS, ArrowRight: SEEK_MS }[event.key];
    if (step) seek(clock + step);
});
new ResizeObserver(renderTimeline).observe($('timeline'));
document.fonts.ready.then(renderTimeline);
onSectionShown('dashboard', renderTimeline);
