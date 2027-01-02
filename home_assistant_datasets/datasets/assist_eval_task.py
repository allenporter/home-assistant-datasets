"""Module for generating individual eval tasks from assist dataset records.

The purpose of this module is to expand a dataset records into the individual
evaluation tasks that need to be performed. A record may have all the
setup for a scenario, then have multiple text phrases which are the
tasks to evaluate thatexercise that scenario.
"""

import logging
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any

from mashumaro.mixins.yaml import DataClassYAMLMixin
from slugify import slugify

from .assist_data_loader import Action, Record, RecordSource

__all__ = [
    "EvalTask",
    "generate_assist_eval_tasks",
]

_LOGGER = logging.getLogger(__name__)


@dataclass(kw_only=True, frozen=True)
class EvalTask(DataClassYAMLMixin):
    """Flattened detail about the task that is being evaluated."""

    record_source: RecordSource
    """Identifier for the synthetic home task."""

    category: str | list[str]
    """Category used to describe the evaluation task when reporting"""

    input_text: str
    """The conversation input text to state."""

    action: Action
    """A copy of the action being tested."""

    task_num: int | None = None
    """If running multiple times, the task number under test."""

    metadata: dict[str, Any] | None = None
    """Custom metadata shallow-merged from the record and action.

    Action metadata keys override record metadata keys on conflict. When
    non-empty, the default collector copies this mapping into
    ``ModelOutput.task["metadata"]`` for offline evaluators.
    """

    @property
    def categories(self) -> list[str]:
        """Labels used for slicing model predictions."""
        if isinstance(self.category, list):
            return self.category
        return [self.category]

    @property
    def task_id(self) -> str:
        """An identifier that labels this area summary evaluation task."""
        assert self.record_source is not None
        # Ignore multi-line problem statements
        text_parts = self.input_text.split("\n")
        id_parts = [
            self.record_source.record_id,
            _make_slug(text_parts[0]),
        ]
        if self.action.case_id is not None:
            case_id = _make_slug(self.action.case_id)
            if not case_id:
                raise ValueError("case_id must have a non-empty slug")
            id_parts.append(f"case_{case_id}")
        if self.task_num is not None:
            id_parts.append(str(self.task_num))
        return "-".join(id_parts)


def _make_slug(text: str) -> str:
    """Shorthand slugify command"""
    return slugify(text, separator="_")


def generate_assist_eval_tasks(
    record: Record,
    count: int | None = None,
) -> Generator[EvalTask, None, None]:
    """Generate evaluation tasks for the dataset records."""
    assert record.record_source is not None
    seen: set[str] = set()
    for action in record.tests or ():
        if not action.sentences:
            raise ValueError("No sentences defined for the action")
        for sentence in action.sentences:
            for task_num in range(0, count) if count is not None else [None]:
                metadata = {
                    **(record.metadata or {}),
                    **(action.metadata or {}),
                } or None
                task = EvalTask(
                    record_source=record.record_source,
                    category=record.category,
                    input_text=sentence,
                    action=action,
                    task_num=task_num,
                    metadata=metadata,
                )
                task_id = task.task_id
                if task_id in seen:
                    raise ValueError(
                        f"Duplicate task ID {task_id!r}. Use distinct case_id values."
                    )
                seen.add(task_id)
                yield task
