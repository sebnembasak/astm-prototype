import { html } from './format.js';

export const PAGE_LIMIT = 50;
export const NEON_COLORS = [
    '#00f3ff',
    '#bc13fe',
    '#0aff60',
    '#ffae00',
    '#ff0055',
    '#ffff00'
];
const NOTICE_MS = 10000;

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

/** Renders a pagination control into the given container. */
export function renderPagination(containerId, page, pages, total, onPage) {
    const el = document.getElementById(containerId);
    if (!el) return;

    el.style.cssText = [
        'display:flex', 'justify-content:space-between', 'align-items:center',
        'padding:10px 2px 0', 'border-top:1px solid rgba(255,255,255,0.07)',
        'margin-top:6px'
    ].join(';');

    el.onclick = event => {
        const button = event.target.closest('button[data-page]');
        if (button && !button.disabled) onPage(Number(button.dataset.page));
    };

    if (pages <= 1) {
        el.innerHTML = html`<small style="color:rgba(255,255,255,0.35);font-size:12px">${total.toLocaleString()} kayıt</small><span></span>`;
        return;
    }

    // Always show the first and last page plus the current page ±2.
    const visible = new Set([1, pages]);
    for (let i = Math.max(1, page - 2); i <= Math.min(pages, page + 2); i++) visible.add(i);
    const sorted = [...visible].sort((a, b) => a - b);

    const btnStyle = (active, disabled) => [
        'min-width:30px', 'height:26px', 'padding:0 6px',
        'border-radius:5px', 'font-size:12px', 'cursor:' + (disabled ? 'default' : 'pointer'),
        'transition:all 0.15s', 'margin:0 2px', 'border:1px solid',
        active
            ? 'border-color:#00f3ff;background:rgba(0,243,255,0.15);color:#00f3ff'
            : disabled
                ? 'border-color:rgba(255,255,255,0.08);background:transparent;color:rgba(255,255,255,0.2)'
                : 'border-color:rgba(255,255,255,0.12);background:transparent;color:rgba(255,255,255,0.6)',
    ].join(';');

    const pageButton = (label, targetPage, active, disabled) =>
        html`<button data-page="${targetPage}" ${disabled ? html`disabled` : ''}
            style="${btnStyle(active, disabled)}">${label}</button>`;

    const inner = [pageButton('‹', page - 1, false, page === 1)];
    let prev = 0;
    for (const p of sorted) {
        if (prev && p - prev > 1)
            inner.push(html`<span style="color:rgba(255,255,255,0.25);padding:0 3px;font-size:12px">…</span>`);
        inner.push(pageButton(p, p, p === page, p === page));
        prev = p;
    }
    inner.push(pageButton('›', page + 1, false, page === pages));

    el.innerHTML = html`
        <small style="color:rgba(255,255,255,0.35);font-size:12px">
            ${total.toLocaleString()} kayıt &nbsp;·&nbsp; sayfa ${page} / ${pages}
        </small>
        <div style="display:flex;align-items:center">${inner}</div>
    `;
}
