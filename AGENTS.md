# Home Assistant Datasets Agent Guidelines

Repository-specific engineering conventions for `allenporter/home-assistant-datasets`. For environment, lint, test, and PR review scripts, see `.agent/skills/developer/SKILL.md`.

## Testing Conventions

- **Prefer `unittest.mock.patch` over pytest `monkeypatch`** in new and updated tests.
- **Verify legacy behavior empirically before deleting or refactoring it** (e.g., run the affected loader, eval, or CLI path rather than assuming code is unused).
- **Smoke-test CLI and harness changes end-to-end** using the local built-in Home Assistant NLP `assistant` model (`models/assistant.yaml`, no API keys required) on `datasets/assist` (e.g., `home-assistant-datasets collect --models=assistant --dataset=datasets/assist --model_output_dir=<tmp> --count=1 --sample=5` followed by `eval`), and summarize what was manually tested in the PR description.

## Cross-Platform Portability

- **Use `Path.as_posix()` instead of `str(path)`** for serialized paths (YAML/JSON, dataset cards, scrape contexts), CLI/`--dry-run` output, pytest node/path arguments, and test snapshots so Windows paths stay normalized.

## Datasets and Pull Requests

- **Never mix bulk dataset/report deletions (>100 files) with code or config changes.** GitHub's PR UI truncates at ~3,000 files and the diff API caps at 300; split bulk data/archive removals into dedicated data-only PRs.
- **Preserve active-benchmark provenance.** Before removing source datasets or generation notebooks/seeds, verify whether any active benchmark (`assist`, `assist-mini`, `questions`, `automations`, etc.) derives its fixtures or devices from them so users can trace how active datasets were built.
- **Keep PRs focused and review diffs critically.** Split multi-concern changes into separate PRs, review your diff for regressions or unnecessary changes before opening a PR, and explicitly explain any intentional default/kwarg or behavioral changes in the PR description.
