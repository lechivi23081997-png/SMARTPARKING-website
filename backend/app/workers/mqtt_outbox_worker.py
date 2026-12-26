"""Durable SQLite MQTT Outbox Worker surviving Backend restarts."""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session, sessionmaker

from app.core.database import begin_immediate
from app.core.exceptions import NotFoundError
from app.core.types import utc_now
from app.models.devices import MqttOutbox
from app.repositories.device_repo import MqttOutboxRepository


class MqttOutboxWorker:
    """Dispatches durable barrier commands, handles ACK timeouts/retries, without holding DB locks during I/O."""

    def __init__(self, repo: MqttOutboxRepository | None = None) -> None:
        self.repo = repo or MqttOutboxRepository()

    def dispatch_pending(
        self,
        session_factory: sessionmaker[Session],
        publish_fn: Callable[[str, str], None],
        *,
        now: datetime | None = None,
        ack_timeout_seconds: int = 3,
    ) -> dict[str, int]:
        """Recover and dispatch pending/timed-out commands after any restart."""
        now_dt = (
            now.astimezone(timezone.utc).replace(microsecond=0)
            if now is not None and now.tzinfo is not None
            else (now.replace(tzinfo=timezone.utc, microsecond=0) if now is not None else utc_now())
        )
        timeout_cutoff = now_dt - timedelta(seconds=ack_timeout_seconds)

        # Phase 1: check timed-out 'sent' records & snapshot commands eligible to publish
        to_publish: list[tuple[str, str, str]] = []
        timed_out_count = 0

        with session_factory() as db:
            with begin_immediate(db):
                stale_sent = self.repo.list_timed_out_sent(db, timeout_cutoff)
                for cmd in stale_sent:
                    if cmd.retry_count >= cmd.max_retries:
                        cmd.status = "timeout"
                        cmd.last_error = "ACK timeout after max_retries"
                        timed_out_count += 1
                    else:
                        cmd.retry_count += 1
                        cmd.status = "pending"
                        cmd.next_retry_at = now_dt
                        cmd.last_error = f"ACK timeout retry #{cmd.retry_count}"

                due = self.repo.list_due_for_dispatch(db, now_dt)
                for cmd in due:
                    if cmd.status == "pending":
                        to_publish.append((cmd.command_id, cmd.topic, cmd.payload_json))

        # Phase 2: execute MQTT I/O strictly OUTSIDE SQLite write transaction
        sent_count = 0
        failed_count = 0
        for command_id, topic, payload_json in to_publish:
            publish_err: str | None = None
            try:
                publish_fn(topic, payload_json)
            except Exception as exc:  # noqa: BLE001
                publish_err = str(exc)

            with session_factory() as db:
                with begin_immediate(db):
                    cmd = self.repo.get_by_command_id(db, command_id)
                    if cmd is None or cmd.status == "acked":
                        continue
                    if publish_err is None:
                        cmd.status = "sent"
                        cmd.updated_at = now_dt
                        sent_count += 1
                    else:
                        cmd.last_error = publish_err
                        if cmd.retry_count >= cmd.max_retries:
                            cmd.status = "failed"
                            failed_count += 1
                        else:
                            cmd.retry_count += 1
                            cmd.status = "pending"
                            cmd.next_retry_at = now_dt + timedelta(seconds=ack_timeout_seconds)

        return {"sent": sent_count, "timed_out": timed_out_count, "failed": failed_count}

    def handle_ack(
        self,
        db: Session,
        *,
        command_id: str,
        now: datetime | None = None,
    ) -> MqttOutbox:
        """Idempotently mark an outbox command as acked (does NOT confirm physical gate passage)."""
        now_dt = (
            now.astimezone(timezone.utc).replace(microsecond=0)
            if now is not None and now.tzinfo is not None
            else (now.replace(tzinfo=timezone.utc, microsecond=0) if now is not None else utc_now())
        )
        with begin_immediate(db):
            cmd = self.repo.get_by_command_id(db, command_id.strip())
            if cmd is None:
                raise NotFoundError("Outbox command not found.", code="COMMAND_NOT_FOUND")
            if cmd.status != "acked":
                cmd.status = "acked"
                cmd.ack_received_at = now_dt
            db.flush()
            db.refresh(cmd)
            return cmd
