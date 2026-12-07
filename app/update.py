"""SongHub Studio updates itself from GitHub when it opens.

The newest version of github.com/ottotree-developer/KaraHub (public) is compared with the one this copy
has (app/.version). When GitHub has a newer one, its files are written over this copy and the app
restarts. Nothing else is touched: songs, work folders, the Python environment and the editor engine
(.exe, not on GitHub) stay. Files a newer version no longer has are removed, but only files an earlier
update itself put there.

Skipped when: this copy is a git checkout (the developer's PC: git is used there), KARAHUB_NO_UPDATE=1,
or GitHub cannot be reached (no internet = the app opens as it is).
"""
import io, json, os, urllib.request, zipfile
from pathlib import Path

REPO = "ottotree-developer/KaraHub"
BRANCH = "main"


def _get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "SongHubStudio-updater",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def update(root, log=print):
    """Returns the new version's first commit line when files were changed (restart the app), else None."""
    root = Path(root)
    if (root / ".git").exists() or os.environ.get("KARAHUB_NO_UPDATE") == "1":
        return None
    ver = root / "app" / ".version"
    have = ver.read_text(encoding="utf-8").strip() if ver.exists() else ""
    try:
        c = json.loads(_get(f"https://api.github.com/repos/{REPO}/commits/{BRANCH}", 5))
        sha, msg = c["sha"], c["commit"]["message"].splitlines()[0]
    except Exception as ex:
        log(f"update: GitHub not reached ({ex}); opening as it is")
        return None
    if sha == have:
        return None
    log(f"update: {have[:10] or '(none)'} -> {sha[:10]}")
    try:
        data = _get(f"https://codeload.github.com/{REPO}/zip/{sha}", 120)
        z = zipfile.ZipFile(io.BytesIO(data))
        new = {}
        for info in z.infolist():
            if info.is_dir():
                continue
            rel = info.filename.split("/", 1)[1] if "/" in info.filename else ""
            if not rel or rel.startswith("/") or ".." in rel.split("/"):
                continue
            new[rel] = info
    except Exception as ex:
        log(f"update: download failed ({ex}); opening as it is")
        return None
    changed = 0
    for rel, info in new.items():
        dst = root / rel
        body = z.read(info)
        if dst.exists() and dst.read_bytes() == body:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".new")
        tmp.write_bytes(body)
        os.replace(tmp, dst)
        changed += 1
    man = root / "app" / ".update-files.json"
    try:
        old = set(json.loads(man.read_text(encoding="utf-8"))) if man.exists() else set()
    except Exception:
        old = set()
    for rel in sorted(old - set(new)):
        try:
            (root / rel).unlink()
            changed += 1
        except OSError:
            pass
    man.write_text(json.dumps(sorted(new), ensure_ascii=False), encoding="utf-8")
    ver.write_text(sha, encoding="utf-8")
    log(f"update: {changed} file(s) changed")
    return msg if changed else None


if __name__ == "__main__":
    print(update(Path(__file__).resolve().parent.parent))
