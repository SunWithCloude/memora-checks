# SPDX-License-Identifier: Apache-2.0
"""Run a search without letting it spend, tell or change anything: no network, no keys, no other program, no writes.

init uses it when nobody has said yet which function to call. Python tells an audit hook about every connection, program
and file that is opened, and this one refuses. It is a net for ordinary code, not a wall against code that hides: a
compiled extension can open a connection without telling Python. That is why the keys are taken away too.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

ORDINARY = re.compile(r"(HOME|PATH|USER|USERNAME|USERPROFILE|LOGNAME|SHELL|COMSPEC|PATHEXT|SYSTEMROOT|SYSTEMDRIVE|WINDIR|TERM|LANG|LC_.*|TMP|TEMP|TMPDIR"
                      r"|PWD|TZ|CI|PYTHON(?!STARTUP).*|VIRTUAL_ENV|CONDA_PREFIX|XDG_.*|MEMORA_(OFFLINE|STRICT)|SSL_CERT_.*|LD_LIBRARY_PATH|DYLD_.*|OMP_.*)", re.I)
WAY_OUT = re.compile(r"(https?|all|no)_proxy|PIP_CERT|REQUESTS_CA_BUNDLE|CURL_CA_BUNDLE", re.I)  # How this machine reaches the internet.
NETWORK = {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.sendto", "socket.sendmsg", "urllib.Request",
           "ftplib.connect", "smtplib.connect", "imaplib.open", "poplib.connect", "telnetlib.Telnet.open"}
PROGRAMS = {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.startfile", "pty.spawn", "webbrowser.open"}
CHANGES = {"os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.truncate", "os.link", "os.symlink", "os.chmod", "os.chown", "os.utime",
           "shutil.rmtree", "shutil.move", "sqlite3.connect"}
CACHES = re.compile(r"__pycache__|\.py[co]$|\.nb[ci]$")  # What Python and numba keep next to the code.

trials = 0  # How many times init has tried a search in a process of its own.
tried: list[str] = []  # What it asked for and did not get.
theirs = False  # Whether the code that runs now is the project's. init's own files and programs are not refused.
_on = False
_free: tuple[str, ...] = ()
_way_out: dict[str, str] = {}


class Refused(PermissionError):
    """What the search gets instead of a connection, a program or a file to write."""


def on() -> bool:
    return _on


def _inside(path: object) -> bool:
    if isinstance(path, int) or path is None:
        return True
    text = os.fsdecode(path) if isinstance(path, (str, bytes, os.PathLike)) else ""
    full = os.path.realpath(text)
    return text in (os.devnull, ":memory:", "") or full.startswith(_free) or bool(CACHES.search(full))


def _hook(event: str, args: tuple) -> None:
    if not _on or event not in NETWORK and event != "open" and event not in PROGRAMS and event not in CHANGES:
        return
    mine = threading.current_thread() is threading.main_thread() and not theirs
    said = ""
    if event in NETWORK:
        frame = sys._getframe(1)
        while frame is not None:  # On Windows, asyncio connects to itself to start.
            if frame.f_code.co_name in ("socketpair", "_fallback_socketpair"):
                return
            frame = frame.f_back  # type: ignore[assignment]
        where = args[1] if event in ("socket.connect", "socket.sendto", "socket.sendmsg") and len(args) > 1 else args[0] if args else ""
        host = where[:2] if isinstance(where, tuple) else args[:2] if event == "socket.getaddrinfo" else (where,)
        said = "reach " + ":".join(str(part) for part in host if part not in (None, "", 0))
    elif mine:
        return
    elif event in PROGRAMS:
        first = args[0] if args else ""
        said = f"start another program ({os.path.basename(str(first[0] if isinstance(first, (list, tuple)) and first else first).split(' ')[0])})"
    elif event == "open":
        path, mode, flags = (*args, None, None)[:3]
        writes = isinstance(mode, str) and set(mode) & set("wax+") or isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        if not writes or _inside(path):
            return
        said = f"write {path}"
    elif all(map(_inside, args[: 2 if event in ("os.rename", "os.link", "os.symlink", "shutil.move") else 1])):
        return
    else:
        said = f"change {args[0]}"
    if said not in tried:
        tried.append(said)
    raise Refused(f"memora-checks did not let it {said}")


def way_out() -> dict[str, str]:
    """The proxy and the certificates, for an install step. Without them, nothing downloads in a company network."""
    return {**_way_out, **{name: value for name, value in os.environ.items() if WAY_OUT.fullmatch(name)}}


def start(more: tuple[str, ...] = ()) -> None:
    """From here on, for this whole process. An audit hook can't be taken out again."""
    global _on, _free, _way_out
    if not _on:
        _way_out = way_out()
        _free = tuple(os.path.realpath(place) + os.sep for place in (tempfile.gettempdir(), *more))
        _on = True
        for name in [name for name in os.environ if not ORDINARY.fullmatch(name)]:
            del os.environ[name]
        sys.addaudithook(_hook)


def clean(home: str) -> dict[str, str]:
    """The environment of a machine that is not this person's: no keys, no settings, and an empty home."""
    kept = {name: value for name, value in os.environ.items() if ORDINARY.fullmatch(name)}
    return {**kept, "HOME": home, "USERPROFILE": home, "XDG_CONFIG_HOME": f"{home}/.config", "XDG_CACHE_HOME": f"{home}/.cache"}


def main() -> int:
    """Try a search in a process of its own. Reads {"code", "root", "asks"}, and says what each question found."""
    global theirs
    told = json.loads(sys.stdin.read())
    out = os.fdopen(os.dup(1), "w", encoding="utf8")
    os.dup2(2, 1)  # What the project prints is not the answer.
    from .start import _shape, read_ids

    root = Path(told["root"])
    start()
    said: dict = {"answers": {}, "error": None, "reading": None}
    place: dict = {"__file__": str(root / "retrieval-check" / "search.py"), "__name__": "memora_retrieval_check"}
    theirs, began = True, time.monotonic()
    try:
        exec(compile(told["code"], place["__file__"], "exec"), place)
        for ask in told["asks"]:
            if time.monotonic() - began > told["seconds"]:
                break
            try:
                found = place["search"](ask)
            except (Exception, SystemExit) as error:
                said["answers"][ask] = None
                said["error"] = said["error"] or f"{type(error).__name__}: {error}"
                continue
            if told["read"]:
                reading = read_ids(found, text=told["read"] == "text")
                said["reading"] = said["reading"] or reading
                said["shape"] = _shape(found)
                hits = eval(reading[0], {"found": found}) if reading else []  # noqa: S307  Code from read_ids, never from a file.
                found = [eval(reading[1], {"hit": hit}) for hit in hits] if reading else []  # noqa: S307
            said["answers"][ask] = [str(one) for one in found]
        if any(said["answers"].values()):
            said["error"] = None
    except (Exception, SystemExit) as error:
        said["error"] = f"{type(error).__name__}: {error}"
    theirs = False
    said["tried"] = tried
    json.dump(said, out)
    out.close()
    os._exit(0)  # Threads that the project left running have nothing more to do.
