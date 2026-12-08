"""Finding files, fingerprinting them in parallel (with a cache), and grouping duplicates."""
from __future__ import annotations

import os
import sqlite3
import sys
import threading
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field

from . import imaging

# Pictures at least this alike count as sure duplicates and get auto-marked.
# Byte-identical files are always duplicates. 94% = up to 4 of 64 fingerprint bits differ.
# GUESS: tuned on test images, not on a real photo library.
DUPLICATE_SIMILARITY = 94


def cache_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache")
    d = os.path.join(base, "PhotoDupeFinder")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "fingerprints.sqlite")


class Cache:
    """Remembers fingerprints so a second scan of the same folders is fast."""

    def __init__(self, path: str | None = None):
        self.db = sqlite3.connect(path or cache_path(), check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS fp (path TEXT PRIMARY KEY, size INT, mtime REAL,"
            " width INT, height INT, format TEXT, digest TEXT, phash TEXT, dhash TEXT)"
        )
        self._upgrade()
        self.lock = threading.Lock()

    # Bump when fingerprints of some files change meaning, and forget those in _upgrade.
    VERSION = 2

    def _upgrade(self) -> None:
        v = self.db.execute("PRAGMA user_version").fetchone()[0]
        if v < 2:  # before v2, portrait RAW files were fingerprinted sideways
            for ext in imaging.RAW_EXTS:
                self.db.execute("DELETE FROM fp WHERE lower(path) LIKE ?", ("%" + ext,))
        if v < self.VERSION:
            self.db.execute(f"PRAGMA user_version = {self.VERSION}")
            self.db.commit()

    def get(self, path: str, size: int, mtime: float) -> dict | None:
        with self.lock:
            row = self.db.execute(
                "SELECT width,height,format,digest,phash,dhash FROM fp"
                " WHERE path=? AND size=? AND mtime=?",
                (path, size, mtime),
            ).fetchone()
        if not row:
            return None
        return {
            "path": path, "size": size, "mtime": mtime,
            "width": row[0], "height": row[1], "format": row[2], "digest": row[3],
            "phash": int(row[4], 16), "dhash": int(row[5], 16),
        }

    def put(self, fp: dict) -> None:
        with self.lock:
            self.db.execute(
                "INSERT OR REPLACE INTO fp VALUES (?,?,?,?,?,?,?,?,?)",
                (fp["path"], fp["size"], fp["mtime"], fp["width"], fp["height"],
                 fp["format"], fp["digest"], f"{fp['phash']:016x}", f"{fp['dhash']:016x}"),
            )

    def commit(self) -> None:
        with self.lock:
            self.db.commit()

    def close(self) -> None:
        with self.lock:
            self.db.commit()
            self.db.close()


# Pictures at least this similar, but not close enough to be sure duplicates, are
# grouped for manual review with every distinct picture kept by default.
REVIEW_SIMILARITY = 80  # default percent of the 64 fingerprint bits that agree


def similarity(dist: int) -> int:
    return round(100 * (1 - dist / 64))


def radius_for(percent: int) -> int:
    """Most fingerprint bits that may differ while still being `percent` alike
    (using the same rounding as the percentages shown in the app)."""
    return max(d for d in range(65) if similarity(d) >= percent) if percent > 0 else 64


@dataclass
class Group:
    files: list[dict]
    identical: bool  # True when every file is byte-for-byte the same
    distance: int = 0  # largest fingerprint difference inside the group
    marked: set[str] = field(default_factory=set)  # paths marked for deletion
    review: bool = False  # only "75%+ similar": keep everything unless you choose
    clusters: list[list[dict]] = field(default_factory=list)  # sure-duplicate sets inside

    @property
    def similarity(self) -> int:
        return similarity(self.distance)

    def default_marks(self) -> set[str]:
        """In each set of sure duplicates keep one copy; distinct pictures are all kept."""
        marks = set()
        for c in self.clusters or [self.files]:
            keep = pick_keeper(c)
            marks |= {f["path"] for f in c if f is not keep}
        return marks

    def drop(self, paths: set[str]) -> None:
        """Forget files that are gone (e.g. moved to the Recycle Bin), so later
        auto-marking can't pick a deleted file as the copy to keep."""
        if self.clusters:
            self.clusters = [c for c in ([f for f in c if f["path"] not in paths]
                                         for c in self.clusters) if c]
            keeper_first(self)  # also rebuilds self.files
        else:
            self.files = [f for f in self.files if f["path"] not in paths]
        self.marked &= {f["path"] for f in self.files}
        self.review = len(self.clusters) > 1
        self.identical = len({f["digest"] for f in self.files}) == 1
        self.distance = max((imaging.hamming(a["phash"], b["phash"])
                             for a in self.files for b in self.files), default=0)


def _top_level(root: str):
    """Like one step of os.walk(root): files only, so a folder named x.jpg isn't picked up."""
    with os.scandir(root) as it:
        files = [e.name for e in it if e.is_file()]
    yield root, [], files


def find_files(folders: list[str], recursive: bool = True,
               errors: list[str] | None = None,
               cancel: threading.Event | None = None) -> list[str]:
    """Image files in `folders`. Folders that are missing or can't be read are skipped
    and described in `errors` (if given), in both modes, instead of failing the scan.
    Stops early (returning what it found so far) once `cancel` is set."""
    exts = imaging.supported_extensions()
    out: list[str] = []
    seen: set[str] = set()

    def note(e: OSError):
        if errors is not None:
            errors.append(f"{e.filename or ''}: {e.strerror or e}")

    for root in folders:
        if not os.path.isdir(root):
            note(FileNotFoundError(2, "folder not found", root))
            continue
        walker = os.walk(root, onerror=note) if recursive else _top_level(root)
        try:
            for dirpath, dirnames, filenames in walker:
                if cancel and cancel.is_set():
                    return out
                dirnames[:] = [d for d in dirnames if not d.startswith(("$", "."))]
                for name in filenames:
                    if os.path.splitext(name)[1].lower() in exts:
                        p = os.path.normpath(os.path.join(dirpath, name))
                        key = os.path.normcase(p)
                        if key not in seen:
                            seen.add(key)
                            out.append(p)
        except OSError as e:  # top-level folder unreadable (non-recursive mode)
            note(e)
    return out


def _safe_fingerprint(path: str):
    try:
        return imaging.fingerprint(path), None
    except Exception as e:  # unreadable / corrupt file
        return None, f"{path}: {e}"


CRASH_NOTE = "reading this file crashed the image library, so it was skipped"
COMMIT_EVERY = 200  # save fingerprints to the cache this often, so a crash loses little
# Windows can't run a process pool with more than 61 workers (ValueError above that).
MAX_WORKERS = 61 if sys.platform == "win32" else 1024


def _run_pool(paths: list[str], workers: int, on_result, cancel) -> bool:
    """Fingerprints `paths` in worker processes, calling on_result(path, fp, err) for each
    file that finishes. Returns True if a worker process died: the files that got no
    on_result call were then not done."""
    broken = False
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {}
        try:
            for p in paths:
                futures[pool.submit(_safe_fingerprint, p)] = p
        except BrokenProcessPool:
            broken = True
        for fut in as_completed(futures):
            if cancel and cancel.is_set():
                for f in futures:
                    f.cancel()
                break
            try:
                fp, err = fut.result()
            except BrokenProcessPool:
                broken = True
                continue  # keep collecting the files that did finish
            on_result(futures[fut], fp, err)
    return broken


def fingerprint_all(paths, progress=None, cancel: threading.Event | None = None,
                    cache: Cache | None = None, workers: int | None = None):
    """Returns (fingerprints, errors). progress(done, total) is called as work completes.

    A file that crashes the image library (rather than raising an error) kills its
    worker process and with it the whole pool. When that happens the unfinished files
    are retried one at a time: the first one that does not finish is the culprit. It
    is reported as an error, and the rest go back to running in parallel."""
    own_cache = cache is None
    cache = cache or Cache()
    try:
        return _fingerprint_all(paths, progress, cancel, cache, workers)
    finally:
        if own_cache:
            cache.close()


def _fingerprint_all(paths, progress, cancel, cache: Cache, workers):
    results, errors, todo = [], [], []
    for p in paths:
        try:
            st = os.stat(p)
        except OSError as e:
            errors.append(f"{p}: {e}")
            continue
        hit = cache.get(p, st.st_size, st.st_mtime)
        if hit:
            results.append(hit)
        else:
            todo.append(p)
    total = len(paths)
    done = total - len(todo)
    if progress:
        progress(done, total)
    finished: set[str] = set()

    def on_result(path, fp, err):
        nonlocal done
        finished.add(path)
        if fp:
            results.append(fp)
            cache.put(fp)
        else:
            errors.append(err)
        done += 1
        if done % COMMIT_EVERY == 0:
            cache.commit()
        if progress and (done % 10 == 0 or done == total):
            progress(done, total)

    workers = min(workers or max(1, (os.cpu_count() or 2) - 1), MAX_WORKERS)
    remaining, serial = todo, False
    try:
        while remaining and not (cancel and cancel.is_set()):
            broken = _run_pool(remaining, 1 if serial else workers, on_result, cancel)
            remaining = [p for p in remaining if p not in finished]
            if not broken:
                break
            if serial and remaining:
                # one worker runs files in order, so the first unfinished one crashed it
                culprit = remaining.pop(0)
                on_result(culprit, None, f"{culprit}: {CRASH_NOTE}")
            serial = not serial
    finally:
        cache.commit()
    return results, errors


class _BKTree:
    """Finds all fingerprints within a distance without comparing every pair."""

    def __init__(self):
        self.root = None  # (hash, [indexes], {distance: child})

    def add(self, h: int, idx: int):
        if self.root is None:
            self.root = (h, [idx], {})
            return
        node = self.root
        while True:
            d = imaging.hamming(h, node[0])
            if d == 0:
                node[1].append(idx)
                return
            child = node[2].get(d)
            if child is None:
                node[2][d] = (h, [idx], {})
                return
            node = child

    def search(self, h: int, radius: int):
        out, stack = [], [self.root] if self.root else []
        while stack:
            node = stack.pop()
            d = imaging.hamming(h, node[0])
            if d <= radius:
                out.extend(node[1])
            for k, child in node[2].items():
                if d - radius <= k <= d + radius:
                    stack.append(child)
        return out


class _UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, i):
        p = self.parent
        while p[i] != i:
            p[i] = p[p[i]]
            i = p[i]
        return i

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def group_duplicates(fps: list[dict], threshold: int | None,
                     review_percent: int | None = REVIEW_SIMILARITY) -> list[Group]:
    """Groups byte-identical files, and (if threshold is set) visually matching ones.
    If review_percent is set, pictures that are that similar but not sure duplicates
    are put together in a "review" group where nothing distinct is marked."""
    n = len(fps)
    sure = _UnionFind(n)

    by_digest: dict[str, int] = {}
    for i, fp in enumerate(fps):
        j = by_digest.setdefault(fp["digest"], i)
        if j != i:
            sure.union(i, j)

    loose_r = radius_for(review_percent) if review_percent else None
    radius = max(r for r in (threshold, loose_r, -1) if r is not None)
    loose_pairs = []
    if radius >= 0:
        tree = _BKTree()
        for i, fp in enumerate(fps):
            tree.add(fp["phash"], i)
        for i, fp in enumerate(fps):
            for j in tree.search(fp["phash"], radius):
                if j <= i:
                    continue
                pd = imaging.hamming(fp["phash"], fps[j]["phash"])
                dd = imaging.hamming(fp["dhash"], fps[j]["dhash"])
                # the second fingerprint has to agree too: cuts false matches
                if threshold is not None and pd <= threshold and dd <= threshold + 4:
                    sure.union(i, j)
                elif loose_r is not None and pd <= loose_r and dd <= loose_r + 4:
                    loose_pairs.append((i, j))

    loose = _UnionFind(n)
    for i in range(n):
        loose.union(sure.find(i), i)
    for i, j in loose_pairs:
        loose.union(i, j)

    # Matches chain (A~B and B~C put A and C together even when A and C differ a lot),
    # so split each chained set into tight sets where EVERY pair is a sure match.
    # Whatever gets split off stays in the same group, but as a separate picture to review.
    def is_sure(a: dict, b: dict) -> bool:
        if a["digest"] == b["digest"]:
            return True
        return (threshold is not None
                and imaging.hamming(a["phash"], b["phash"]) <= threshold
                and imaging.hamming(a["dhash"], b["dhash"]) <= threshold + 4)

    chained: dict[int, list[int]] = {}
    for i in range(n):
        chained.setdefault(sure.find(i), []).append(i)
    tight_of = [0] * n
    next_id = 0
    for members in chained.values():
        members.sort(key=lambda i: keep_score(fps[i]), reverse=True)
        tight: list[list[int]] = []
        for i in members:
            for c in tight:
                if all(is_sure(fps[i], fps[j]) for j in c):
                    c.append(i)
                    break
            else:
                tight.append([i])
        for c in tight:
            for i in c:
                tight_of[i] = next_id
            next_id += 1

    buckets: dict[int, dict[int, list[dict]]] = {}
    for i in range(n):
        buckets.setdefault(loose.find(i), {}).setdefault(tight_of[i], []).append(fps[i])

    groups = []
    for clusters in buckets.values():
        files = [f for c in clusters.values() for f in c]
        if len(files) < 2:
            continue
        files.sort(key=keep_score, reverse=True)
        cl = sorted(clusters.values(), key=lambda c: max(map(keep_score, c)), reverse=True)
        identical = len({f["digest"] for f in files}) == 1
        dist = max(imaging.hamming(a["phash"], b["phash"]) for a in files for b in files)
        g = Group(files=files, identical=identical, distance=dist,
                  review=len(cl) > 1, clusters=cl)
        # show each sure-duplicate set together, best copy first
        g.files = [f for c in cl for f in sorted(c, key=keep_score, reverse=True)]
        keeper_first(g)
        g.marked = g.default_marks()
        groups.append(g)
    groups.sort(key=lambda g: (g.review, not g.identical, -sum(f["size"] for f in g.files)))
    return groups


def keeper_first(g: Group) -> None:
    for c in g.clusters:
        k = pick_keeper(c)
        c.remove(k)
        c.insert(0, k)
    g.files = [f for c in g.clusters for f in c]


def pick_keeper(files: list[dict]) -> dict:
    """Rule 1: when GIF and WEBP copies of the same picture exist, keep the WEBP
    whatever its size or dimensions. Otherwise use keep_score."""
    fmts = {f["format"] for f in files}
    if "GIF" in fmts and "WEBP" in fmts:
        files = [f for f in files if f["format"] == "WEBP"]
    return max(files, key=keep_score)


def keep_score(fp: dict):
    """Which copy to keep by default. GUESS: most pixels, then biggest file,
    then prefer lossless/modern formats, then the oldest file (likely the original)."""
    fmt_rank = {"PNG": 3, "TIFF": 3, "HEIF": 2, "AVIF": 2, "WEBP": 1}.get(fp["format"], 0)
    return (fp["width"] * fp["height"], fp["size"], fmt_rank, -fp["mtime"])
