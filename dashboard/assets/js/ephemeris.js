import { apiJson } from './api.js';

const COLUMNS = 9;  // NORAD id, regime, position (km), velocity (km/s), object type
const STEP_S = 180;
const STEP_MS = STEP_S * 1000;
const RETRY_MS = 5000;
const FRAMES_KEPT = 20;
const MAX_TLE_AGE_MINUTES = 3 * 1440;
const UNIX_EPOCH_JD = 2440587.5;
const BUSY_MS = 8;  // Longest uninterrupted calculation, so that the animation stays smooth
const CHECK_EVERY = 100;  // Objects calculated between two looks at the time

/** Calls `visit` for 0 to `count` - 1 with pauses for drawing. */
async function inSlices(count, visit) {
    let start = performance.now();
    for (let i = 0; i < count; i++) {
        visit(i);
        if (i % CHECK_EVERY === 0 && performance.now() - start > BUSY_MS) {
            await new Promise(resolve => setTimeout(resolve));
            start = performance.now();
        }
    }
}

/**
 * Catalogue positions at any time. The orbits are downloaded once and propagated here with SGP4 every
 * three minutes; cubic Hermite interpolation in between stays within 45 m of SGP4 in low orbits.
 */
export class Ephemeris {
    #frames = new Map();
    #catalogue = null;
    #onError;
    #isFailing = false;

    constructor(onError) {
        this.#onError = onError;
    }

    /** Frames around `time` and the position between them (0-1), or null while they are loading. */
    interval(time) {
        const index = Math.floor(time / STEP_MS);
        const [from, to] = [index, index + 1, index + 2].map(i => this.#frame(i));
        return from && to ? { index, from, to, fraction: time / STEP_MS - index, stepSeconds: STEP_S } : null;
    }

    /** Forgets everything, because the catalogue has changed. */
    clear() {
        this.#frames.clear();
        this.#catalogue = null;
    }

    #frame(index) {
        const frame = this.#frames.get(index) ?? this.#load(index);
        // Used frames move to the end, so that the least recently used one is dropped first.
        this.#frames.delete(index);
        this.#frames.set(index, frame);
        if (this.#frames.size > FRAMES_KEPT) this.#frames.delete(this.#frames.keys().next().value);
        return frame.data;
    }

    #load(index) {
        const frame = { data: null };
        this.#propagate(index).then(data => {
            frame.data = data;
            this.#isFailing = false;
        }, error => {
            if (!this.#isFailing) this.#onError(error);  // Retries stay silent.
            this.#isFailing = true;
            setTimeout(() => this.#frames.delete(index), RETRY_MS);
        });
        return frame;
    }

    async #propagate(index) {
        this.#catalogue ??= this.#fetchCatalogue();
        const catalogue = this.#catalogue;
        try {
            const { sgp4, objects } = await catalogue;
            const minutes = index * STEP_MS / 60000;
            const values = new Float32Array(objects.length * COLUMNS);
            const rows = new Map();
            await inSlices(objects.length, i => {
                const { noradId, regime, type, satrec, epochMinutes } = objects[i];
                const age = minutes - epochMinutes;
                const state = Math.abs(age) <= MAX_TLE_AGE_MINUTES ? sgp4(satrec, age) : null;
                if (!state) return;
                const { position: r, velocity: v } = state;
                values.set([noradId, regime, r.x, r.y, r.z, v.x, v.y, v.z, type], rows.size * COLUMNS);
                rows.set(noradId, rows.size);
            });
            return { values, rows, count: rows.size };
        } catch (e) {
            if (this.#catalogue === catalogue) this.#catalogue = null;
            throw e;
        }
    }

    async #fetchCatalogue() {
        const [{ sgp4, twoline2satrec }, orbits] = await Promise.all([import('satellite.js'), apiJson('/orbit/catalogue')]);
        const objects = [];
        await inSlices(orbits.norad_ids.length, i => {
            const satrec = twoline2satrec(orbits.lines1[i], orbits.lines2[i]);
            objects.push({
                noradId: orbits.norad_ids[i], regime: orbits.regimes[i], type: orbits.types[i],
                satrec, epochMinutes: (satrec.jdsatepoch - UNIX_EPOCH_JD) * 1440,
            });
        });
        return { sgp4, objects };
    }
}

/** State columns of one object in a frame, or null if it has no usable TLE there. */
export function stateOf(frame, noradId) {
    const row = frame.rows.get(noradId);
    return row === undefined ? null : frame.values.subarray(row * COLUMNS, (row + 1) * COLUMNS);
}

/** TEME position (km) of one object within an interval, or null. */
export function positionOf(interval, noradId) {
    const from = stateOf(interval.from, noradId);
    const to = stateOf(interval.to, noradId);
    if (!from || !to) return null;
    const { fraction: s, stepSeconds: h } = interval;
    const a = (1 + 2 * s) * (1 - s) ** 2;
    const b = s * (1 - s) ** 2 * h;
    const c = s * s * (3 - 2 * s);
    const d = s * s * (s - 1) * h;
    return [2, 3, 4].map(i => a * from[i] + b * from[i + 3] + c * to[i] + d * to[i + 3]);
}
