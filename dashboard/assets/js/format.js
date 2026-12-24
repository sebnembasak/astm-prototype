// Collision probabilities at which operators usually act on, or keep watching, an encounter.
export const PC_ACTION = 1e-4;
export const PC_WATCH = 1e-7;
const HTML_ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

/** Escapes a value for HTML text or a quoted attribute; null and undefined become ''. */
function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => HTML_ESCAPES[ch]);
}

/** Markup produced by `html`, inserted into other templates without being escaped again. */
class SafeHtml {
    constructor(markup) { this.markup = markup; }
    toString() { return this.markup; }
}

/**
 * Tagged template for markup: every interpolated value is escaped unless it is itself
 * the result of `html`. Arrays are rendered item by item.
 */
export function html(strings, ...values) {
    const render = value => value instanceof SafeHtml ? value.markup
        : Array.isArray(value) ? value.map(render).join('')
        : escapeHtml(value);
    return new SafeHtml(strings.reduce(
        (out, part, i) => out + part + (i < values.length ? render(values[i]) : ''), ''));
}

/** Collision probability in scientific notation, as markup. */
export function formatProbability(value) {
    if (value === null) return '—';
    if (value < 1e-10) return html`&lt;10<sup>-10</sup>`;
    const [mantissa, exponent] = value.toExponential(1).split('e');
    return html`${mantissa.replace('.', ',')}×10<sup>${exponent}</sup>`;
}

/** Timestamps are shown in UTC everywhere; the caller labels them as such. */
export function formatUtcDateTime(value) {
    return new Date(value).toLocaleString('tr-TR', { timeZone: 'UTC' });
}

export function formatUtcTime(value) {
    return new Date(value).toLocaleTimeString('tr-TR', { timeZone: 'UTC' });
}
