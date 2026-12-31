"""SQLite store; independent applicant profiles, global job catalog and audit trails."""
import sqlite3,json,hashlib
from contextlib import contextmanager
from . import common as C
DB=C.DATA/"workbench.sqlite3"
PROFILE_FIELDS={"name":"My profile","first_name":"","last_name":"","email":"","phone":"","city":"","state":"","country":"","linkedin":"","github":"","portfolio":"","current_title":"","skills":"","target_titles":"","keywords":"","resume":"","notes":"","experience":"","industry":""}
DEFAULT_SETTINGS={"auto_collect":False,"interval_hours":8,"jobicy":True,"jsearch":False,"jsearch_queries":"Software Engineer, AI Engineer, Data Engineer","max_pages":3,"boards":[],"provider":"ollama","model":"qwen2.5:7b"}
STATUSES=["Saved","Drafting","Submitted","Received","Under review","Assessment","Interview","Offer","Rejected","Withdrawn"]

@contextmanager
def connect():
    C.DATA.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=15)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:c.close()

def init():
    with connect() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS profiles(id INTEGER PRIMARY KEY,name TEXT NOT NULL,data TEXT NOT NULL,updated TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,source TEXT,source_id TEXT,title TEXT,company TEXT,location TEXT,description TEXT,url TEXT,canonical TEXT UNIQUE,apply_url TEXT,employment TEXT,salary TEXT,salary_min REAL,salary_max REAL,posted TEXT,first_seen TEXT,last_seen TEXT,active INTEGER DEFAULT 1,UNIQUE(source,source_id));
        CREATE TABLE IF NOT EXISTS seen(profile_id INTEGER REFERENCES profiles(id),job_id INTEGER REFERENCES jobs(id),seen_at TEXT,PRIMARY KEY(profile_id,job_id));
        CREATE TABLE IF NOT EXISTS answers(id INTEGER PRIMARY KEY,profile_id INTEGER REFERENCES profiles(id),question TEXT,answer TEXT,UNIQUE(profile_id,question));
        CREATE TABLE IF NOT EXISTS drafts(id INTEGER PRIMARY KEY,profile_id INTEGER REFERENCES profiles(id),job_id INTEGER REFERENCES jobs(id),title TEXT,body TEXT,template TEXT,created TEXT,updated TEXT);
        CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY,profile_id INTEGER REFERENCES profiles(id),job_id INTEGER REFERENCES jobs(id),draft_id INTEGER REFERENCES drafts(id),status TEXT,submitted TEXT,updated TEXT,notes TEXT DEFAULT '',UNIQUE(profile_id,job_id));
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,application_id INTEGER REFERENCES applications(id),status TEXT,note TEXT,created TEXT);
        CREATE TABLE IF NOT EXISTS evidence(id INTEGER PRIMARY KEY,profile_id INTEGER REFERENCES profiles(id),application_id INTEGER REFERENCES applications(id),digest TEXT,sender TEXT,subject TEXT,body TEXT,suggested TEXT,decision TEXT DEFAULT 'pending',created TEXT,UNIQUE(profile_id,digest));
        CREATE TABLE IF NOT EXISTS collection_runs(id INTEGER PRIMARY KEY,started TEXT,ended TEXT,result TEXT);
        """)
        if not c.execute("SELECT 1 FROM profiles").fetchone():
            p=dict(PROFILE_FIELDS)
            c.execute("INSERT INTO profiles(name,data,updated) VALUES(?,?,?)",(p["name"],json.dumps(p),C.now()))

def settings():
    with connect() as c:
        rows=c.execute("SELECT key,value FROM settings").fetchall()
    return {**DEFAULT_SETTINGS,**{r["key"]:json.loads(r["value"]) for r in rows}}

def save_settings(data):
    with connect() as c:
        for k in DEFAULT_SETTINGS:
            if k in data:c.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(k,json.dumps(data[k])))

def profile(pid):
    with connect() as c:r=c.execute("SELECT * FROM profiles WHERE id=?",(int(pid),)).fetchone()
    if not r:raise ValueError("Profile not found.")
    return {**PROFILE_FIELDS,**json.loads(r["data"]),"id":r["id"]}

def profiles():
    with connect() as c:return [dict(r) for r in c.execute("SELECT id,name,updated FROM profiles ORDER BY id")]

def save_profile(data,pid=None):
    p={**(profile(pid) if pid else PROFILE_FIELDS)}
    for k in PROFILE_FIELDS:
        if k in data:p[k]=str(data[k] or "")[:100000 if k=="resume" else 10000]
    p.pop("id",None)
    p["name"]=p["name"].strip()[:120] or "My profile"
    with connect() as c:
        if pid:c.execute("UPDATE profiles SET name=?,data=?,updated=? WHERE id=?",(p["name"],json.dumps(p),C.now(),int(pid)))
        else:pid=c.execute("INSERT INTO profiles(name,data,updated) VALUES(?,?,?)",(p["name"],json.dumps(p),C.now())).lastrowid
    return profile(pid)

def answers(pid):
    profile(pid)
    with connect() as c:return [dict(r) for r in c.execute("SELECT * FROM answers WHERE profile_id=? ORDER BY id DESC",(int(pid),))]

def save_answer(pid,question,answer):
    profile(pid);question=str(question).strip();answer=str(answer).strip()
    if not question or not answer:raise ValueError("Question and answer are required.")
    if C.SENSITIVE.search(question):raise ValueError("Sensitive and legal questions should be answered on the employer form.")
    with connect() as c:c.execute("INSERT INTO answers(profile_id,question,answer) VALUES(?,?,?) ON CONFLICT(profile_id,question) DO UPDATE SET answer=excluded.answer",(pid,question[:1000],answer[:6000]))

def job(jid):
    with connect() as c:r=c.execute("SELECT * FROM jobs WHERE id=?",(int(jid),)).fetchone()
    if not r:raise ValueError("Job not found.")
    return dict(r)

def store_jobs(rows):
    inserted=updated=0
    with connect() as c:
        for j in rows:
            url=C.safe_url(j.get("url"))
            if not url or not j.get("title") or not j.get("company"):continue
            ca=C.canonical_url(url)
            r=c.execute("SELECT id,source,source_id FROM jobs WHERE canonical=? OR (source=? AND source_id=?) ORDER BY canonical=? DESC LIMIT 1",(ca,j["source"],str(j["source_id"]),ca)).fetchone()
            vals=(str(j["title"])[:350],str(j["company"])[:250],str(j.get("location") or "")[:500],str(j.get("description") or "")[:100000],url,C.safe_url(j.get("apply_url")) or url,str(j.get("employment") or ""),str(j.get("salary") or ""),j.get("salary_min"),j.get("salary_max"),str(j.get("posted") or ""),C.now())
            if r:
                # Preserve the original source identity if another feed supplies the same URL.
                c.execute("UPDATE jobs SET title=?,company=?,location=?,description=?,url=?,apply_url=?,employment=?,salary=?,salary_min=?,salary_max=?,posted=COALESCE(NULLIF(?,''),posted),last_seen=?,active=1 WHERE id=?",(*vals,r["id"]))
                updated+=1
            else:
                c.execute("INSERT INTO jobs(source,source_id,canonical,title,company,location,description,url,apply_url,employment,salary,salary_min,salary_max,posted,last_seen,first_seen) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(j["source"],str(j["source_id"]),ca,*vals,C.now()))
                inserted+=1
    return {"added":inserted,"updated":updated}

def draft(did,pid):
    with connect() as c:r=c.execute("SELECT * FROM drafts WHERE id=? AND profile_id=?",(int(did),int(pid))).fetchone()
    if not r:raise ValueError("Draft does not belong to this profile.")
    return dict(r)

def drafts(pid):
    profile(pid)
    with connect() as c:return [dict(r) for r in c.execute("SELECT * FROM drafts WHERE profile_id=? ORDER BY updated DESC LIMIT 100",(pid,))]

def save_draft(pid,data):
    profile(pid)
    jid=int(data["job_id"]) if data.get("job_id") else None
    if jid:job(jid)
    title=str(data.get("title") or "Resume draft")[:250];body=str(data.get("body") or "")[:120000]
    template=data.get("template","classic")
    if template not in ("classic","modern","compact"):raise ValueError("Unknown template.")
    if not body.strip():raise ValueError("Resume draft is empty.")
    with connect() as c:
        did=data.get("id")
        if did:
            old=draft(did,pid)
            if old["job_id"]!=jid:raise ValueError("Save a new draft for a different job.")
            c.execute("UPDATE drafts SET title=?,body=?,template=?,updated=? WHERE id=? AND profile_id=?",(title,body,template,C.now(),did,pid))
        else:did=c.execute("INSERT INTO drafts(profile_id,job_id,title,body,template,created,updated) VALUES(?,?,?,?,?,?,?)",(pid,jid,title,body,template,C.now(),C.now())).lastrowid
    return draft(did,pid)

def application(aid,pid):
    with connect() as c:r=c.execute("SELECT * FROM applications WHERE id=? AND profile_id=?",(int(aid),int(pid))).fetchone()
    if not r:raise ValueError("Application does not belong to this profile.")
    return dict(r)

def applications(pid):
    profile(pid)
    with connect() as c:return [dict(r) for r in c.execute("SELECT a.*,j.title,j.company,j.url,j.apply_url FROM applications a JOIN jobs j ON j.id=a.job_id WHERE a.profile_id=? ORDER BY a.updated DESC",(pid,))]

def create_application(pid,jid,did=None,status="Drafting"):
    profile(pid);job(jid)
    if did:
        d=draft(did,pid)
        if d["job_id"]!=jid:raise ValueError("The selected resume version is not for this job.")
    if status not in ("Drafting","Saved"):raise ValueError("Submission must be confirmed separately.")
    with connect() as c:
        r=c.execute("SELECT * FROM applications WHERE profile_id=? AND job_id=?",(pid,jid)).fetchone()
        if r:
            aid=r["id"]
            if did and not r["submitted"]:c.execute("UPDATE applications SET draft_id=?,updated=? WHERE id=?",(did,C.now(),aid))
            if status=="Drafting" and r["status"]=="Saved":c.execute("UPDATE applications SET status=?,updated=? WHERE id=?",("Drafting",C.now(),aid))
        else:
            aid=c.execute("INSERT INTO applications(profile_id,job_id,draft_id,status,updated) VALUES(?,?,?,?,?)",(pid,jid,did,status,C.now())).lastrowid
            c.execute("INSERT INTO events(application_id,status,note,created) VALUES(?,?,?,?)",(aid,status,"Application record created; not submitted.",C.now()))
    return application(aid,pid)

def update_application(pid,aid,status,note="",confirmed=False):
    old=application(aid,pid)
    if status not in STATUSES:raise ValueError("Unknown status.")
    if status not in ("Saved","Drafting") and not confirmed:raise ValueError("Confirm the actual application event first.")
    if status not in ("Saved","Drafting","Submitted","Withdrawn") and not old["submitted"]:raise ValueError("Confirm submission before recording employer responses.")
    if old["submitted"] and status in ("Saved","Drafting"):raise ValueError("This record already has a submission timestamp.")
    submitted=old["submitted"] or (C.now() if status=="Submitted" else None)
    with connect() as c:
        c.execute("UPDATE applications SET status=?,submitted=?,updated=?,notes=? WHERE id=? AND profile_id=?",(status,submitted,C.now(),str(note)[:2000],aid,pid))
        c.execute("INSERT INTO events(application_id,status,note,created) VALUES(?,?,?,?)",(aid,status,str(note)[:2000],C.now()))
    return application(aid,pid)

def history(pid,aid):
    application(aid,pid)
    with connect() as c:return [dict(r) for r in c.execute("SELECT * FROM events WHERE application_id=? ORDER BY id DESC",(aid,))]
