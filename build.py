"""Combine every Mac's weekly numbers into one file the dashboard reads."""
import glob, json, os, sys
src, out = sys.argv[1], sys.argv[2]
files = {}
for f in sorted(glob.glob(os.path.join(src, "*__*.json"))):
    try:
        rec = json.load(open(f))
    except (OSError, ValueError):
        continue
    if isinstance(rec, dict) and "updated" in rec and "projects" in rec:
        files[os.path.basename(f)[:-5]] = rec
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w") as fh:
    json.dump({"files": files}, fh, sort_keys=True, separators=(",", ":"))
print(f"{len(files)} files")
