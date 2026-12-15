"""Process-local usage diagnostics. Never log workflow inputs, outputs or API keys."""

from __future__ import annotations

import logging
import re
from collections import OrderedDict
from dataclasses import dataclass

from app.agent.contracts import WorkflowTask

logger = logging.getLogger("uvicorn.error.storyglow.dify")


def identifier(value: str | None) -> str:
    return value if value and re.fullmatch(r"[a-zA-Z0-9._:-]{1,100}", value) else "-"


@dataclass
class CallUsage:
    attempts: int = 0
    tokens: int | None = None
    workflow_id: str | None = None
    remote_id: str | None = None
    remote_seconds: float | None = None


@dataclass
class Totals:
    calls: int = 0
    attempts: int = 0
    failures: int = 0
    reported_tokens: int = 0
    unknown_attempts: int = 0
    seconds: float = 0.0


class UsageLog:
    def __init__(self) -> None:
        self.stories: OrderedDict[str, Totals] = OrderedDict()

    def record(
        self,
        story: str,
        task: WorkflowTask,
        intent: object,
        usage: CallUsage,
        seconds: float,
        status: str,
        ready: bool | None,
        verification: str | None,
    ) -> None:
        total = self.stories.setdefault(story, Totals())
        self.stories.move_to_end(story)
        if len(self.stories) > 2048:
            self.stories.popitem(last=False)
        total.calls += 1
        total.attempts += usage.attempts
        total.failures += int(status != "succeeded")
        total.reported_tokens += usage.tokens or 0
        total.unknown_attempts += max(0, usage.attempts - int(usage.tokens is not None))
        total.seconds += seconds
        logger.info(
            "[Dify] story=%s task=%s intent=%s status=%s tokens=%s duration=%.2fs "
            "attempts=%d ready_to_generate=%s verification=%s workflow_id=%s "
            "workflow_run_id=%s dify_seconds=%s",
            identifier(story),
            task.value,
            intent if intent in ("turn", "organize", "continue_chat") else "-",
            status,
            usage.tokens if usage.tokens is not None else "unknown",
            seconds,
            usage.attempts,
            str(ready).lower() if ready is not None else "-",
            verification or "-",
            identifier(usage.workflow_id),
            identifier(usage.remote_id),
            usage.remote_seconds if usage.remote_seconds is not None else "-",
        )
        if task == WorkflowTask.VERIFY_DRAFT and status == "succeeded":
            self.summary(story, completed=False)

    def summary(self, story: str, *, completed: bool) -> None:
        total = self.stories.pop(story, None) if completed else self.stories.get(story)
        if total is None:
            logger.info("[Story Summary] story=%s usage=unavailable", identifier(story))
            return
        logger.info(
            "[Story Summary] story=%s stage=%s calls=%d attempts=%d failures=%d "
            "reported_tokens=%d unknown_attempts=%d duration=%.2fs",
            identifier(story),
            "saved" if completed else "draft",
            total.calls,
            total.attempts,
            total.failures,
            total.reported_tokens,
            total.unknown_attempts,
            total.seconds,
        )
