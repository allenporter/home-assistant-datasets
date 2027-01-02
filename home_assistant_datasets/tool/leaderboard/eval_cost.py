"""Library for computing metrics related to eval costs."""

import pathlib
import re
from collections.abc import Generator
from dataclasses import dataclass

import yaml

from home_assistant_datasets.models import Cost, read_models

TOKEN_STATS_FILE = "reports-token-stats.yaml"

_PRE_RELEASE_RANK = {"a": 1, "b": 2, "rc": 3}
_VERSION_RE = re.compile(
    r"(?P<release>\d+(?:\.\d+)*)"
    r"(?:(?P<pre>a|b|rc)(?P<pre_num>\d+)|\.post(?P<post_num>\d+))?"
    r"(?:\.dev(?P<dev_num>\d+))?"
)


def _token_stats_sort_key(
    token_stats_file: pathlib.Path,
) -> tuple[int, tuple[int, ...], tuple[int, int, int, int], str, str]:
    """Sort key ordering token stats files by parsed report directory version."""
    label = token_stats_file.parent.name
    match = _VERSION_RE.fullmatch(label)
    if match is None:
        # Sort non-version labels before parsed versions so versioned runs win.
        return (0, (), (0, 0, 0, 0), label, token_stats_file.as_posix())

    release_parts = [int(part) for part in match.group("release").split(".")]
    while len(release_parts) > 1 and release_parts[-1] == 0:
        release_parts.pop()

    pre = match.group("pre")
    post_num = match.group("post_num")
    dev_num = match.group("dev_num")
    is_final = 0 if dev_num is not None else 1
    dev = int(dev_num) if dev_num is not None else 0
    if pre is not None:
        stage = (_PRE_RELEASE_RANK[pre], int(match.group("pre_num")), is_final, dev)
    elif post_num is not None:
        stage = (5, int(post_num), is_final, dev)
    elif dev_num is not None:
        stage = (0, 0, 0, dev)
    else:
        stage = (4, 0, 1, 0)

    return (1, tuple(release_parts), stage, label, token_stats_file.as_posix())


@dataclass
class EvalCost:
    """Evaluation cost metrics for a model."""

    input_tokens: int
    """Total number of input tokens."""

    output_tokens: int
    """Total number of output tokens."""

    avg_latency_ms: int
    """Average latency (ms)"""

    model_rates: Cost
    """Model pricing."""

    @property
    def input_token_rate(self) -> float:
        """Rate for $/1M input tokens."""
        return self.model_rates.input_tokens * 1.0

    @property
    def output_token_rate(self) -> float:
        """Rate for $/1M output tokens."""
        return self.model_rates.output_tokens * 1.0

    @property
    def total_eval_cost(self) -> float:
        """Total eval cost in $."""
        return self.input_token_rate * (
            self.input_tokens / 1_000_000
        ) + self.output_token_rate * (self.output_tokens / 1_000_000)


# Read token stats file which is in a format like this:
# - model_id: gemini-1.5-flash
#   token_avg:
#       duration_ms: 1016.12
#   token_sum:
#       input_tokens: 6015352
#       output_tokens: 51588
def token_stats(
    assist_report_dir: pathlib.Path,
) -> Generator[tuple[str, int, int, int], None, None]:
    """Generate model token totals and average latency, skipping empty or non-list files.

    Yields entries ordered with non-versioned directory labels first, then ascending
    by parsed report directory version so callers keep the latest version's metrics.
    """
    for token_stats_file in sorted(
        assist_report_dir.glob(f"**/{TOKEN_STATS_FILE}"),
        key=_token_stats_sort_key,
    ):
        with token_stats_file.open() as fd:
            data = yaml.safe_load(fd)
        if not isinstance(data, list):
            continue
        for model_info in data:
            if not (model_id := model_info.get("model_id")):
                continue
            if "token_sum" not in model_info or "token_avg" not in model_info:
                continue
            token_sum = model_info["token_sum"]
            in_t = int(token_sum["input_tokens"])
            out_t = int(token_sum["output_tokens"])
            token_avg = model_info["token_avg"]
            duration_ms = int(token_avg["duration_ms"])
            yield model_id, in_t, out_t, duration_ms


def compute_model_eval_cost(assist_report_dir: pathlib.Path) -> dict[str, EvalCost]:
    """Determine the evaluation costs for each model."""

    # Build up rates for each model
    model_costs: dict[str, Cost] = {
        model.model_id: model.cost
        for model in read_models().models
        if model.cost is not None
    }

    eval_costs = {}
    for model_id, input_tokens, output_tokens, avg_latency_ms in token_stats(
        assist_report_dir
    ):
        if not (model_rate := model_costs.get(model_id)):
            continue
        eval_costs[model_id] = EvalCost(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            avg_latency_ms=avg_latency_ms,
            model_rates=model_rate,
        )
    return eval_costs
