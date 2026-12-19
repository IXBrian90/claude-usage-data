"""Build data/all.json for the dashboard.

  python3 build.py <private repo checkout> data/all.json

- files:    every Mac's weekly usage numbers (from data/ in the private repo)
- days:     every Mac's day-by-day numbers (data/<host>__days.json), for the 3D view
- checkins: when each Mac uploaded, last 15 days (from the private repo's git log)
- commits:  code commits per project repo, last 15 days, all branches, from GitHub
            (needs GH_TOKEN). Only time and author are kept: no messages, no code.
"""
import datetime, glob, json, os, subprocess, sys, urllib.request

src, out = sys.argv[1], sys.argv[2]
DAYS = 15
now = datetime.datetime.now(datetime.timezone.utc)
since = now - datetime.timedelta(days=DAYS)

# 1. Usage numbers.
files, days = {}, {}
for f in sorted(glob.glob(os.path.join(src, "data", "*__*.json"))):
    try:
        rec = json.load(open(f))
    except (OSError, ValueError):
        continue
    key = os.path.basename(f)[:-5]
    if key.endswith("__days"):
        if isinstance(rec, dict) and isinstance(rec.get("days"), dict):
            days[key[:-6]] = rec["days"]
    elif isinstance(rec, dict) and "updated" in rec and "projects" in rec:
        files[key] = rec

# 2. Mac check-ins: commits named "<host> usage ...".
checkins = {}
log = subprocess.run(["git", "-C", src, "log", f"--since={DAYS} days ago", "--format=%ct %s"],
                     capture_output=True, text=True).stdout
for line in log.splitlines():
    t, _, msg = line.partition(" ")
    host, sep, _ = msg.partition(" usage ")
    if sep and t.isdigit():
        checkins.setdefault(host, []).append(int(t))
hosts = {k.split("__")[0] for k in files}
days = {h: v for h, v in days.items() if h in hosts}
checkins = {h: sorted(v) for h, v in checkins.items() if h in hosts}

# 3. Project commits from GitHub, all branches, deduplicated.
repos = set()
cutoff = (now - datetime.timedelta(days=21)).strftime("%Y-%m-%d")
for key, rec in files.items():
    if key.split("__")[-1] >= cutoff:
        repos |= {n for n in rec["projects"] if "/" in n and not n.endswith("(no repo)")}
repos = sorted(repos)

commits, noaccess = {}, []
token = os.environ.get("GH_TOKEN")
def gql(query):
    req = urllib.request.Request("https://api.github.com/graphql", json.dumps({"query": query}).encode(),
                                 {"Authorization": f"bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

if token:
    iso = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    for i in range(0, len(repos), 8):
        chunk = repos[i:i + 8]
        parts = []
        for j, r in enumerate(chunk):
            owner, name = r.split("/", 1)
            parts.append(f'r{j}:repository(owner:{json.dumps(owner)},name:{json.dumps(name)}){{'
                         'refs(first:30,refPrefix:"refs/heads/",orderBy:{field:TAG_COMMIT_DATE,direction:DESC}){nodes{'
                         f'target{{... on Commit{{history(since:"{iso}",first:100){{nodes{{'
                         'oid committedDate messageHeadline author{name user{login}}}}}}}}}')
        try:
            res = gql("query{" + " ".join(parts) + "}")
        except Exception as e:
            print("GitHub query failed:", e)
            continue
        for e in (res.get("errors") or [])[:3]:
            print("GitHub:", e.get("message"))
        data = res.get("data") or {}
        for j, r in enumerate(chunk):
            repo = data.get(f"r{j}")
            if not repo:
                noaccess.append(r)
                continue
            seen = {}
            for ref in repo["refs"]["nodes"]:
                for c in ((ref.get("target") or {}).get("history") or {}).get("nodes", []):
                    head = c.get("messageHeadline") or ""
                    if " usage 20" in head or head.startswith("numbers 20"):
                        continue  # the usage robots' own uploads (Macs, and this repo's sync) are not work
                    a = c.get("author") or {}
                    who = (a.get("user") or {}).get("login") or a.get("name") or "?"
                    t = int(datetime.datetime.fromisoformat(c["committedDate"].replace("Z", "+00:00")).timestamp())
                    seen[c["oid"]] = [t, who]
            commits[r] = sorted(seen.values())

os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w") as fh:
    json.dump({"files": files, "days": days, "checkins": checkins, "commits": commits, "noaccess": noaccess},
              fh, sort_keys=True, separators=(",", ":"))
print(f"{len(files)} files, {len(days)} day histories, {sum(map(len, checkins.values()))} check-ins, "
      f"{sum(map(len, commits.values()))} commits in {len(commits)} repos, no access: {noaccess}")
