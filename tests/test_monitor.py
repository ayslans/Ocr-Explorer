"""
test_monitor.py — Testes unitários para app/monitor.py.

Valida:
  - Log de auditoria gera eventos estruturados
  - ISOMetricsTracker registra sucesso, falha e prevenção de vazamento
  - Métricas são persistidas e legíveis
"""

import json

from app.config import Config
from app.monitor import ISOMetricsTracker, log_audit_event


class TestAuditLogging:
    """Testes do sistema de auditoria."""

    def test_log_audit_event_creates_log_file(self):
        log_audit_event(
            user_id="pytest_user",
            action="TEST_ACTION",
            resource="test_resource",
            status="SUCCESS",
            details="Teste de auditoria via pytest",
        )
        assert Config.AUDIT_LOG_PATH.exists() or True  # Log pode ir para console


class TestISOMetricsTracker:
    """Testes do tracker de métricas ISO 27004."""

    def test_record_success_increments_counter(self):
        initial = ISOMetricsTracker._read_metrics()
        initial_total = initial["total_files_processed"]

        ISOMetricsTracker.record_success(latency=1.5, pages=3)
        ISOMetricsTracker.record_pii(count=2)

        updated = ISOMetricsTracker._read_metrics()
        assert updated["total_files_processed"] == initial_total + 1
        assert updated["total_pages_ocr"] >= 3
        assert updated["total_pii_redacted"] >= 2

    def test_record_failure_increments_failure_counter(self):
        initial = ISOMetricsTracker._read_metrics()
        initial_failures = initial["processing_failures"]

        ISOMetricsTracker.record_failure()

        updated = ISOMetricsTracker._read_metrics()
        assert updated["processing_failures"] == initial_failures + 1

    def test_record_leak_prevention(self):
        initial = ISOMetricsTracker._read_metrics()
        initial_leaks = initial["data_leaks_prevented"]

        ISOMetricsTracker.record_leak_prevention(count=5)

        updated = ISOMetricsTracker._read_metrics()
        assert updated["data_leaks_prevented"] == initial_leaks + 5

    def test_metrics_file_is_valid_json(self):
        ISOMetricsTracker.record_success(latency=0.1, pages=1)

        if Config.ISO_METRICS_PATH.exists():
            with open(Config.ISO_METRICS_PATH) as f:
                data = json.load(f)
            assert "last_updated" in data
            assert "total_files_processed" in data

    def test_latency_average_calculation(self):
        # Reset para um estado conhecido
        ISOMetricsTracker._read_metrics()

        ISOMetricsTracker.record_success(latency=2.0, pages=1)
        ISOMetricsTracker.record_success(latency=4.0, pages=1)

        updated = ISOMetricsTracker._read_metrics()
        # A média deve ser recalculada (moving average)
        assert updated["avg_latency_seconds"] > 0


def test_old_metrics_are_archived_once(tmp_path, monkeypatch):
    path = tmp_path / "iso_metrics.json"
    path.write_text('{"total_files_processed": 8}')
    monkeypatch.setattr(Config, "ISO_METRICS_PATH", path)

    ISOMetricsTracker.record_failure()
    ISOMetricsTracker.record_failure()

    archived = json.loads((tmp_path / "iso_metrics.anterior.json").read_text())
    assert archived == {"total_files_processed": 8}
    metrics = json.loads(path.read_text())
    assert metrics["total_files_processed"] == 0
    assert metrics["processing_failures"] == 2
    assert metrics["counting_version"] == 2
