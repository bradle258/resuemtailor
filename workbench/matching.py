"""Explainable local keyword and concept matching; no paid AI calls."""
import re,math
from . import common as C,db

GROUPS=[
    ("software engineer","software developer","application developer","software development","full stack engineer","fullstack developer"),
    ("backend","back end","server side","api developer","backend engineer"),
    ("frontend","front end","web developer","ui engineer"),
    ("machine learning","ml engineer","artificial intelligence","ai engineer","deep learning","llm engineer"),
    ("quality assurance","qa engineer","test automation","sdet","software testing"),
    ("devops","site reliability","sre","platform engineer","infrastructure engineer"),
    ("data engineer","data pipeline","etl","data engineering"),
    ("cybersecurity","security engineer","application security","appsec"),
    ("c#","c sharp","csharp"),(".net","dotnet","asp.net"),("javascript","js"),("typescript","ts"),
    ("amazon web services","aws"),("google cloud","gcp"),("microsoft azure","azure"),("kubernetes","k8s"),
    ("postgresql","postgres"),("continuous integration","ci/cd","continuous delivery"),
    ("large language model","large language models","llm","llms"),("retrieval augmented generation","rag")
]
STOP=set("the a an and or to for of in at on by with is are our your you will be as from this that have experience work years team role job company remote united states skills knowledge ability using based including strong excellent preferred required must working".split())
def norm(s):return re.sub(r"[^a-z0-9+#.]+"," ",str(s).lower()).strip()
def tokens(s):return {x for x in norm(s).split() if len(x)>2 and x not in STOP}
def concepts(s):return {g[0] for g in GROUPS if any(C.phrase(x,s) for x in g)}
def match_term(term,text):
    if C.phrase(term,text):return True
    return any(norm(term) in {norm(x) for x in g} and any(C.phrase(x,text) for x in g) for g in GROUPS)

def score(job,p):
    desc=job["title"]+"\n"+job["description"]
    titles=C.split_terms(p.get("target_titles") or p.get("current_title"),20)
    skills=C.split_terms(p.get("skills"),50)
    matched=[s for s in skills if match_term(s,desc)]
    tw=tokens(job["title"]);best=0
    for t in titles:
        tt=tokens(t);overlap=len(tt&tw)/max(1,len(tt))
        if match_term(t,job["title"]):overlap=1
        elif concepts(t)&concepts(job["title"]):overlap=max(overlap,.65)
        best=max(best,overlap)
    cv=tokens(p.get("resume","")+" "+p.get("notes",""));jd=tokens(desc)
    concept_fit=concepts(p.get("resume","")+" "+p.get("skills",""))&concepts(desc)
    content=min(1,len(cv&jd)/max(12,min(len(jd),55))) if cv else 0
    weights=[]
    if titles:weights.append((.4,best))
    if skills:weights.append((.45,len(matched)/len(skills)))
    if cv:weights.append((.15,content))
    n=round(100*sum(w*v for w,v in weights)/sum(w for w,_ in weights)) if weights else None
    return {"score":n,"matched_skills":matched,"unmatched_skills":[s for s in skills if s not in matched],"title_match":round(best*100),"related_concepts":sorted(concept_fit)}

def search(pid,f):
    p=db.profile(pid)
    q=C.split_terms(f.get("query",""),20)
    required=C.split_terms(f.get("required",""),20)
    excluded=C.split_terms(f.get("excluded",""),20)
    company=str(f.get("company") or "").strip()
    age=int(f.get("age") or 0);min_salary=float(f.get("min_salary") or 0)
    if age<0 or age>365 or min_salary<0:raise ValueError("Invalid filter.")
    offset=max(0,int(f.get("offset") or 0));limit=min(100,max(1,int(f.get("limit") or 25)))
    with db.connect() as c:rows=[dict(r) for r in c.execute("""SELECT j.*, a.status AS application_status, CASE WHEN s.job_id IS NULL THEN 0 ELSE 1 END AS previously_seen
        FROM jobs j LEFT JOIN applications a ON a.job_id=j.id AND a.profile_id=? LEFT JOIN seen s ON s.job_id=j.id AND s.profile_id=? WHERE j.active=1""",(pid,pid))]
    matches=[]
    for j in rows:
        text=" ".join([j["title"],j["description"],j["company"]])
        if q and not any(match_term(t,text) for t in q):continue
        if any(not match_term(t,text) for t in required):continue
        if any(match_term(t,text) for t in excluded):continue
        if company and company.lower() not in j["company"].lower():continue
        if f.get("source") and not j["source"].lower().startswith(str(f["source"]).lower()):continue
        if f.get("employment") and f["employment"].lower() not in j["employment"].lower():continue
        if f.get("new_only") and j["previously_seen"]:continue
        if f.get("hide_applied") and j["application_status"] not in (None,"Saved","Drafting"):continue
        if min_salary and (j["salary_min"] is None or j["salary_min"]<min_salary):continue
        if age:
            posted=C.timestamp(j["posted"])
            if not posted or posted<C.dt.datetime.now(C.dt.timezone.utc)-C.dt.timedelta(days=age):continue
        result=score(j,p)
        matches.append({**j,**result,"profile_id":pid})
    if f.get("sort")=="newest":matches.sort(key=lambda j:(j["posted"] or j["first_seen"],j["id"]),reverse=True)
    else:matches.sort(key=lambda j:(j["score"] if j["score"] is not None else -1,j["posted"] or j["first_seen"],j["id"]),reverse=True)
    return matches

def mark_seen(pid,ids):
    db.profile(pid)
    with db.connect() as c:c.executemany("INSERT OR IGNORE INTO seen(profile_id,job_id,seen_at) VALUES(?,?,?)",[(pid,int(i),C.now()) for i in ids])
