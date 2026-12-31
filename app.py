"""Remote Career Workbench. Run with Python 3.10+; binds only to loopback."""
import base64,json,secrets,threading,time,re,urllib.parse,hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from workbench import common as C,db,collector,matching,ai,documents,tracker
TOKEN=secrets.token_urlsafe(32)
SESSIONS={};SESSION_LOCK=threading.Lock()
def begin_search(pid,criteria):
    rows=matching.search(pid,criteria)
    # Keep only lightweight immutable result records for stable scrolling.
    sid=secrets.token_urlsafe(18)
    small=[{k:v for k,v in j.items() if k!="description"} for j in rows]
    with SESSION_LOCK:
        for k,s in list(SESSIONS.items()):
            if time.monotonic()-s["created"]>86400:del SESSIONS[k]
        while len(SESSIONS)>=24:del SESSIONS[next(iter(SESSIONS))]
        SESSIONS[sid]={"profile_id":pid,"jobs":small,"created":time.monotonic()}
    return page(sid,0)
def page(sid,offset):
    with SESSION_LOCK:
        s=SESSIONS.get(sid)
        if not s:raise ValueError("Search expired. Search again.")
        rows=s["jobs"][offset:offset+25];total=len(s["jobs"]);pid=s["profile_id"]
    matching.mark_seen(pid,[r["id"] for r in rows])
    return {"search_id":sid,"profile_id":pid,"jobs":rows,"total":total,"next_offset":offset+len(rows) if offset+len(rows)<total else None}

def verify_binding(pid,jid,sid):
    if sid:
        with SESSION_LOCK:s=SESSIONS.get(sid)
        if not s or s["profile_id"]!=pid or not any(j["id"]==jid for j in s["jobs"]):raise ValueError("Use the candidate profile associated with the original search.")

def profile_payload(pid):
    p=db.profile(pid)
    keys=("first_name","last_name","email","phone","city","state","country","linkedin","github","portfolio","current_title")
    return {"version":1,"profile_id":pid,"profile_name":p["name"],"profile":{k:p[k] for k in keys},"answers":[{"question":a["question"],"answer":a["answer"]} for a in db.answers(pid)]}

def prepare(pid,b):
    jid=int(b["job_id"]);verify_binding(pid,jid,b.get("search_id"))
    p=db.profile(pid);j=db.job(jid)
    if not p["first_name"].strip() or not p["last_name"].strip():raise ValueError("Add the actual applicant's first and last name in Candidate profiles.")
    dest=C.safe_url(j["apply_url"] or j["url"])
    if not dest:raise ValueError("No valid employer URL.")
    a=db.create_application(pid,jid,b.get("draft_id"))
    return {"application_id":str(a["id"]),"url":dest,"profile":profile_payload(pid),"job":{"id":jid,"title":j["title"],"company":j["company"]}}

def manual(b):
    if b.get("remote_confirmed") is not True:raise ValueError("Confirm the job is fully remote and open to US applicants.")
    url=C.safe_url(b.get("url"))
    if not url or not str(b.get("title","")).strip() or not str(b.get("company","")).strip():raise ValueError("Enter the job title, employer and valid URL.")
    j={"source":"Manual","source_id":hashlib.sha256(C.canonical_url(url).encode()).hexdigest(),"title":b["title"],"company":b["company"],"description":str(b.get("description") or ""),"url":url,"apply_url":url,"location":"Remote · US (user confirmed)","employment":str(b.get("employment") or ""),"posted":str(b.get("posted") or "")}
    db.store_jobs([j])
    with db.connect() as c:return {"job_id":c.execute("SELECT id FROM jobs WHERE canonical=?",(C.canonical_url(url),)).fetchone()[0]}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):print(fmt%args)
    def respond(self,data,status=200,typ="application/json; charset=utf-8",filename=None):
        raw=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status);self.send_header("Content-Type",typ);self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if filename:self.send_header("Content-Disposition",f'attachment; filename="{filename}"')
        self.end_headers();self.wfile.write(raw)
    def local(self):return self.headers.get("Host") in (f"127.0.0.1:{C.PORT}",f"localhost:{C.PORT}")
    def auth(self):return self.headers.get("X-Workspace-Token")==TOKEN and self.headers.get("Origin") in (None,f"http://127.0.0.1:{C.PORT}",f"http://localhost:{C.PORT}")
    def do_GET(self):
        try:
            if not self.local():return self.respond({"error":"Invalid host."},403)
            u=urllib.parse.urlsplit(self.path);path=u.path;qs=urllib.parse.parse_qs(u.query);get=lambda k,d=None:qs.get(k,[d])[0]
            if not path.startswith("/api/"):
                mapping={"/":("index.html","text/html"),"/styles.css":("styles.css","text/css"),"/app.js":("app.js","text/javascript"),"/test-form":("test-form.html","text/html")}
                if path not in mapping:return self.respond({"error":"Not found."},404)
                f,t=mapping[path];raw=(C.ROOT/"static"/f).read_bytes().replace(b"__TOKEN__",TOKEN.encode())
                return self.respond(raw,typ=t+"; charset=utf-8")
            if not self.auth():return self.respond({"error":"Refresh the local workspace."},403)
            pid=int(get("profile_id",1))
            if path=="/api/bootstrap":return self.respond({"profiles":db.profiles(),"settings":db.settings(),"providers":ai.available(),"collector":collector.status(),"statuses":db.STATUSES})
            if path=="/api/profile":return self.respond({"profile":db.profile(pid),"answers":db.answers(pid)})
            if path=="/api/collector":return self.respond(collector.status())
            if path=="/api/jobs/page":return self.respond(page(get("search_id"),max(0,int(get("offset",0)))))
            if path=="/api/job":return self.respond(db.job(get("id")))
            if path=="/api/drafts":return self.respond({"drafts":db.drafts(pid)})
            if path=="/api/applications":return self.respond({"applications":db.applications(pid),"pending":tracker.pending(pid)})
            if path=="/api/history":return self.respond({"events":db.history(pid,get("id"))})
            return self.respond({"error":"Not found."},404)
        except (ValueError,TypeError,KeyError) as e:self.respond({"error":str(e)},400)
        except Exception as e:print(type(e).__name__);self.respond({"error":"Unexpected local error. See server console."},500)
    def do_POST(self):
        try:
            if not self.local() or not self.auth():return self.respond({"error":"Invalid workspace request."},403)
            length=int(self.headers.get("Content-Length",0))
            if not 0<length<=12_000_000:return self.respond({"error":"Invalid request size."},400)
            b=json.loads(self.rfile.read(length))
            if not isinstance(b,dict):raise ValueError("Expected an object.")
            path=urllib.parse.urlsplit(self.path).path
            pid=int(b.get("profile_id") or 1)
            if path=="/api/profile":return self.respond(db.save_profile(b.get("data",{}),pid if b.get("profile_id") else None))
            if path=="/api/answer":db.save_answer(pid,b["question"],b["answer"]);return self.respond({"ok":True})
            if path=="/api/answer/delete":
                with db.connect() as c:c.execute("DELETE FROM answers WHERE profile_id=? AND id=?",(pid,int(b["id"])))
                return self.respond({"ok":True})
            if path=="/api/settings":
                settings=collector.validate({**db.settings(),**b["settings"]});db.save_settings(settings);return self.respond(settings)
            if path=="/api/collector/start":return self.respond(collector.start())
            if path=="/api/jobs/search":return self.respond(begin_search(pid,b.get("filters",{})))
            if path=="/api/job/add":return self.respond(manual(b))
            if path=="/api/resume/import":return self.respond({"text":documents.read_resume(b["filename"],base64.b64decode(b["base64"],validate=True))})
            if path=="/api/resume/generate":
                if b.get("job_id"):verify_binding(pid,int(b["job_id"]),b.get("search_id"))
                return self.respond({"text":ai.resume(pid,b)})
            if path=="/api/answer/generate":return self.respond({"text":ai.question(pid,b)})
            if path=="/api/draft":
                if b.get("job_id"):verify_binding(pid,int(b["job_id"]),b.get("search_id"))
                return self.respond(db.save_draft(pid,b))
            if path=="/api/resume/docx":return self.respond(documents.make_docx(str(b.get("body","")),b.get("template","classic")),typ="application/vnd.openxmlformats-officedocument.wordprocessingml.document",filename="tailored-resume.docx")
            if path=="/api/application/prepare":return self.respond(prepare(pid,b))
            if path=="/api/application/save":
                verify_binding(pid,int(b["job_id"]),b.get("search_id"))
                return self.respond(db.create_application(pid,int(b["job_id"]),b.get("draft_id"),"Saved"))
            if path=="/api/application/status":return self.respond(db.update_application(pid,int(b["id"]),b["status"],b.get("note",""),b.get("confirmed") is True))
            if path=="/api/email/suggest":
                if b.get("base64"):b={**b,**tracker.parse_eml(base64.b64decode(b["base64"],validate=True))}
                return self.respond(tracker.suggest(pid,b,int(b["application_id"]) if b.get("application_id") else None))
            if path=="/api/email/scan":
                if b.get("authorized") is not True:raise ValueError("Confirm authorized access to this mailbox.")
                return self.respond(tracker.scan_imap(pid))
            if path=="/api/email/confirm":tracker.confirm(pid,int(b["id"]),int(b["application_id"]),b["status"],b.get("confirmed") is True);return self.respond({"ok":True})
            if path=="/api/email/dismiss":tracker.dismiss(pid,int(b["id"]));return self.respond({"ok":True})
            return self.respond({"error":"Not found."},404)
        except (ValueError,KeyError,TypeError) as e:self.respond({"error":str(e)},400)
        except Exception as e:print(type(e).__name__);self.respond({"error":"Unexpected local error. See server console."},500)

if __name__=="__main__":
    db.init()
    threading.Thread(target=collector.scheduler,daemon=True).start()
    print(f"Remote Career Workbench: http://127.0.0.1:{C.PORT}\nKeep this terminal open; Ctrl+C stops collection and the dashboard.")
    ThreadingHTTPServer(("127.0.0.1",C.PORT),Handler).serve_forever()
