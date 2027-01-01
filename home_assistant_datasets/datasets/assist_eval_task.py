"""Module for generating individual eval tasks from assist dataset records.

The purpose of this module is to expand a dataset records into the individual
evaluation tasks that need to be performed. A record may have all the
setup for a scenario, then have multiple text phrases which are the
tasks to evaluate thatexercise that scenario.
"""

import logging
from collections import Counter
from collections.abc import Generator
from dataclasses import dataclass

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

    case_num: int | None = None
    """Disambiguate sentences with the same slug within a record."""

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
        id_parts = [self.record_source.record_id, _make_slug(self.input_text)]
        if self.case_num is not None:
            id_parts.append(f"case{self.case_num}")
        if self.task_num is not None:
            id_parts.append(str(self.task_num))
        return "-".join(id_parts)


def _make_slug(text: str) -> str:
    """Build the task slug from the first line of the input."""
    return slugify(text.partition("\n")[0], separator="_")


def generate_assist_eval_tasks(
    record: Record,
    count: int | None = None,
) -> Generator[EvalTask, None, None]:
    """Generate evaluation tasks for the dataset records."""
    assert record.record_source is not None
    actions = record.tests or ()
    slug_counts = Counter(
        _make_slug(sentence) for action in actions for sentence in action.sentences
    )
    seen: Counter[str] = Counter()
    for action in actions:
        if not action.sentences:
            raise ValueError("No sentences defined for the action")
        for sentence in action.sentences:
            slug = _make_slug(sentence)
            seen[slug] += 1
            case_num = seen[slug] if slug_counts[slug] > 1 else None
            for task_num in range(0, count) if count is not None else [None]:
                yield EvalTask(
                    record_source=record.record_source,
                    category=record.category,
                    input_text=sentence,
                    action=action,
                    task_num=task_num,
                    case_num=case_num,
                )
