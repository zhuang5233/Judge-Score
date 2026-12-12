"""Copy media under restored event keys while preserving original recordings."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

def folder(key):
    return hashlib.sha256(key.encode()).hexdigest()

def main():
    database = os.environ["AE_RESTORED_DB"]
    media = Path(os.environ["AE_ARCHIVE_MEDIA"])
    destination = Path(os.environ["AE_RESTORE_MEDIA"])
    ids = subprocess.check_output(["psql", "-XAt", "-d", database, "-c", "select id from competition_event order by id"], text=True).splitlines()
    for event_id in ids:
        original = "host-aerial_competition-" + event_id
        restored = f"host-{database}-{event_id}"
        source = media / folder(original)
        if not source.is_dir():
            continue
        with tempfile.TemporaryDirectory(dir=destination) as temp:
            staging = Path(temp) / "clips"
            staging.mkdir()
            for record in source.glob("*.json"):
                item = json.loads(record.read_text())
                if item["event"] != original or item["id"] != record.stem:
                    raise ValueError(f"录像清单与赛事不匹配：{record.name}")
                name = item.get("filename", record.stem + ".mp4")
                if Path(name).name != name or not name.endswith(".mp4"):
                    raise ValueError(f"录像文件名无效：{record.name}")
                movie = source / name
                shutil.copy2(movie, staging / movie.name)
                item["event"] = restored
                (staging / record.name).write_text(json.dumps(item, ensure_ascii=False))
            originals = source / "obs"
            if originals.is_dir():
                (staging / "obs").mkdir()
                for movie in originals.glob("*.mkv"):
                    shutil.copy2(movie, staging / "obs" / movie.name)
            staging.rename(destination / folder(restored))

if __name__ == "__main__":
    main()
