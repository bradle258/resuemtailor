"""Local evidence classification and applicant-confirmed status changes."""
import email,email.policy,hashlib,imaplib,re
from . import common as C,db

def classify(text):
    s=text.lower()
    if re.search(r"\b(not selected|not moving forward|not be moving forward|unable to move forward|other candidates|unfortunately.{0,100}(application|position)|declined your application)\b",s):return "Rejected"
    if re.search(r"\b(offer of employment|pleased to offer you|formal job offer)\b",s):return "Offer"
    if re.search(r"\b(schedule (an|your) interview|invite you to (an|a) interview|interview invitation|interview availability|interview has been scheduled)\b",s):return "Interview"
    if re.search(r"\b(coding assessment|technical assessment|complete (the|an|your) assessment|assessment invitation|coding challenge)\b",s):return "Assessment"
    if re.search(r"\b(under review|reviewing your application|application is being reviewed)\b",s):return "Under review"
    if re.search(r"\b(thank you for applying|thanks for applying|received your application|application received|application has been received)\b",s):return "Received"
    return ""

def relevant(pid,subject,body,sender):
    text=(subject+" "+body+" "+sender).lower()
    candidates=[]
    for a in db.applications(pid):
        if not a["submitted"]:continue
        title=a["title"].lower()
        company=re.sub(r"\b(inc\.?|llc|ltd\.?|corporation|corp\.?)\b","",a["company"].lower()).strip(" ,.")
        company_in=len(company)>=3 and C.phrase(company,text)
        if not company_in:continue
        title_in=len(title)>=5 and title in text
        if title_in:candidates.append((2,a["id"]))
        else:candidates.append((1,a["id"]))
    if not candidates:return None
    best=max(t[0] for t in candidates)
    ids=[aid for v,aid in candidates if v==best]
    return ids[0] if len(ids)==1 else None

def parse_eml(raw):
    if len(raw)>2_000_000:raise ValueError("Email exceeds 2 MB.")
    msg=email.message_from_bytes(raw,policy=email.policy.default)
    part=msg.get_body(preferencelist=("plain","html"))
    if part:
        try:text=part.get_content()
        except Exception:text=""
        if part.get_content_type()=="text/html":text=C.clean_html(text)
    else:text=""
    return {"sender":str(msg.get("From",""))[:500],"subject":str(msg.get("Subject",""))[:500],"body":str(text)[:16000]}

def suggest(pid,b,aid=None):
    db.profile(pid)
    subject=str(b.get("subject") or "")[:500];sender=str(b.get("sender") or "")[:500];body=str(b.get("body") or "")[:16000]
    if not (subject or body):raise ValueError("Paste the employer message or import an email.")
    if aid:
        a=db.application(aid,pid)
        if not a["submitted"]:raise ValueError("Confirm actual submission before recording employer responses.")
    else:aid=relevant(pid,subject,body,sender)
    status=classify(subject+" "+body)
    digest=hashlib.sha256((sender+"\n"+subject+"\n"+body).encode()).hexdigest()
    with db.connect() as c:
        c.execute("INSERT OR IGNORE INTO evidence(profile_id,application_id,digest,sender,subject,body,suggested,created) VALUES(?,?,?,?,?,?,?,?)",(pid,aid,digest,sender,subject,body,status,C.now()))
        return dict(c.execute("SELECT * FROM evidence WHERE profile_id=? AND digest=?",(pid,digest)).fetchone())

def pending(pid):
    db.profile(pid)
    with db.connect() as c:return [dict(r) for r in c.execute("SELECT e.*, j.title,j.company FROM evidence e LEFT JOIN applications a ON a.id=e.application_id LEFT JOIN jobs j ON j.id=a.job_id WHERE e.profile_id=? AND e.decision='pending' ORDER BY e.id DESC LIMIT 100",(pid,))]

def confirm(pid,eid,aid,status,confirmed=False):
    if not confirmed:raise ValueError("Review the employer message and confirm its actual result.")
    with db.connect() as c:r=c.execute("SELECT * FROM evidence WHERE id=? AND profile_id=? AND decision='pending'",(eid,pid)).fetchone()
    if not r:raise ValueError("Message already reviewed or not found.")
    if status not in ("Received","Under review","Assessment","Interview","Offer","Rejected"):raise ValueError("Choose an employer response status.")
    db.update_application(pid,aid,status,"Reviewed employer message: "+r["subject"],True)
    with db.connect() as c:c.execute("UPDATE evidence SET decision='accepted',application_id=? WHERE id=? AND profile_id=?",(aid,eid,pid))

def dismiss(pid,eid):
    with db.connect() as c:c.execute("UPDATE evidence SET decision='dismissed' WHERE id=? AND profile_id=? AND decision='pending'",(eid,pid))

def scan_imap(pid):
    """Explicit bounded read-only scan of an authorized account. No mail sent or flagged."""
    p=db.profile(pid);cfg=C.config();host=cfg.get("IMAP_HOST");account=cfg.get("IMAP_EMAIL");password=cfg.get("IMAP_APP_PASSWORD")
    if not (host and account and password):raise ValueError("Set IMAP_HOST, IMAP_EMAIL and IMAP_APP_PASSWORD in .env, or import an .eml file.")
    if p["email"].strip().lower()!=account.strip().lower():raise ValueError("Selected profile email must match the configured mailbox.")
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}",host):raise ValueError("Invalid IMAP host.")
    apps=[a for a in db.applications(pid) if a["submitted"]]
    if not apps:return {"scanned":0,"suggested":0}
    scanned=created=0
    try:
        with imaplib.IMAP4_SSL(host,993,timeout=20) as m:
            m.login(account,password)
            typ,_=m.select("INBOX",readonly=True)
            if typ!="OK":raise ValueError("Cannot access mailbox.")
            date=(C.dt.datetime.now(C.dt.timezone.utc)-C.dt.timedelta(days=30)).strftime("%d-%b-%Y")
            typ,data=m.uid("search",None,"SINCE",date)
            if typ!="OK":raise ValueError("Cannot search mailbox.")
            for uid in (data[0] or b"").split()[-40:]:
                typ,h=m.uid("fetch",uid,"(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)] RFC822.SIZE)")
                if typ!="OK":continue
                tup=next((x for x in h if isinstance(x,tuple)),None)
                if not tup:continue
                size=re.search(rb"RFC822.SIZE\s+(\d+)",tup[0])
                if size and int(size.group(1))>250000:continue
                hdr=parse_eml(tup[1]);scanned+=1
                # Fetch content only for messages that mention an applied company/title.
                if not relevant(pid,hdr["subject"],"",hdr["sender"]):continue
                typ,v=m.uid("fetch",uid,"(BODY.PEEK[]<0.250000>)")
                tup=next((x for x in v if isinstance(x,tuple)),None) if typ=="OK" else None
                if not tup:continue
                msg=parse_eml(tup[1])
                if not classify(msg["subject"]+" "+msg["body"]):continue
                suggest(pid,msg);created+=1
    except (imaplib.IMAP4.error,OSError):raise ValueError("IMAP connection or authentication failed. Check your mailbox settings and app password.") from None
    return {"scanned":scanned,"suggested":created}
