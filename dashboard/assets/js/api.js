const API_KEY_HEADER = 'X-API-Key';
const API_KEY_STORAGE = 'astm.apiKey';

/** Error answer of the API; its message can be shown to the user. */
class ApiError extends Error {
    constructor(message, status) {
        super(message);
        this.status = status;
    }
}

/** The server could not be reached. */
export class ConnectionError extends Error {
    constructor(cause) {
        super('Sunucuya ulaşılamadı.', { cause });
    }
}

/** Calls the API and returns the response; throws an Error with a readable message on any failure. */
export async function apiFetch(path, options) {
    let res;
    try {
        res = await fetch(path, options);
    } catch (e) {
        throw new ConnectionError(e);
    }
    if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        // Validation errors carry a list instead of a message.
        const message = typeof body.detail === 'string' ? body.detail : `Sunucu isteği reddetti (${res.status}).`;
        throw new ApiError(message, res.status);
    }
    return res;
}

export async function apiJson(path, options) {
    return (await apiFetch(path, options)).json();
}

/** Asks the operator for the API key; resolves to null when cancelled. */
function requestApiKey(message) {
    return new Promise(resolve => {
        const modalEl = document.getElementById('apiKeyModal');
        const form = document.getElementById('apiKeyForm');
        const input = document.getElementById('apiKeyInput');
        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
        let key = null;

        const onSubmit = event => {
            event.preventDefault();
            key = input.value.trim() || null;
            modal.hide();
        };

        document.getElementById('apiKeyMessage').textContent = message;
        input.value = '';
        form.addEventListener('submit', onSubmit);
        modalEl.addEventListener('shown.bs.modal', () => input.focus(), { once: true });
        modalEl.addEventListener('hidden.bs.modal', () => {
            form.removeEventListener('submit', onSubmit);
            resolve(key);
        }, { once: true });
        modal.show();
    });
}

/** Calls a protected endpoint with the session's API key, if there is one, and returns the JSON body. */
export function protectedJson(path, options = {}) {
    const key = sessionStorage.getItem(API_KEY_STORAGE);
    return apiJson(path, key ? { ...options, headers: { ...options.headers, [API_KEY_HEADER]: key } } : options);
}

/** Like `protectedJson`, but asks for the key when the server requires one or rejects the stored one. */
export async function authorizedJson(path, options) {
    for (;;) {
        try {
            return await protectedJson(path, options);
        } catch (e) {
            if (e.status !== 401) throw e;
            const isRejected = sessionStorage.getItem(API_KEY_STORAGE) !== null;
            sessionStorage.removeItem(API_KEY_STORAGE);
            const key = await requestApiKey(isRejected
                ? 'API anahtarı geçersiz, lütfen tekrar girin.' : 'Bu sunucuda işlem başlatmak için API anahtarı gerekiyor.');
            if (!key) throw new Error('API anahtarı girilmedi.');
            sessionStorage.setItem(API_KEY_STORAGE, key);
        }
    }
}
