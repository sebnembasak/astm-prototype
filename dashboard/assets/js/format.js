// Collision probabilities at which operators usually act on, or keep watching, an encounter.
export const PC_ACTION = 1e-4;
export const PC_WATCH = 1e-7;
/** Pairs that fly together on purpose; no collision probability is computed for them. */
export const COMPANION_LABELS = { DOCKING: 'Kenetlenme', FORMATION: 'Formasyon', GEO_NEIGHBOR: 'GEO komşu' };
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
    if (value === null) return 'yok';
    if (value < 1e-10) return html`&lt;10<sup>-10</sup>`;
    const [mantissa, exponent] = value.toExponential(1).split('e');
    return html`${mantissa.replace('.', ',')}×10<sup>${exponent}</sup>`;
}

/** Collision probability as odds with two significant digits, e.g. "1 / 530". */
export function formatOdds(value) {
    if (value === null) return 'yok';
    if (value < 1e-10) return '1 / 10 milyardan az';
    return `1 / ${Number((1 / value).toPrecision(2)).toLocaleString('tr-TR')}`;
}

/** Number in Turkish notation with a fixed number of decimals. */
export function formatNumber(value, digits = 0) {
    return value.toLocaleString('tr-TR', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** Geodetic coordinates in degrees, e.g. "39,9° K, 32,9° D". */
export function formatPosition(lat, lon) {
    return `${formatNumber(Math.abs(lat), 1)}° ${lat < 0 ? 'G' : 'K'}, ${formatNumber(Math.abs(lon), 1)}° ${lon < 0 ? 'B' : 'D'}`;
}

/** Time since `epoch`, in hours for two days and in days after that. */
export function formatAge(epoch) {
    const hours = (Date.now() - Date.parse(epoch)) / 3600000;
    return Math.abs(hours) < 48 ? `${Math.round(hours)} saat` : `${formatNumber(hours / 24)} gün`;
}

/** Distance in km, or in metres below one kilometre. */
export function formatDistance(km) {
    return km < 1
        ? `${Math.round(km * 1000)} m`
        : `${km.toLocaleString('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} km`;
}

/** Speed in km/s, or in m/s below 0.1 km/s. */
export function formatSpeed(kmPerSecond) {
    return kmPerSecond < 0.1
        ? `${(kmPerSecond * 1000).toLocaleString('tr-TR', { maximumFractionDigits: 1 })} m/s`
        : `${kmPerSecond.toLocaleString('tr-TR', { maximumFractionDigits: 1 })} km/s`;
}

/** Timestamps are shown in UTC everywhere; the caller labels them as such. */
export function formatUtcDateTime(value) {
    return new Date(value).toLocaleString('tr-TR', { timeZone: 'UTC' });
}

export function formatUtcTime(value) {
    return new Date(value).toLocaleTimeString('tr-TR', { timeZone: 'UTC' });
}

/** Day and month, e.g. "19 Haz". */
export function formatUtcDay(value) {
    return new Date(value).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short', timeZone: 'UTC' });
}

/** GCAT state codes that differ from ISO 3166, and organisations. */
const GCAT_REGIONS = {
    B: 'BE', CYM: 'KY', D: 'DE', E: 'ES', F: 'FR', I: 'IT', J: 'JP', L: 'LU', N: 'NO', P: 'PT', S: 'SE', T: 'TH',
    UAE: 'AE', UK: 'GB',
};
const GCAT_ORGANISATIONS = {
    SU: 'Sovyetler Birliği', 'I-ARAB': 'Arabsat', 'I-ESA': 'ESA', 'I-EU': 'Avrupa Birliği', 'I-EUM': 'EUMETSAT',
    'I-RASC': 'RascomStar',
};
const regionNames = new Intl.DisplayNames('tr', { type: 'region' });

/** Turkish name of a GCAT state code; an unknown code is returned as it is. */
export function countryName(code) {
    const region = GCAT_REGIONS[code] ?? code;
    return GCAT_ORGANISATIONS[code] ?? (/^[A-Z]{2}$/.test(region) ? regionNames.of(region) : code);
}
