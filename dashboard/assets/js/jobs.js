import { authorizedJson, ConnectionError, protectedJson } from './api.js';
import { showNotice } from './ui.js';

const JOBS_STORAGE = 'astm.jobs';
const JOB_POLL_MS = 1000;
const RECONNECT_MS = 5000;
const handlers = {};
const trackedJobs = new Set();

/**
 * Sets what the page does for one kind of background job: `label` names it, `done` handles the
 * result and returns the closing message; `started` and `failed` are optional.
 */
export function registerJob(kind, handler) {
    handlers[kind] = handler;
}

function storedJobs() {
    return JSON.parse(sessionStorage.getItem(JOBS_STORAGE) ?? '[]');
}

/** Starts a background operation and follows it until it has finished. */
export async function startJob(path, body = {}) {
    try {
        const job = await authorizedJson(path, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        await followJob(job);
    } catch (e) {
        showNotice(e.message, 'failed');
    }
}

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

/** Reads a job; keeps trying while the server is unreachable, because the job goes on without the page. */
async function fetchJob(id, onDisconnected) {
    for (;;) {
        try {
            return await authorizedJson(`/jobs/${id}`);
        } catch (e) {
            if (!(e instanceof ConnectionError)) throw e;
            onDisconnected();
            await sleep(RECONNECT_MS);
        }
    }
}

/** Polls a job without blocking the page. Its id is stored so that a reload can resume it. */
async function followJob(job) {
    if (trackedJobs.has(job.id)) return;  // The server returned a job that is already running.
    const { id, kind } = job;
    const { label, started, done, failed } = handlers[kind];
    const notice = showNotice(label);
    trackedJobs.add(id);
    sessionStorage.setItem(JOBS_STORAGE, JSON.stringify([...storedJobs().filter(j => j.id !== id), { id, kind }]));
    started?.();

    try {
        while (job.status !== 'succeeded' && job.status !== 'failed') {
            if (job.status === 'running') {
                const seconds = Math.max(0, Math.round((Date.now() - new Date(job.started_at)) / 1000));
                notice.update(`${label} sürüyor (${seconds} sn)`, 'running');
            } else {
                notice.update(`${label} sırada bekliyor`, 'running');
            }
            await sleep(JOB_POLL_MS);
            job = await fetchJob(id, () => notice.update(`${label}: bağlantı koptu, yeniden deneniyor`, 'running'));
        }
        if (job.status === 'failed') throw new Error(job.error);
        notice.update(done(job.result), 'succeeded');
    } catch (e) {
        console.error(`${kind}:`, e);
        failed?.();
        notice.update(`${label} başarısız: ${e.message}`, 'failed');
    } finally {
        trackedJobs.delete(id);
        sessionStorage.setItem(JOBS_STORAGE, JSON.stringify(storedJobs().filter(j => j.id !== id)));
    }
}

/** Follows the jobs this page started before a reload, and those the server started itself. */
export async function resumeJobs() {
    storedJobs().forEach(({ id, kind }) => followJob({ id, kind, status: 'queued' }));
    // Visitors of a server that requires a key may not see its jobs.
    const running = await protectedJson('/jobs').catch(() => []);
    running.forEach(followJob);
}
