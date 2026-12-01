"""Finding files, fingerprinting them in parallel (with a cache), and grouping duplicates."""
from __future__ import annotations

import os
import sqlite3
import threading
from concurrent.futures import ProcessPoolExecutor, as_completed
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
        self.lock = threading.Lock()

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


def find_files(folders: list[str], recursive: bool = True) -> list[str]:
    exts = imaging.supported_extensions()
    out: list[str] = []
    seen: set[str] = set()
    for root in folders:
        walker = os.walk(root) if recursive else [(root, [], os.listdir(root))]
        for dirpath, dirnames, filenames in walker:
            dirnames[:] = [d for d in dirnames if not d.startswith(("$", "."))]
            for name in filenames:
                if os.path.splitext(name)[1].lower() in exts:
                    p = os.path.normpath(os.path.join(dirpath, name))
                    key = os.path.normcase(p)
                    if key not in seen:
                        seen.add(key)
                        out.append(p)
    return out


def _safe_fingerprint(path: str):
    try:
        return imaging.fingerprint(path), None
    except Exception as e:  # unreadable / corrupt file
        return None, f"{path}: {e}"


def fingerprint_all(paths, progress=None, cancel: threading.Event | None = None,
                    cache: Cache | None = None, workers: int | None = None):
    """Returns (fingerprints, errors). progress(done, total) is called as work completes."""
    cache = cache or Cache()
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
    if todo:
        workers = workers or max(1, (os.cpu_count() or 2) - 1)
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_safe_fingerprint, p) for p in todo]
            for fut in as_completed(futures):
                if cancel and cancel.is_set():
                    for f in futures:
                        f.cancel()
                    break
                fp, err = fut.result()
                if fp:
                    results.append(fp)
                    cache.put(fp)
                else:
                    errors.append(err)
                done += 1
                if progress and (done % 10 == 0 or done == total):
                    progress(done, total)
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

    buckets: dict[int, dict[int, list[dict]]] = {}
    for i in range(n):
        buckets.setdefault(loose.find(i), {}).setdefault(sure.find(i), []).append(fps[i])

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
