from __future__ import annotations

import pytest

from app.core.config import Settings, validate_runtime_settings
from app.core.metrics import increment, observe, reset_metrics


def test_production_config_rejects_insecure_defaults():
    settings = Settings(
        environment="production",
        jwt_secret="CHANGE_ME_32_BYTES_MINIMUM",
        kek_master_key="",
        run_jobs_inline=True,
        cookie_secure=False,
    )
    with pytest.raises(RuntimeError, match="unsafe production configuration"):
        validate_runtime_settings(settings)


def test_production_config_accepts_hardened_settings():
    settings = Settings(
        environment="production",
        jwt_secret="x" * 48,
        kek_master_key="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        run_jobs_inline=False,
        cookie_secure=True,
    )
    validate_runtime_settings(settings)


async def test_request_id_is_echoed(client):
    response = await client.get("/health", headers={"X-Request-ID": "test-request-123"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "test-request-123"


async def test_metrics_endpoint_renders_counters_and_summaries(client):
    reset_metrics()
    increment("test_counter_total", 2, kind="unit")
    observe("test_duration_seconds", 0.25)

    response = await client.get("/metrics")

    assert response.status_code == 200
    assert 'recolly_test_counter_total{kind="unit"} 2' in response.text
    assert "recolly_test_duration_seconds_count 1" in response.text
    assert "recolly_test_duration_seconds_sum 0.25" in response.text
    assert "recolly_index_queue_depth" in response.text
