from typing import cast

from config import Settings
from models import HealthStatus, MonitorState


def evaluate(
    snapshot: dict[str, object], settings: Settings, now: float
) -> HealthStatus:
    heartbeat = cast(float, snapshot["heartbeat"])
    if now - heartbeat >= settings.stale_heartbeat or snapshot["state"] in {
        MonitorState.STOPPED,
        MonitorState.SHUTTING_DOWN,
    }:
        return HealthStatus.UNRESPONSIVE
    if snapshot["checkout"]:
        checkout = cast(dict[str, object], snapshot["checkout"])
        return (
            HealthStatus.CHECKOUT
            if checkout["state"] in {"ready", "held"}
            else HealthStatus.INTERVENTION
        )
    if snapshot["paused"]:
        return HealthStatus.PAUSED
    providers = cast(list[dict[str, object]], snapshot["providers"])
    if providers and all(row["blocked"] for row in providers):
        if any(row["blocked"] != "manual_pause" for row in providers):
            return HealthStatus.INTERVENTION
        return HealthStatus.PAUSED
    if snapshot["notification_degraded"] or any(
        cast(int, row["failures"]) >= settings.error_threshold for row in providers
    ):
        return HealthStatus.DEGRADED
    if any(row["blocked"] for row in providers):
        return HealthStatus.INTERVENTION
    if any(
        row["reason"] == "rate_limited" and cast(float, row["due"]) > now
        for row in providers
    ):
        return HealthStatus.RATE_LIMITED
    if any(
        cast(float, row["last_success"] or 0) >= cast(float, snapshot["started"])
        for row in providers
    ):
        return HealthStatus.MONITORING
    return HealthStatus.STARTING


def exit_code(status: HealthStatus) -> int:
    if status == HealthStatus.UNRESPONSIVE:
        return 2
    if status in {HealthStatus.DEGRADED, HealthStatus.STARTING}:
        return 1
    return 0
