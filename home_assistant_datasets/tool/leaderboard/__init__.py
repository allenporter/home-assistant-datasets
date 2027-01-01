"""Leaderboard subcommand.

```
usage: home-assistant-datasets leaderboard [-h] {build} ...

positional arguments:
  {build}  Sub Action

options:
  -h, --help        show this help message and exit
```
"""

from . import build

SUBCMDS = {
    "build": build,
}
__all__ = list(SUBCMDS)
