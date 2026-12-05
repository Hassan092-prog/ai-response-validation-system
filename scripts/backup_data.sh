#!/usr/bin/env bash
# Daily backup of the ai-validation Docker volume: SQLite evaluations DB, ChromaDB store, weights.
# SQLite files are copied with SQLite's online backup API, so the app can keep running.
# Output: $BACKUP_DIR/ai-validation-YYYYmmdd-HHMMSS.tar.gz, keeping the last $KEEP_DAYS days.
set -euo pipefail

BACKUP_DIR="${ARVS_BACKUP_DIR:-/mnt/SG1T/backups/ai-validation}"
VOLUME="${ARVS_VOLUME:-ai-validation-data}"
IMAGE="${ARVS_IMAGE:-ai-validation:1.0.0}"
KEEP_DAYS="${ARVS_KEEP_DAYS:-7}"

STAMP="$(date +%Y%m%d-%H%M%S)"
WORK="$BACKUP_DIR/.tmp-$STAMP"
OUT="$BACKUP_DIR/ai-validation-$STAMP.tar.gz"

mkdir -p "$WORK"
trap 'rm -rf "$WORK"' EXIT

docker run --rm -i --network none --user 1000:1000 --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges:true \
  -v "$VOLUME:/data" -v "$WORK:/out" --entrypoint python "$IMAGE" - <<'PY'
import os, shutil, sqlite3

SRC, OUT = "/data", "/out"
SQLITE_FILES = ["evaluations.db", "chroma_db/chroma.sqlite3"]
SKIP_SUFFIXES = ("-wal", "-shm", "-journal")

def online_copy(rel):
    src, dst = os.path.join(SRC, rel), os.path.join(OUT, rel)
    if not os.path.exists(src):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    s, d = sqlite3.connect(src), sqlite3.connect(dst)
    with d:
        s.backup(d)
    d.close(); s.close()

for rel in SQLITE_FILES:
    online_copy(rel)

for root, _dirs, files in os.walk(SRC):
    for name in files:
        rel = os.path.relpath(os.path.join(root, name), SRC)
        if rel in SQLITE_FILES or rel.endswith(SKIP_SUFFIXES):
            continue
        dst = os.path.join(OUT, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(root, name), dst)

for rel in SQLITE_FILES:
    p = os.path.join(OUT, rel)
    if os.path.exists(p):
        result = sqlite3.connect(p).execute("PRAGMA integrity_check").fetchone()[0]
        print(f"{rel}: integrity {result}")
        if result != "ok":
            raise SystemExit(f"integrity check failed for {rel}")
n = sqlite3.connect(os.path.join(OUT, "evaluations.db")).execute("SELECT COUNT(*) FROM evaluations").fetchone()[0]
print(f"evaluations rows: {n}")
PY

tar -C "$WORK" -czf "$OUT.partial" .
mv "$OUT.partial" "$OUT"
echo "backup written: $OUT ($(du -h "$OUT" | cut -f1))"

find "$BACKUP_DIR" -maxdepth 1 -type f -name 'ai-validation-*.tar.gz' -mtime +"$((KEEP_DAYS - 1))" -print -delete
