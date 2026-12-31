import unittest,tempfile,os,io,zipfile,json,threading,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
from workbench import common as C,db,collector,matching,ai,documents,tracker
import app

class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.dir=Path(self.tmp.name);self.p1=patch.object(C,"DATA",self.dir);self.p2=patch.object(db,"DB",self.dir/"test.sqlite3");self.p1.start();self.p2.start();db.init();app.SESSIONS.clear()
        self.p=db.save_profile({"name":"Test applicant","first_name":"Taylor","last_name":"Example","email":"taylor@example.test","target_titles":"Backend Engineer","skills":"Python, AWS, Java","resume":"Taylor Example\n## EXPERIENCE\nPython engineer working on AWS APIs."},1)
    def tearDown(self):
        self.p2.stop();self.p1.stop();self.tmp.cleanup()
    def job(self,n=1,**kwargs):
        j={"source":"Test","source_id":str(n),"title":"Backend Engineer","company":"Sample Corp","location":"Remote, US","description":"Develop Python APIs on AWS. JavaScript optional.","url":f"https://example.test/job/{n}","employment":"Full-time","salary_min":120000,"posted":C.now(),**kwargs}
        return j
    def seed(self,n=1,**k):
        db.store_jobs([self.job(n,**k)])
        with db.connect() as c:return dict(c.execute("SELECT * FROM jobs WHERE source_id=?",(str(n),)).fetchone())
    def test_persistent_dedup(self):
        self.seed();db.store_jobs([self.job(2,source="Other",url="https://example.test/job/1?utm_source=email")])
        with db.connect() as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],1)
    def test_remote_board_filter(self):
        self.assertTrue(collector.eligible_location("US Remote"));self.assertTrue(collector.eligible_location("United States",True));self.assertFalse(collector.eligible_location("Remote Canada"));self.assertFalse(collector.eligible_location("United States hybrid",True))
    def test_jobicy_pagination(self):
        page={"jobs":[{"id":1,"jobTitle":"Backend Engineer","companyName":"Sample","jobGeo":"USA","jobDescription":"Python","url":"https://example.test/1"}],"nextCursor":"abc","hasMore":True}
        page2={"jobs":[{**page["jobs"][0],"id":2,"url":"https://example.test/2"}],"hasMore":False}
        with patch.object(C,"request_json",side_effect=[page,page2]) as m:
            rows=list(collector.jobicy({"max_pages":3}));self.assertEqual(len(rows),2);self.assertIn("cursor=abc",m.call_args_list[1].args[0])
    def test_jsearch_filter(self):
        good={"job_is_remote":True,"job_country":"US","job_id":"x","job_title":"Engineer","employer_name":"Sample","job_apply_link":"https://example.test/x"}
        with patch.object(C,"config",return_value={"JSEARCH_API_KEY":"test"}),patch.object(C,"request_json",return_value={"data":{"jobs":[good,{**good,"job_id":"y","job_country":"CA"},{**good,"job_id":"z","job_is_remote":False}]}}):
            rows=list(collector.jsearch({"max_pages":1,"jsearch_queries":"Engineer"}));self.assertEqual(len(rows[0]),1)
    def test_local_match_no_api(self):
        j=self.seed();r=matching.search(1,{"required":"Python","excluded":"Java","min_salary":110000})
        self.assertEqual(r[0]["id"],j["id"]);self.assertIn("Python",r[0]["matched_skills"]);self.assertNotIn("Java",r[0]["matched_skills"]);self.assertGreater(r[0]["score"],0)
    def test_snapshot_scroll_and_profile_binding(self):
        db.store_jobs([self.job(i) for i in range(30)])
        s=app.begin_search(1,{"new_only":True});self.assertEqual(len(s["jobs"]),25)
        p2=db.save_profile({"name":"Another applicant","first_name":"A","last_name":"B"})
        with self.assertRaises(ValueError):app.verify_binding(p2["id"],s["jobs"][0]["id"],s["search_id"])
        page=app.page(s["search_id"],25);self.assertEqual(len(page["jobs"]),5);self.assertEqual(len({x["id"] for x in s["jobs"]+page["jobs"]}),30)
        self.assertEqual(app.begin_search(1,{"new_only":True})["total"],0)
        self.assertEqual(app.begin_search(p2["id"],{"new_only":True})["total"],30)
    def test_apply_no_false_submission(self):
        j=self.seed();s=app.begin_search(1,{})
        a=app.prepare(1,{"job_id":j["id"],"search_id":s["search_id"]});self.assertEqual(a["profile"]["profile"]["first_name"],"Taylor")
        record=db.applications(1)[0];self.assertEqual(record["status"],"Drafting");self.assertIsNone(record["submitted"])
        with self.assertRaises(ValueError):db.update_application(1,record["id"],"Received",confirmed=True)
        db.update_application(1,record["id"],"Submitted",confirmed=True);self.assertTrue(db.applications(1)[0]["submitted"])
    def test_draft_isolation_and_export(self):
        j=self.seed();d=db.save_draft(1,{"title":"resume","body":"Taylor Example\n## SKILLS\n- Python","job_id":j["id"],"template":"modern"})
        other=db.save_profile({"name":"Other"})
        with self.assertRaises(ValueError):db.draft(d["id"],other["id"])
        raw=documents.make_docx(d["body"],"modern");text=documents.read_resume("resume.docx",raw);self.assertIn("Python",text)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:self.assertIsNone(z.testzip())
    def test_cloud_consent_and_local_ai(self):
        with patch.object(C,"request_json",return_value={"message":{"content":"Edited summary"}}) as mock:
            self.assertEqual(ai.generate("ollama","local","Draft",{}),"Edited summary");self.assertIn("127.0.0.1",mock.call_args.args[0])
        with self.assertRaises(ValueError):ai.generate("groq","test","Draft",{},False)
        with patch.object(C,"config",return_value={"GROQ_API_KEY":"key"}),patch.object(C,"request_json",return_value={"choices":[{"message":{"content":"Draft"}}]}):
            self.assertEqual(ai.generate("groq","model","Draft",{},True),"Draft")
    def test_email_evidence_review(self):
        j=self.seed();a=db.create_application(1,j["id"]);db.update_application(1,a["id"],"Submitted",confirmed=True)
        ev=tracker.suggest(1,{"sender":"recruiting@example.test","subject":"Sample Corp Backend Engineer","body":"Thank you for applying. We invite you to an interview."})
        self.assertEqual(ev["application_id"],a["id"]);self.assertEqual(ev["suggested"],"Interview");self.assertEqual(db.application(a["id"],1)["status"],"Submitted")
        tracker.confirm(1,ev["id"],a["id"],"Interview",True);self.assertEqual(db.application(a["id"],1)["status"],"Interview");self.assertEqual(tracker.pending(1),[])
    def test_ambiguous_email(self):
        for i in [1,2]:
            j=self.seed(i,title=f"Engineer {i}");a=db.create_application(1,j["id"]);db.update_application(1,a["id"],"Submitted",confirmed=True)
        e=tracker.suggest(1,{"subject":"Sample Corp","body":"Thank you for applying"});self.assertIsNone(e["application_id"])
    def test_eml_parse_and_sensitive_answers(self):
        msg=tracker.parse_eml(b"From: recruiter@example.test\r\nSubject: Application received\r\nContent-Type: text/plain\r\n\r\nThank you for applying.")
        self.assertEqual(tracker.classify(msg["body"]),"Received")
        with self.assertRaises(ValueError):db.save_answer(1,"Are you legally authorized?","Yes")
    def test_http_api_auth(self):
        server=app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler);port=server.server_port
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        try:
            with patch.object(C,"PORT",port):
                base=f"http://127.0.0.1:{port}/"
                with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(base+"api/bootstrap")
                self.assertEqual(e.exception.code,403)
                req=urllib.request.Request(base+"api/bootstrap",headers={"X-Workspace-Token":app.TOKEN})
                self.assertEqual(json.load(urllib.request.urlopen(req))["profiles"][0]["name"],"Test applicant")
        finally:server.shutdown();server.server_close()

if __name__=="__main__":unittest.main()
