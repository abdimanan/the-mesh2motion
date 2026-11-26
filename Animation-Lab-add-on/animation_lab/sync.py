"""Sync the My Animations folder with git (Pull / Push buttons), the same way Hand Poses does.

Only works when the folder is inside a git clone (by default the my-animations/ folder of
the the-mesh2motion clone) and git is installed. Push commits only that folder's files and
never forces; Pull only fast-forwards. Each command's output is returned so the panel can
show it.
"""

import os
import shutil
import subprocess
import time

TIMEOUT = 120
CACHE_SECONDS = 4.0
_cache = {}  # (kind, folder) -> (time, value): the panel redraws often, git is slow


def _cached(kind, folder, compute):
    now = time.monotonic()
    hit = _cache.get((kind, folder))
    if hit is not None and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = compute()
    _cache[(kind, folder)] = (now, value)
    return value


def clear_cache():
    _cache.clear()


def git_path():
    return shutil.which("git")


def _run(args, cwd):
    git = git_path()
    if git is None:
        return False, "git is not installed (or not on the PATH)"
    try:
        p = subprocess.run([git, *args], cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def repo_root(folder):
    """The top folder of the git clone that contains folder, or None."""
    if not folder or not os.path.isdir(folder) or git_path() is None:
        return None

    def compute():
        ok, out = _run(["rev-parse", "--show-toplevel"], folder)
        return os.path.normpath(out.splitlines()[-1]) if ok and out else None
    return _cached("root", folder, compute)


def status(folder):
    """Short text about the folder's changes not yet pushed, e.g. '2 changes not pushed'."""
    if repo_root(folder) is None:
        return None

    def compute():
        ok, out = _run(["status", "--porcelain", "--untracked-files=all", "--", "."], folder)
        if not ok:
            return None
        n = len([line for line in out.splitlines() if line.strip()])
        return f"{n} change{'s' if n != 1 else ''} not pushed" if n else "no local changes"
    return _cached("status", folder, compute)


def pull(folder):
    clear_cache()
    if repo_root(folder) is None:
        return False, "The My Animations folder is not inside a git clone"
    return _run(["pull", "--ff-only"], folder)


def push(folder, message="Update my animations"):
    """Commits the folder's changes (only that folder) and pushes."""
    clear_cache()
    if repo_root(folder) is None:
        return False, "The My Animations folder is not inside a git clone"
    ok, out = _run(["add", "-A", "--", "."], folder)
    if not ok:
        return False, out
    ok, staged = _run(["diff", "--cached", "--name-only", "--", "."], folder)
    log = []
    if ok and staged.strip():
        ok, out = _run(["commit", "-m", message, "--", "."], folder)
        log.append(out)
        if not ok:
            return False, "\n".join(log)
    ok, out = _run(["push"], folder)
    log.append(out)
    clear_cache()
    return ok, "\n".join(x for x in log if x)
