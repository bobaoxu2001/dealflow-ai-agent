"""Persistence helpers for agent tasks and node-level audit logs."""
from __future__ import annotations

import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import AgentAuditLog, AgentTask
from app.utils.logging import get_logger

logger = get_logger(__name__)


def new_task_id() -> str:
    return f"TASK-{uuid.uuid4().hex[:12]}"


class AgentTaskService:
    def __init__(self, session: Session):
        self.session = session

    def create_task(
        self,
        opportunity_id: str,
        account_id: str | None,
        user_task: str,
        execution_status: str = "running",
    ) -> AgentTask:
        task = AgentTask(
            task_id=new_task_id(),
            opportunity_id=opportunity_id,
            account_id=account_id,
            user_task=user_task,
            execution_status=execution_status,
            approval_status="not_required",
        )
        self.session.add(task)
        self.session.flush()
        return task

    def get_task(self, task_id: str) -> AgentTask | None:
        return self.session.execute(
            select(AgentTask).where(AgentTask.task_id == task_id)
        ).scalar_one_or_none()

    def claim_queued(self, task_id: str) -> AgentTask | None:
        """Reserve work once, keeping the status column and snapshot in one transaction."""
        result = self.session.execute(
            update(AgentTask)
            .where(AgentTask.task_id == task_id, AgentTask.execution_status == "queued")
            .values(execution_status="running")
        )
        if result.rowcount != 1:
            return None
        task = self.get_task(task_id)
        assert task is not None
        self.save_state(task, {**(task.state or {}), "execution_status": "running"})
        return task

    def save_state(self, task: AgentTask, state: dict) -> None:
        task.state = state
        task.execution_status = state.get("execution_status", task.execution_status)
        task.approval_status = state.get("approval_status", task.approval_status)
        task.requires_human_approval = bool(state.get("requires_human_approval", False))
        if state.get("account_id"):
            task.account_id = state["account_id"]
        self.session.add(task)
        self.session.flush()

    def write_audit(
        self,
        task_id: str,
        node_name: str,
        input_summary: str = "",
        output_summary: str = "",
        status: str = "ok",
        error_message: str | None = None,
        duration_ms: float | None = None,
    ) -> AgentAuditLog:
        log = AgentAuditLog(
            task_id=task_id,
            node_name=node_name,
            input_summary=input_summary[:2000] if input_summary else None,
            output_summary=output_summary[:2000] if output_summary else None,
            status=status,
            error_message=error_message,
            duration_ms=duration_ms,
        )
        self.session.add(log)
        self.session.flush()
        return log

    def set_last_audit_duration(self, task_id: str, node_name: str, duration_ms: float) -> None:
        """Attach a timing measurement to the most recent audit row for a node."""
        log = self.session.execute(
            select(AgentAuditLog)
            .where(AgentAuditLog.task_id == task_id, AgentAuditLog.node_name == node_name)
            .order_by(AgentAuditLog.id.desc())
        ).scalars().first()
        if log is not None and log.duration_ms is None:
            log.duration_ms = duration_ms
            self.session.add(log)
            self.session.flush()
