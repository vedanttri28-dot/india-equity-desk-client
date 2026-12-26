"""Work out the dashboard's slow figures in a process of its own and leave them in data/cache/, where the server picks them up.
    python dashboard/prepare.py          only what is out of date
    python dashboard/prepare.py fill     keep what is there and add what a changed page misses (one program, for the clients' copy)
Run it before restarting the server after a code change: the new server then starts with everything ready. No network, database read-only."""
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "scripts")]
import server                                              # noqa: E402  every page's module, so the same extras are registered
from server import boat, desk                              # noqa: E402


def one(name, m):
    con = sqlite3.connect(f"file:{server.DB.as_posix()}?mode=ro", uri=True, timeout=60)
    t = time.time()
    try:
        if m.load(con) and not fill:
            return print(f"{name}: up to date")
        if m is boat and not fill:
            m.STORE.update(now={}, stamp=None)
        m.build(con)
        print(f"{name}: ready in {time.time() - t:.0f} s")
    except Exception:
        traceback.print_exc()
        bad.append(name)
    finally:
        con.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8") if sys.stdout else None
    bad, parts, fill = [], {"funds": boat, "lists": desk}, sys.argv[1:] == ["fill"]
    if fill:
        one("funds", boat)
    elif len(sys.argv) > 1:
        one(sys.argv[1], parts[sys.argv[1]])
    else:                                                  # the two halves share nothing: side by side they take as long as the slower one
        runs = [subprocess.Popen([sys.executable, "-u", "-X", "utf8", __file__, p], stdout=sys.stdout, stderr=sys.stderr, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) for p in parts]
        bad = [r for r in runs if r.wait()]
    sys.exit(1 if bad else 0)
