const listeners = {};

/** Runs `listener` every time the section is opened. */
export function onSectionShown(id, listener) {
    listeners[id] = listener;
}

export function showSection(id) {
    document.querySelectorAll('.content-section').forEach(el => el.classList.toggle('d-none', el.id !== id));
    document.querySelectorAll('.nav-item').forEach(el => el.classList.toggle('active', el.dataset.section === id));
    listeners[id]?.();
}
