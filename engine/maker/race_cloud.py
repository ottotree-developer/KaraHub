"""
PROJECT RACE — cloud upload for Race mode.

Uploads every Ready song to the shared cloud library that all outlets sync from, and takes a song
back down if staff later move it out of Ready/Published (to Needs review, Lyrics mismatch, Failed,
or back into Inbox to be fixed).

Works with Amazon S3 and with Alibaba Cloud OSS (through its S3-compatible access), or any other
S3-compatible storage. Fill in  cloud_settings.json  next to this file and set "enabled": true.

In the cloud bucket, under the prefix (default "ProjectRace/library/"):
    <Language>/<Artist> - <Title>.mp4     the karaoke video
    <Language>/<Artist> - <Title>.json    title, artist, language, size, upload time
    library.json, library.csv             the full list of songs in the library
"""
import csv, io, json, re, threading, time
from datetime import datetime
from pathlib import Path

TEMPLATE = {
    "enabled": False,
    "provider": "aws",
    "bucket": "",
    "region": "ap-southeast-1",
    "endpoint": "",
    "access_key": "",
    "secret_key": "",
    "prefix": "ProjectRace/library/",
    "_help": ("provider: aws, alibaba or other. For Alibaba Cloud OSS use the bucket's region, e.g. "
              "oss-ap-southeast-3 for Kuala Lumpur; endpoint can stay empty. For other S3-compatible "
              "storage, put its address in endpoint. Use a key that may only upload to and delete from "
              "this one bucket."),
}
LIVE = ("ready", "published")
TAKE_DOWN = ("review", "mismatch", "failed", "queued")        # not "missing": a folder moved off this computer stays live
RETRY_AFTER = 300


def load_settings(path):
    path = Path(path)
    cfg = dict(TEMPLATE)
    try:
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        path.write_text(json.dumps(TEMPLATE, indent=1), encoding="utf-8")
    except Exception:
        pass
    return cfg


def ready_to_use(cfg):
    return bool(cfg.get("enabled") and cfg.get("bucket") and cfg.get("access_key") and cfg.get("secret_key"))


def make_client(cfg):
    import boto3
    from botocore.config import Config
    provider = (cfg.get("provider") or "aws").lower()
    region = (cfg.get("region") or "").strip() or None
    endpoint = (cfg.get("endpoint") or "").strip() or None
    if provider == "alibaba":
        if region and not region.startswith("oss-"):
            region = "oss-" + region
        endpoint = endpoint or f"https://{region}.aliyuncs.com"
        style = "virtual"
    else:
        style = "auto"
    return boto3.client(
        "s3", region_name=(region.replace("oss-", "") if provider == "alibaba" and region else region),
        endpoint_url=endpoint, aws_access_key_id=cfg["access_key"], aws_secret_access_key=cfg["secret_key"],
        config=Config(signature_version="s3v4", s3={"addressing_style": style},
                      retries={"max_attempts": 5, "mode": "standard"}, connect_timeout=20, read_timeout=120))


def _safe(s):
    s = re.sub(r'[\\/:*?"<>|#%{}^~\[\]`]+', " ", str(s or ""))
    return re.sub(r"\s+", " ", s).strip() or "Unknown"


def key_for(rec, cfg):
    prefix = cfg.get("prefix") or ""
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    name = f"{rec.get('artist')} - {rec.get('title')}" if rec.get("artist") else (rec.get("title") or rec.get("song"))
    return f"{prefix}{_safe(rec.get('language') or 'Other').title()}/{_safe(name)}.mp4"


class Uploader(threading.Thread):
    """Runs beside Race mode so uploads never hold up song making."""

    def __init__(self, here, done_dir, db, lock, refresh, save, log):
        super().__init__(daemon=True)
        self.settings_path = Path(here) / "cloud_settings.json"
        self.done, self.db, self.lock = Path(done_dir), db, lock
        self.refresh, self.save, self.log = refresh, save, log
        self.client, self.client_cfg, self.said_off = None, None, False

    def run(self):
        while True:
            try:
                self.cycle()
            except Exception as ex:
                self.log(f"Cloud: {ex}")
            time.sleep(30)

    def _client(self, cfg):
        sig = json.dumps({k: cfg.get(k) for k in ("provider", "bucket", "region", "endpoint", "access_key", "secret_key")})
        if self.client is None or self.client_cfg != sig:
            self.client, self.client_cfg = make_client(cfg), sig
        return self.client

    def cycle(self):
        cfg = load_settings(self.settings_path)
        if not ready_to_use(cfg):
            if not self.said_off:
                self.log("Cloud upload is off (fill in cloud_settings.json to turn it on).")
                self.said_off = True
            return
        self.said_off = False
        s3 = self._client(cfg)
        bucket = cfg["bucket"]
        with self.lock:
            self.refresh(self.db)
            items = [(n, dict(r)) for n, r in self.db.items()]
        changed = False
        for name, rec in items:
            st, cs = rec.get("status"), rec.get("cloud")
            if st in LIVE and cs != "uploaded" and rec.get("video"):
                if time.time() < rec.get("cloud_retry_at", 0):
                    continue
                key = rec.get("cloud_key") or key_for(rec, cfg)
                path = self.done / rec["video"]
                try:
                    self.log(f"Cloud: uploading {name}")
                    s3.upload_file(str(path), bucket, key, ExtraArgs={"ContentType": "video/mp4"})
                    meta = {"title": rec.get("title"), "artist": rec.get("artist"), "language": rec.get("language"),
                            "video": key, "size_bytes": path.stat().st_size,
                            "uploaded_at": datetime.now().isoformat(timespec="seconds")}
                    s3.put_object(Bucket=bucket, Key=key[:-4] + ".json", ContentType="application/json",
                                  Body=json.dumps(meta, ensure_ascii=False, indent=1).encode("utf-8"))
                    upd = {"cloud": "uploaded", "cloud_key": key, "cloud_at": meta["uploaded_at"],
                           "cloud_error": "", "cloud_retry_at": 0}
                    self.log(f"Cloud: uploaded {name}")
                except Exception as ex:
                    upd = {"cloud": "retry", "cloud_error": str(ex)[:200], "cloud_retry_at": time.time() + RETRY_AFTER}
                    self.log(f"Cloud: upload failed for {name}, will retry in 5 minutes ({str(ex)[:120]})")
                with self.lock:
                    if name in self.db:
                        self.db[name].update(upd)
                changed = True
            elif st in TAKE_DOWN and cs == "uploaded" and rec.get("cloud_key"):
                key = rec["cloud_key"]
                try:
                    s3.delete_object(Bucket=bucket, Key=key)
                    s3.delete_object(Bucket=bucket, Key=key[:-4] + ".json")
                    upd = {"cloud": "removed", "cloud_at": datetime.now().isoformat(timespec="seconds")}
                    self.log(f"Cloud: took down {name} (moved out of Ready)")
                except Exception as ex:
                    upd = {"cloud_error": str(ex)[:200]}
                with self.lock:
                    if name in self.db:
                        self.db[name].update(upd)
                changed = True
        if changed:
            with self.lock:
                self.save(self.db)
            self.library_dirty = True
        if getattr(self, "library_dirty", False):
            try:
                self.write_library(s3, cfg)
                self.library_dirty = False
            except Exception as ex:
                self.log(f"Cloud: library list not updated yet, will retry ({str(ex)[:100]})")

    def write_library(self, s3, cfg):
        with self.lock:
            live = sorted((r for r in self.db.values() if r.get("cloud") == "uploaded"),
                          key=lambda r: (r.get("language") or "", r.get("artist") or "", r.get("title") or ""))
        prefix = cfg.get("prefix") or ""
        if prefix and not prefix.endswith("/"):
            prefix += "/"
        rows = [{"title": r.get("title"), "artist": r.get("artist"), "language": r.get("language"),
                 "video": r.get("cloud_key"), "uploaded_at": r.get("cloud_at")} for r in live]
        s3.put_object(Bucket=cfg["bucket"], Key=prefix + "library.json", ContentType="application/json",
                      Body=json.dumps({"updated": datetime.now().isoformat(timespec="seconds"), "count": len(rows),
                                       "songs": rows}, ensure_ascii=False, indent=1).encode("utf-8"))
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=["title", "artist", "language", "video", "uploaded_at"])
        w.writeheader()
        w.writerows(rows)
        s3.put_object(Bucket=cfg["bucket"], Key=prefix + "library.csv", ContentType="text/csv",
                      Body=buf.getvalue().encode("utf-8-sig"))
