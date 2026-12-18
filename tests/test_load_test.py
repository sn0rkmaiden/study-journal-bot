import pytest

from scripts.load_test import run, run_sweep


@pytest.mark.asyncio
async def test_load_report_counts_all_outcomes_without_telegram():
    report = await run(users=3, messages_per_user=2, model_delay=0.01, queue_capacity=8)

    assert report["simulated_users"] == 3
    assert report["total_messages"] == 6
    assert report["rate_limited"] == 3
    assert report["queued"] == 3
    assert report["queue_overload"] == 0
    assert report["model_success"] == 3
    assert report["saved_user_messages"] == 3
    assert report["rate_limited"] + report["queue_overload"] + report["queued"] == report["total_messages"]
    assert report["response_p95_ms"] >= report["response_p50_ms"] >= 0
    assert report["queue_wait_p95_ms"] >= 0


@pytest.mark.asyncio
async def test_sweep_runs_each_requested_user_count():
    reports = await run_sweep(user_counts=(1, 2, 3, 5, 10), messages_per_user=2, model_delay=0)
    assert [report["simulated_users"] for report in reports] == [1, 2, 3, 5, 10]
    assert [report["total_messages"] for report in reports] == [2, 4, 6, 10, 20]
