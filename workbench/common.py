"""Bounded, local-first primitives shared across modules."""
import datetime as dt
import html
import json
import os
import re
import urllib.request
import urllib.parse
import urllib.error
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=Path(os.environ.get("RCW_DATA_DIR", ROOT/"data"))
PORT=int(os.environ.get("RCW_PORT","8765"))

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

def timestamp(s):
    try:
        t=dt.datetime.fromisoformat(str(s).replace("Z","+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except (TypeError,ValueError): return None

def config():
    values={}
    f=ROOT/".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k,v=line.split("=",1)
                values[k.strip()]=v.strip().strip('"').strip("'")
    return {**values,**os.environ}

def safe_url(s):
    s=str(s or "").strip()
    try:
        u=urllib.parse.urlsplit(s)
        return s if u.scheme in ("http","https") and u.hostname and not u.username and not u.password and not any(ord(c)<32 for c in s) else ""
    except ValueError: return ""

def canonical_url(s):
    u=urllib.parse.urlsplit(s)
    query=urllib.parse.parse_qsl(u.query,keep_blank_values=True)
    query=[(k,v) for k,v in query if not k.lower().startswith("utm_") and k.lower() not in ("source","ref","gh_src","lever-source")]
    return urllib.parse.urlunsplit((u.scheme.lower(),u.netloc.lower(),u.path.rstrip("/"),urllib.parse.urlencode(sorted(query)),""))

def clean_html(v):
    s=html.unescape(str(v or ""))
    s=re.sub(r"<(?:script|style)\b[^>]*>.*?</(?:script|style)>","",s,flags=re.I|re.S)
    s=re.sub(r"<li\b[^>]*>","\n- ",s,flags=re.I)
    s=re.sub(r"<(?:br\s*/?|/p|/div|/li|/h[1-6])\s*>","\n",s,flags=re.I)
    s=re.sub(r"<[^>]+>","",s)
    return "\n".join(x.strip() for x in s.splitlines() if x.strip())[:100000]

def split_terms(s,limit=50):
    return list(dict.fromkeys(x.strip()[:120] for x in re.split(r"[,;\n]+",str(s or "")) if x.strip()))[:limit]

def phrase(term,text):
    return bool(re.search(r"(?<![\w])"+re.escape(str(term).lower())+r"(?![\w])",str(text).lower()))

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def request_json(url, headers=None, payload=None, timeout=45):
    req=urllib.request.Request(url,headers={"Accept":"application/json","User-Agent":"RemoteCareerWorkbench/1.0 (personal use)","Content-Type":"application/json",**(headers or {})},data=json.dumps(payload).encode() if payload is not None else None)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=timeout) as resp:
            raw=resp.read(16_000_001)
            if len(raw)>16_000_000: raise ValueError("Source response too large.")
            return json.loads(raw)
    except urllib.error.HTTPError as e:
        # Avoid logging credentials/remote response bodies.
        raise ValueError(f"Provider returned HTTP {e.code}. Check credentials, model, quota, or source settings.") from None
    except (urllib.error.URLError,TimeoutError) as e:
        raise ValueError("Provider connection failed. Check your network or local model server.") from None

# These screening topics require individual review, not inferred responses.
SENSITIVE=re.compile(r"autho[rz]i[sz]|sponsor|citizen|immigration|\bvisa\b|social security|\bssn\b|birth|disabil|veteran|gender|\brace\b|ethnic|religion|salary|compensation|pay expectation|criminal|background check|legal|attest|certify|signature|relocat|availability|start date|password|security|consent|agreement|verification|bank|credit card|passport|nationality|pronoun",re.I)
