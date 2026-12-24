import { html, PC_ACTION, PC_WATCH } from './format.js';

export const PAGE_LIMIT = 50;
/** Primary and secondary object of an encounter. */
export const PAIR_COLORS = ['#ffffff', '#ffc24d'];
export const SERIES_COLORS = [
    '#ffc24d',
    '#7fb2d9',
    '#8fc79a',
    '#c49bd6',
    '#e08e6d',
    '#d9d3c3',
];
const NOTICE_MS = 10000;
const SEARCH_DELAY_MS = 250;

export function showLoading(show, text="İşleniyor...") {
    const el = document.getElementById('loadingOverlay');
    document.getElementById('loadingText').innerText = text;
    el.style.display = show ? 'flex' : 'none';
}

/** Shows a card in the corner; the returned object updates or closes it. */
export function showNotice(text, state = 'running') {
    const card = document.createElement('div');
    card.className = 'notice';
    card.setAttribute('role', 'status');
    document.getElementById('toast-container').appendChild(card);
    const close = () => card.remove();

    const update = (newText, newState) => {
        card.dataset.state = newState;
        card.textContent = newText;
        if (newState === 'running') return;
        card.title = 'Kapatmak için tıklayın';
        card.onclick = close;
        if (newState === 'succeeded') setTimeout(close, NOTICE_MS);
    };
    update(text, state);
    return { update, close };
}

/** Reports a failed action once, however often it is repeated. */
export function showError(action, error) {
    console.error(action, error);
    const text = `${action}: ${error.message}`;
    const isShown = [...document.querySelectorAll('.notice')].some(card => card.textContent === text);
    if (!isShown) showNotice(text, 'failed');
}

/** Replaces the rows of a table with one message, or with the reason they could not be loaded. */
export function showTableMessage(tbodyId, text, error = null) {
    const tbody = document.getElementById(tbodyId);
    const columns = tbody.closest('table').querySelectorAll('thead th').length;
    if (error) console.error(text, error);
    tbody.innerHTML = html`<tr><td colspan="${columns}" class="text-center py-3 ${error ? 'text-danger' : ''}">
        ${error ? `${text}: ${error.message}` : text}</td></tr>`;
}

/** Bar with its value next to it, as markup; `color` is a Bootstrap background class. */
export function percentBar(percent, color) {
    return html`
        <div class="percent-bar">
            <div class="progress"><div class="progress-bar ${color}" style="width: ${percent}%"></div></div>
            <small class="font-mono">%${percent}</small>
        </div>`;
}

/** Renders a pagination control into the given container. */
export function renderPagination(containerId, page, pages, total, onPage) {
    const el = document.getElementById(containerId);
    el.classList.add('pagination-bar');
    el.onclick = event => {
        const button = event.target.closest('button[data-page]');
        if (button) onPage(Number(button.dataset.page));
    };

    if (pages <= 1) {
        el.innerHTML = html`<small>${total.toLocaleString('tr-TR')} kayıt</small>`;
        return;
    }

    // Always show the first and last page plus the current page ±2.
    const visible = new Set([1, pages]);
    for (let i = Math.max(1, page - 2); i <= Math.min(pages, page + 2); i++) visible.add(i);

    const pageButton = (label, target, disabled) => html`
        <button data-page="${target}" class="${label === page ? 'active' : ''}" ${disabled ? html`disabled` : ''}>${label}</button>`;

    const buttons = [pageButton('‹', page - 1, page === 1)];
    let previous = 0;
    for (const number of [...visible].sort((a, b) => a - b)) {
        if (previous && number - previous > 1) buttons.push(html`<span>…</span>`);
        buttons.push(pageButton(number, number, number === page));
        previous = number;
    }
    buttons.push(pageButton('›', page + 1, page === pages));

    el.innerHTML = html`
        <small>${total.toLocaleString('tr-TR')} kayıt &nbsp;·&nbsp; sayfa ${page} / ${pages}</small>
        <div class="pagination-pages">${buttons}</div>`;
}

/** Runs `listener` with the trimmed text once the user pauses typing in a search field. */
export function onSearch(inputId, listener) {
    let timer = null;
    document.getElementById(inputId).addEventListener('input', event => {
        clearTimeout(timer);
        timer = setTimeout(() => listener(event.target.value.trim()), SEARCH_DELAY_MS);
    });
}

export function probabilityLevel(probability) {
    if (probability === null) return 'Olasılık hesaplanmadı';
    return probability >= PC_ACTION ? 'Öncelikli' : probability >= PC_WATCH ? 'İzleniyor' : 'Düşük olasılık';
}

/** Bar from 10⁻¹⁰ to 10⁻² on a log scale, divided at the watch and action levels. */
export function probabilityScale(probability) {
    const percent = Math.min(100, Math.max(0, (Math.log10(probability || 1e-10) + 10) / 8 * 100));
    return html`<div class="probability-scale" role="img" aria-label="${probabilityLevel(probability)}">
        ${probability === null ? '' : html`<i style="left: ${percent}%"></i>`}</div>`;
}
