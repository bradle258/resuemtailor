"""Import a separate older Remote Role Studio SQLite database; never alter original."""
import argparse,sqlite3,json,hashlib
from pathlib import Path
from workbench import db,common as C
parser=argparse.ArgumentParser()
parser.add_argument("old_database",help="Path to old data/workspace.sqlite3")
args=parser.parse_args()
path=Path(args.old_database).resolve()
if not path.is_file() or path==db.DB.resolve():raise SystemExit("Select the previous project's database, not the new one.")
db.init()
key="migration:"+hashlib.sha256(str(path).encode()).hexdigest()
with db.connect() as con:
    if con.execute("SELECT 1 FROM settings WHERE key=?",(key,)).fetchone():raise SystemExit("This old database was imported already.")
src=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True);src.row_factory=sqlite3.Row
def table(name):return src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone()
pm={};jm={};count=0
if not table("profiles"):raise SystemExit("Expected the v0.2 database with profiles.")
for p in src.execute("SELECT * FROM profiles"):
    old=json.loads(p["data"]);new={**old,"name":old.get("profile_name","Imported profile"),"keywords":old.get("search_keywords","")}
    pm[p["id"]]=db.save_profile(new)["id"]
if table("profile_answers"):
    for a in src.execute("SELECT * FROM profile_answers"):
        if a["profile_id"] in pm:
            try:db.save_answer(pm[a["profile_id"]],a["question"],a["answer"])
            except ValueError:pass
for j in src.execute("SELECT * FROM jobs"):
    j=dict(j);db.store_jobs([j])
    with db.connect() as c:r=c.execute("SELECT id FROM jobs WHERE canonical=?",(C.canonical_url(j["url"]),)).fetchone()
    if r:jm[j["id"]]=r["id"]
if table("drafts"):
    for d in src.execute("SELECT * FROM drafts"):
        d=dict(d);pid=pm.get(d.get("profile_id",1))
        if pid and d["kind"]=="resume" and d["text"].strip():
            db.save_draft(pid,{"job_id":jm.get(d["job_id"]),"title":"Imported resume draft","body":d["text"]})
if table("profile_jobs"):
    for a in src.execute("SELECT * FROM profile_jobs"):
        if a["profile_id"] not in pm or a["job_id"] not in jm or a["status"] not in ("Saved","Applied"):continue
        record=db.create_application(pm[a["profile_id"]],jm[a["job_id"]],status="Saved")
        if a["status"]=="Applied":
            with db.connect() as c:c.execute("UPDATE applications SET notes=? WHERE id=?",("Old project marked this Applied. Confirm the actual submission before changing status.",record["id"]))
with db.connect() as con:con.execute("INSERT INTO settings(key,value) VALUES(?,?)",(key,"true"))
src.close()
print(f"Imported {len(pm)} profiles and {len(jm)} jobs, plus supported answers/resume drafts. Old file unchanged. Review imported application records.")
