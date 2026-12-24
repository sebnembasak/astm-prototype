import { apiFetch } from './api.js';

const COLUMNS = 9;  // NORAD id, regime, position (km), velocity (km/s), object type
const STEP_S = 180;
const STEP_MS = STEP_S * 1000;
const RETRY_MS = 5000;
const FRAMES_KEPT = 20;

/**
 * Catalogue positions at any time. The server propagates the catalogue with SGP4 every three
 * minutes; cubic Hermite interpolation in between stays within 45 m of SGP4 in low orbits.
 */
export class Ephemeris {
    #frames = new Map();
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
        this.#fetch(index).then(data => {
            frame.data = data;
            this.#isFailing = false;
        }, error => {
            if (!this.#isFailing) this.#onError(error);  // Retries stay silent.
            this.#isFailing = true;
            setTimeout(() => this.#frames.delete(index), RETRY_MS);
        });
        return frame;
    }

    async #fetch(index) {
        const time = new Date(index * STEP_MS).toISOString();
        const response = await apiFetch(`/orbit/states?time=${encodeURIComponent(time)}`);
        const values = new Float32Array(await response.arrayBuffer());
        const rows = new Map();
        for (let row = 0; row * COLUMNS < values.length; row++) rows.set(values[row * COLUMNS], row);
        return { values, rows, count: rows.size };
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
