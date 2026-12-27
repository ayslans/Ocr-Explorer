import json
import logging
from datetime import UTC, datetime

from app.config import Config

# Initialize a standard logger for audit trail
audit_logger = logging.getLogger("audit_logger")
audit_logger.setLevel(logging.INFO)

# Avoid adding multiple handlers if already initialized
if not audit_logger.handlers:
    # Create audit file handler
    file_handler = logging.FileHandler(Config.AUDIT_LOG_PATH)
    formatter = logging.Formatter(
        "%(asctime)s - [AUDIT] - %(message)s", datefmt="%Y-%m-%dT%H:%M:%S%z"
    )
    file_handler.setFormatter(formatter)
    audit_logger.addHandler(file_handler)

    # Output to stdout as well
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    audit_logger.addHandler(console_handler)


def log_audit_event(
    user_id: str, action: str, resource: str, status: str, details: str = ""
):
    """
    LGPD & ISO 27004 Audit logging. Logs every security-relevant action.
    """
    event = {
        "timestamp": datetime.now(UTC).isoformat(),
        "user_id": user_id,
        "action": action,
        "resource": resource,
        "status": status,
        "details": details,
    }
    audit_logger.info(json.dumps(event))


class ISOMetricsTracker:
    """
    ISO 27004:2016 compliant monitoring and measurement tracker.
    Stores and updates quantitative indicators for the OCR pipeline security and performance.
    """

    @staticmethod
    def _read_metrics() -> dict:
        if Config.ISO_METRICS_PATH.exists():
            try:
                with open(Config.ISO_METRICS_PATH, "r") as f:
                    metrics: dict = json.load(f)
                if "counting_version" in metrics:
                    return metrics
                # Older versions counted each extraction twice
                Config.ISO_METRICS_PATH.replace(
                    Config.ISO_METRICS_PATH.with_suffix(".anterior.json")
                )
            except json.JSONDecodeError:
                pass
        return {
            "counting_version": 2,
            "total_files_processed": 0,
            "total_pages_ocr": 0,
            "total_pii_redacted": 0,
            "processing_failures": 0,
            "avg_latency_seconds": 0.0,
            "data_leaks_prevented": 0,
            "last_updated": "",
        }

    @staticmethod
    def _write_metrics(metrics: dict):
        metrics["last_updated"] = datetime.now(UTC).isoformat()
        with open(Config.ISO_METRICS_PATH, "w") as f:
            json.dump(metrics, f, indent=4)

    @classmethod
    def record_success(cls, latency: float, pages: int):
        metrics = cls._read_metrics()

        # Calculate moving average latency
        total = metrics["total_files_processed"]
        current_avg = metrics["avg_latency_seconds"]
        new_total = total + 1

        metrics["total_files_processed"] = new_total
        metrics["avg_latency_seconds"] = ((current_avg * total) + latency) / new_total
        metrics["total_pages_ocr"] += pages

        cls._write_metrics(metrics)

    @classmethod
    def record_pii(cls, count: int):
        metrics = cls._read_metrics()
        metrics["total_pii_redacted"] += count
        cls._write_metrics(metrics)

    @classmethod
    def record_failure(cls):
        metrics = cls._read_metrics()
        metrics["processing_failures"] += 1
        cls._write_metrics(metrics)

    @classmethod
    def record_leak_prevention(cls, count: int = 1):
        metrics = cls._read_metrics()
        metrics["data_leaks_prevented"] += count
        cls._write_metrics(metrics)
