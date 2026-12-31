"""Scheduled, bounded collection from provider feeds, separate from the local search."""
import json,re,threading,time
import urllib.parse
from . import common as C,db
LOCK=threading.Lock()
STATE_LOCK=threading.Lock()
STATE={"running":False,"last":None,"message":"No collection run yet."}

def num(x):
    try:
        n=float(x)
        return n if 0<n<100_000_000 else None
    except (ValueError,TypeError):return None

def employment(v):
    if isinstance(v,list):v=", ".join(map(str,v))
    s=str(v or "").lower().replace("_"," ").replace("-"," ")
    return "Full-time" if "full" in s else "Part-time" if "part" in s else "Contract" if "contract" in s else "Internship" if "intern" in s else str(v or "")

def eligible_location(loc,remote=False):
    """Conservative, explicit US/global eligibility for employer feeds."""
    s=str(loc or "").lower()
    if re.search(r"\bhybrid\b|on[- ]?site|in[- ]office",s):return False
    isremote=remote or bool(re.search(r"\bremote\b|work from home",s))
    us=bool(re.search(r"\bunited states\b|\bu\.?s\.?a?\.?\b|\bworldwide\b|\bglobal\b",s))
    return isremote and us

def jobicy(s):
    cursor=None;seen=set()
    for page in range(s["max_pages"]):
        params={"count":100,"geo":"usa","order":"newest"}
        if cursor:params["cursor"]=cursor
        data=C.request_json("https://jobicy.com/api/jobs?"+urllib.parse.urlencode(params))
        if data.get("success") is False:raise ValueError("Jobicy rejected the request.")
        rows=[]
        for j in data.get("jobs",[]):
            if not isinstance(j,dict) or j.get("id") is None:continue
            loc=C.clean_html(j.get("jobGeo") or "US eligible (provider-filtered)")
            if re.search(r"\bhybrid\b|on[- ]site",loc,re.I):continue
            mn=num(j.get("annualSalaryMin")) if j.get("salaryCurrency")=="USD" else None
            mx=num(j.get("annualSalaryMax")) if j.get("salaryCurrency")=="USD" else None
            rows.append(dict(source="Jobicy",source_id=j["id"],title=C.clean_html(j.get("jobTitle")),company=C.clean_html(j.get("companyName")),location=loc,description=C.clean_html(j.get("jobDescription") or j.get("jobExcerpt")),url=j.get("url"),apply_url=j.get("url"),employment=employment(j.get("jobType")),salary=(f"${mn:,.0f}"+(f"–${mx:,.0f}" if mx and mx!=mn else "")+"/yr") if mn else "",salary_min=mn,salary_max=mx,posted=j.get("pubDate")))
        yield rows
        cursor=data.get("nextCursor")
        if not cursor or data.get("hasMore") is False or cursor in seen:break
        seen.add(cursor)

def jsearch(s):
    key=C.config().get("JSEARCH_API_KEY")
    if not key:raise ValueError("JSEARCH_API_KEY is not configured.")
    for q in C.split_terms(s["jsearch_queries"],8):
        cursor=None;seen=set()
        for _ in range(s["max_pages"]):
            params={"query":q+" remote jobs in United States","country":"us","work_from_home":"true","num_pages":1,"date_posted":"week"}
            if cursor:params["cursor"]=cursor
            data=C.request_json("https://api.openwebninja.com/jsearch/search-v2?"+urllib.parse.urlencode(params),{"x-api-key":key})
            raw=data.get("data",[])
            rows=[]
            for j in raw.get("jobs",[]) if isinstance(raw,dict) else raw:
                if j.get("job_is_remote") is not True or str(j.get("job_country","")).lower() not in ("us","usa","united states"):continue
                direct=next((C.safe_url(x.get("apply_link")) for x in j.get("apply_options",[]) or [] if isinstance(x,dict) and x.get("is_direct") and C.safe_url(x.get("apply_link"))), "")
                apply=direct or C.safe_url(j.get("job_apply_link"))
                if not j.get("job_id") or not apply:continue
                mn=num(j.get("job_min_salary")) if str(j.get("job_salary_period")).upper() in ("YEAR","YEARLY","ANNUAL") else None
                mx=num(j.get("job_max_salary")) if mn else None
                rows.append(dict(source="JSearch",source_id=j["job_id"],title=C.clean_html(j.get("job_title")),company=C.clean_html(j.get("employer_name")),location="Remote · US (verify state eligibility)",description=C.clean_html(j.get("job_description")),url=apply,apply_url=apply,employment=employment(j.get("job_employment_type")),salary=f"${mn:,.0f}"+(f"–${mx:,.0f}" if mx else "")+"/yr" if mn else "",salary_min=mn,salary_max=mx,posted=j.get("job_posted_at_datetime_utc")))
            yield rows
            cursor=raw.get("cursor") if isinstance(raw,dict) else None
            if not cursor or cursor in seen:break
            seen.add(cursor)

def board_rows(b):
    kind=b["type"];slug=b["slug"];company=b["company"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",slug):raise ValueError("Invalid company board identifier.")
    if kind=="greenhouse":
        data=C.request_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
        for j in data.get("jobs",[]):
            loc=(j.get("location") or {}).get("name","")
            if not eligible_location(loc):continue
            yield dict(source="Greenhouse:"+slug,source_id=j["id"],title=j["title"],company=company,location=loc,description=C.clean_html(j.get("content")),url=j.get("absolute_url"),apply_url=j.get("absolute_url"),posted="") # updated_at is not posted
    elif kind=="lever":
        data=C.request_json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
        for j in data:
            cat=j.get("categories") or {};loc=", ".join([str(cat.get("location") or ""),*(cat.get("allLocations") or [])])
            if not eligible_location(loc,j.get("workplaceType")=="remote"):continue
            desc="\n".join([C.clean_html(j.get("descriptionPlain") or j.get("description")),*(str(x.get("text") or "")+"\n"+C.clean_html(x.get("content")) for x in j.get("lists",[]) or []),C.clean_html(j.get("additionalPlain") or j.get("additional"))])
            yield dict(source="Lever:"+slug,source_id=j["id"],title=j["text"],company=company,location=loc,description=desc,url=j.get("hostedUrl"),apply_url=j.get("applyUrl"),employment=employment(cat.get("commitment")),posted="")
    else:raise ValueError("Unknown board type.")

def validate(s):
    out={**db.DEFAULT_SETTINGS,**s}
    out["interval_hours"]=max(6,min(168,int(out["interval_hours"])))
    out["max_pages"]=max(1,min(5,int(out["max_pages"])))
    for k in ("jobicy","jsearch","auto_collect"):out[k]=out[k] is True
    out["jsearch_queries"]=str(out["jsearch_queries"])[:1000]
    if not isinstance(out["boards"],list) or len(out["boards"])>25:raise ValueError("Enter up to 25 approved company boards.")
    for b in out["boards"]:
        if not isinstance(b,dict) or b.get("type") not in ("greenhouse","lever") or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",str(b.get("slug",""))) or not str(b.get("company","")).strip() or b.get("permitted") is not True:raise ValueError("Each company board requires type, identifier, company and permission confirmation.")
    if out["provider"] not in ("ollama","groq","gemini","openrouter","openai"):raise ValueError("Unknown AI provider.")
    out["model"]=str(out["model"]).strip()[:150]
    return out

def _run(s):
    results=[];started=C.now()
    with STATE_LOCK:STATE.update(running=True,message="Collecting job listings…")
    try:
        sources=[]
        if s["jobicy"]:sources.append(("Jobicy",lambda:jobicy(s)))
        if s["jsearch"]:sources.append(("JSearch",lambda:jsearch(s)))
        for b in s["boards"]:sources.append((b["type"]+":"+b["slug"],lambda b=b:[list(board_rows(b))]))
        for name,gen in sources:
            result={"source":name,"added":0,"updated":0,"pages":0}
            try:
                for rows in gen():
                    counts=db.store_jobs(rows);result["pages"]+=1
                    result["added"]+=counts["added"];result["updated"]+=counts["updated"]
                result["status"]="ok"
            except Exception as e:
                result.update(status="error",error=str(e)[:300] if isinstance(e,ValueError) else "Unexpected source response. Check provider documentation.")
            results.append(result)
        end=C.now()
        summary={"started":started,"ended":end,"sources":results,"added":sum(x["added"] for x in results),"updated":sum(x["updated"] for x in results)}
        with db.connect() as c:c.execute("INSERT INTO collection_runs(started,ended,result) VALUES(?,?,?)",(started,end,json.dumps(summary)))
        with STATE_LOCK:STATE.update(last=summary,message=f"Collection finished: {summary['added']} new jobs.")
    finally:
        with STATE_LOCK:STATE["running"]=False
        LOCK.release()

def status():
    with STATE_LOCK:state=dict(STATE)
    with db.connect() as c:
        r=c.execute("SELECT result,ended FROM collection_runs ORDER BY id DESC LIMIT 1").fetchone()
        state["total"]=c.execute("SELECT COUNT(*) FROM jobs WHERE active=1").fetchone()[0]
    if not state["last"] and r:state["last"]=json.loads(r["result"])
    return state

def start(manual=True):
    if not LOCK.acquire(False):return status()
    try:
        s=validate(db.settings())
        if not s["jobicy"] and not s["jsearch"] and not s["boards"]:raise ValueError("Enable at least one job source.")
        last=status()["last"]
        if last:
            stamp=C.timestamp(last["ended"])
            elapsed=(C.dt.datetime.now(C.dt.timezone.utc)-stamp).total_seconds() if stamp else 1e9
            # Prevent repeated manual provider calls and accidental rapid polling.
            if elapsed<(1800 if manual else s["interval_hours"]*3600):
                if manual:raise ValueError("A collection ran recently. Wait 30 minutes before refreshing provider feeds. Local searching is always available.")
                LOCK.release();return status()
        with STATE_LOCK:STATE.update(running=True,message="Starting collection…")
        threading.Thread(target=_run,args=(s,),daemon=True).start()
        return status()
    except Exception:
        LOCK.release();raise

def scheduler():
    while True:
        try:
            if db.settings()["auto_collect"]:start(False)
        except Exception:pass
        time.sleep(60)
