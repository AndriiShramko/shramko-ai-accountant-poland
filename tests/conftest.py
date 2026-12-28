"""Before the first test: no file watcher of git in the repositories that the tests make.

With `core.fsmonitor=true` in the settings of a computer, git leaves a process `git fsmonitor--daemon` behind in every repository where it
reads the index, also when the folder is gone. The tests make hundreds of repositories. The environment stands above every settings file,
and whatever a test starts (git, bash, a hook, the scanner) inherits it; the settings of the computer stay as they are.
"""
import os

_count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)                        # entries that somebody has set already stay
os.environ |= {f"GIT_CONFIG_KEY_{_count}": "core.fsmonitor", f"GIT_CONFIG_VALUE_{_count}": "false", "GIT_CONFIG_COUNT": str(_count + 1)}
