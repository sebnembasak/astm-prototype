import threading

import pytest

from backend.jobs import MAX_UNFINISHED_JOBS, JobQueueFullError, JobRunner

SCREENING = "/conjunctions/run-screening"


def test_repeated_request_joins_the_running_job(client, services, run_job, monkeypatch):
    calls, release = [], threading.Event()

    def screening():
        calls.append(1)
        release.wait(timeout=5)
        return {"alerts_saved": 3}
    monkeypatch.setattr(services.conjunction, "run_conjunction_screening", screening)

    first = client.post(SCREENING).json()
    threading.Timer(0.1, release.set).start()
    joined = run_job(SCREENING)

    assert joined["id"] == first["id"]
    assert joined["result"] == {"alerts_saved": 3}
    assert len(calls) == 1


def test_expected_failures_explain_themselves(run_job):
    job = run_job("/maintenance/analyze", {"station_name": "Yok", "duration_hours": 2})

    assert (job["status"], job["error"]) == ("failed", "Yer istasyonu bulunamadı: Yok")


def test_unexpected_failures_hide_details_and_keep_the_worker_alive(services, run_job, monkeypatch):
    def broken():
        raise KeyError("internal detail")
    with monkeypatch.context() as patch:
        patch.setattr(services.conjunction, "run_conjunction_screening", broken)
        assert run_job(SCREENING)["error"] == "Beklenmeyen bir sunucu hatası oluştu."

    assert "güncel TLE yok" in run_job(SCREENING)["error"]


def test_a_full_queue_accepts_no_other_job():
    runner, release = JobRunner(), threading.Event()
    first, *_ = [runner.submit("wait", lambda number: release.wait(5), number=i) for i in range(MAX_UNFINISHED_JOBS)]

    with pytest.raises(JobQueueFullError):
        runner.submit("wait", lambda number: None, number=-1)
    assert runner.submit("wait", lambda number: None, number=0) is first
    release.set()
