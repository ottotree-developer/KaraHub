"""SongHub Studio updates itself from GitHub when it opens.

The newest version of github.com/ottotree-developer/KaraHub (public) is compared with the one this copy
has (app/.version). When GitHub has a newer one, its files are written over this copy and the app
restarts. Nothing else is touched: songs, work folders, the Python environment and the editor engine
(.exe, not on GitHub) stay. Files a newer version no longer has are removed, but only files an earlier
update itself put there.

The editor engine (engine/editor/polykara-cli.exe) comes from the KaraHub release "engine": when that release
has a newer polykara-cli.exe it is downloaded too, but only on a PC whose engine came from there (app/install.ps1
writes engine/editor/.engine-version); an engine put in place by hand is left alone.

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


def update_engine(root, log=print):
    """A newer polykara-cli.exe from the release "engine". Returns True when it was replaced."""
    ed = Path(root) / "engine" / "editor"
    stamp, exe = ed / ".engine-version", ed / "polykara-cli.exe"
    if not stamp.exists() or not exe.exists():
        return False
    try:
        rel = json.loads(_get(f"https://api.github.com/repos/{REPO}/releases/tags/engine", 5))
        asset = next(a for a in rel["assets"] if a["name"] == "polykara-cli.exe")
    except Exception as ex:
        log(f"update: engine release not reached ({ex})")
        return False
    if str(asset["id"]) == stamp.read_text(encoding="utf-8").strip():
        return False
    try:
        req = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": "SongHubStudio-updater"})
        with urllib.request.urlopen(req, timeout=300) as r:
            body = r.read()
        if len(body) != asset["size"]:
            raise IOError(f"{len(body)} of {asset['size']} bytes")
        tmp = exe.with_name(exe.name + ".new")
        tmp.write_bytes(body)
        os.replace(tmp, exe)
    except Exception as ex:
        log(f"update: engine download failed ({ex}); keeping the old one")
        return False
    stamp.write_text(str(asset["id"]), encoding="utf-8")
    log(f"update: editor engine -> release asset {asset['id']}")
    return True


def update(root, log=print):
    """Returns the new version's first commit line when files were changed (restart the app), else None."""
    root = Path(root)
    if os.environ.get("KARAHUB_NO_UPDATE") == "1":
        return None
    engine = update_engine(root, log)
    if (root / ".git").exists():
        return "SongHub Studio editor engine" if engine else None
    ver = root / "app" / ".version"
    have = ver.read_text(encoding="utf-8").strip() if ver.exists() else ""
    try:
        c = json.loads(_get(f"https://api.github.com/repos/{REPO}/commits/{BRANCH}", 5))
        sha, msg = c["sha"], c["commit"]["message"].splitlines()[0]
    except Exception as ex:
        log(f"update: GitHub not reached ({ex}); opening as it is")
        return "SongHub Studio editor engine" if engine else None
    if sha == have:
        return "SongHub Studio editor engine" if engine else None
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
        return "SongHub Studio editor engine" if engine else None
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
    return msg if changed else ("SongHub Studio editor engine" if engine else None)


if __name__ == "__main__":
    print(update(Path(__file__).resolve().parent.parent))
