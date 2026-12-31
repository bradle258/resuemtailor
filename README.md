# Remote Career Workbench 1.0 — first integrated local build

A new local application for truthful, applicant-reviewed US-remote job search. It is not a Jobright clone and does not use Jobright's private database. Its architecture separates collecting listings, querying local data, drafting resume versions, preparing forms, and recording employer responses. No application is auto-submitted.

## 1. Windows quick start

1. Extract this ZIP into a new directory, not over the previous Remote Role Studio project.
2. Install Python 3.10+ if needed. Ensure Python or the Windows py launcher is available.
3. Stop the previous project's server (Ctrl+C). Both use port 8765 by default.
4. Run **start-windows.bat**. Keep its console open.
5. Open http://127.0.0.1:8765 in Chrome.
6. Open Candidate profiles, fill your actual applicant details, paste or import the master resume, add truthful skills / target titles, then click Save profile.
7. In Discover jobs click **Collect new jobs**. The free Jobicy source is enabled by default, no API key needed. Wait for the collection report (it updates every five seconds).
8. Click **Search jobs**, select the profile, choose filters, and search. Blank discovery keywords browse all and rank by profile fit. Scroll to fetch 25 more local results at a time, or click Load more.
9. To enable recurring collection, turn on the option in Settings & sources. The server must remain running; no Windows service or background process survives shutdown. Initially off. Default interval eight hours; minimum six hours. A manual collection has a 30-minute cooldown. You can search locally as often as you want.

For text PDF import, run install-pdf-support.bat once. TXT and DOCX work without extra libraries. Scanned/image-only PDFs need OCR separately. The local database starts empty; no invented job postings are shipped.

## 2. Migrate previous data (optional)

Back up the entire old project. In the new project directory:

    py -3 migrate_v02.py "C:\path\to\old\data\workspace.sqlite3"

Or use python instead of py -3. The script reads the older v0.2 SQLite source without modifying it. It imports profiles, permitted saved professional answers, catalog jobs, resume drafts and Saved/Applied records. Old Applied records are imported as Saved with a note to confirm submission; the old project did not preserve a reliable submission timestamp. It does not import old API search sessions or extension/browser state. The default empty profile stays available. Do not copy the old database over the new database. Copy any needed keys to a separate .env file. Migration is a one-time script; keep backups, and use a fresh new workspace if retrying a failed interrupted import.

## 3. Job collection and discovery

- Jobicy: public US remote feed, recent seven-day publication window, provider cursor pagination. The public feed's URL may lead to Jobicy rather than a direct ATS. This is a personal local tool; respect provider rules, source attribution, usage and frequency limits. Docs: https://jobicy.com/jobs-rss-feed
- JSearch: optional, configure JSEARCH_API_KEY in .env. Turn it on only if you accept the provider's usage charges. Search seeds are separate from local filters. Each query uses up to the chosen number of provider pages. Docs: https://www.openwebninja.com/api/jsearch
- Greenhouse and Lever: add specific permitted company board identifiers in Settings, along with the company name. Only jobs whose published location explicitly indicates US/worldwide remote eligibility are imported. A company board that says only "Remote" is conservatively skipped. Board update dates are not publication dates. Docs: https://developers.greenhouse.io/job-board.html and https://github.com/lever/postings-api
- Add job by URL: manually paste the employer URL, title, company and description, confirming US remote eligibility. The extension can copy visible job text from a user-opened page. This build does not scrape arbitrary URLs, restricted job boards or private APIs.
- Collection is independent of the profile and of scrolling. SQLite deduplicates by provider identity and canonical link. Distinct links for the same vacancy may not deduplicate. Current collection uses a page cap (default 3, maximum 5) per query/source, not exhaustive coverage. Listings can be stale; a job disappearing from a recent feed does not prove it closed. Full expiry monitoring is not implemented.
- Discovery sessions snapshot results for stable scrolling. Searches are tied to the selected applicant profile; "new only" filters results previously displayed to that profile. A search doesn't automatically create job applications. Match estimates use local title, keyword, skill, concept/synonym and resume overlap; not embedding-model semantic search, not ATS or hiring probabilities. Unknown salaries/dates are excluded only when relevant filters are active.
- US eligibility may vary by state and employer. Check source restrictions and employer requirements before proceeding.

## 4. Resume Studio

Open a result and click Tailor. The profile and job stay linked. Alternatively paste a job description directly in Resume Studio. Copy the master resume if you want to start manually. Edit the plain-text document using ## headings and - bullets. Choose Classic, Modern or Compact document styles. Preview, save independent versions, export a real DOCX, or use Print / PDF and select Save as PDF in Chrome. This is not a WYSIWYG Word editor; imported documents are extracted as text, not original layout. For section generation, select text in the editor, choose "Selected text" or a section, and generate a suggestion independently. Accept with Replace selection, Append suggestion, or Replace all. The draft is never replaced automatically. For a cloud model, confirm sending the selected professional content. Review every fact before using it. Click Apply with version to link a saved version to the application; upload that DOCX separately on the employer's form.

Optional AI setup:
- **Ollama (default):** install from https://ollama.com/; use a downloaded local model, e.g. run `ollama pull qwen2.5:7b`, ensure local server is running, select Ollama and model qwen2.5:7b. Hardware determines performance. Choose an installed model that fits your computer.
- **Groq:** create a provider API key, set GROQ_API_KEY in .env, enter a model ID available to your account. Docs: https://console.groq.com/docs/openai
- **Gemini:** GEMINI_API_KEY and a compatible available model ID. Docs: https://ai.google.dev/gemini-api/docs/openai
- **OpenRouter:** OPENROUTER_API_KEY, e.g. openrouter/free (availability and rate limits vary). No automatic paid fallback is configured.
- **OpenAI:** OPENAI_API_KEY and a supported Responses API model ID.

Copy .env.example to .env and uncomment only the keys you use. Don't publish it. Restart server after changes if needed. Settings stores provider and model, not secrets. Cloud usage may be paid and is subject to provider terms and data policies. Some free tiers may use submitted content for improvements. Local model inference has no per-call cloud fee, although hardware/power are needed. No paid provider calls were performed during development.

## 5. Chrome extension

Remove or disable the previous Remote Role Studio extension first. In Chrome, open chrome://extensions, enable Developer mode, click Load unpacked, select this project's extension folder. Pin it. Reload the local dashboard. The handoff works on default localhost port 8765 only; on a custom port use the manual JSON export/import option.

- Apply opens the linked job/application with the original selected profile. The extension binds a minimal profile and approved answer snapshot to that particular tab. If the tab redirects to a different hostname, verify the destination. If the handoff fails, open the listing and import exported profile JSON. Delete exported profile files when no longer needed.
- Open the extension and Scan current form. Known contact fields, exact and similar saved professional questions are proposed. Unmatched supported fields appear for manual editing. Confirm the intended applicant, select fields, and click Fill selected fields. Existing completed inputs are not overwritten. No auto-submit. Sensitive/legal, consent, hidden, and unsupported fields are left manual. The scanner does not infer identity, eligibility or qualifications.
- Scan each page explicitly. Standard text, textarea, number and select inputs are supported; complex custom selects, radio/checkbox groups, cross-origin frames, dynamic field identifiers and file attachments may require manual entry. The extension can capture visible listing text or selected text for your catalog, not a protected scrape.
- Try http://127.0.0.1:8765/test-form for a synthetic form. File attachment must be manual.
- Click Applications and set Submitted only after you actually submit on the employer website. Confirm status updates. The prepared record is not a submission.

## 6. Application tracker

Statuses: Saved, Drafting, Submitted, Received, Under review, Assessment, Interview, Offer, Rejected, Withdrawn. The tracker shows per-profile records, exact submitted timestamp, linked resume version, status history and pending recruiter messages. The first time you confirm Submitted, the current timestamp is recorded. Historical submissions from v0.2 require confirmation. Saved status and Drafting do not count as submitted.

- Paste an employer email into the response inbox, or import an .eml file. Classify standard response phrases locally and propose an application match. Read the message, confirm the correct application and outcome, then click Confirm result. Ambiguous matches require selecting the application yourself. Suggestions do not automatically change statuses. No system can observe undisclosed recruiter decisions.
- Optional IMAP scan: use a provider offering app-password IMAP, configure IMAP_HOST, IMAP_EMAIL and IMAP_APP_PASSWORD in .env. The profile's email must match the configured mailbox. Click Scan configured inbox and authorize read-only access. It scans up to 40 recent message headers within 30 days, fetches bounded content only when a matching submitted employer is identified, and creates review suggestions. Some replies may not match, so use manual import as a fallback. No emails are sent, deleted or marked read. OAuth setup, automatic inbox polling and employer-portal status integrations are not implemented. Never share mailbox credentials or use another person's mailbox without permission.

## 7. Security and limitations

Local, single-user tool. Port 8765 binds only to 127.0.0.1. Browser APIs require a per-run CSRF token. SQLite and extension storage are not encrypted; use your own OS account, disk encryption and private backups. Do not expose the server online or store passwords, IDs or sensitive screening answers in profiles. The software assumes the real applicant has authorized preparation and reviews all answers. No identity verification services or account/location bypass features are provided.

## 8. Verification

    python -m unittest discover -s tests -v
    node tests/test_extension.js
    node tests/test_handoff.js

The Python suite covers pagination with provider fixtures, filtering, deduplication, matching, profile binding, application submission confirmation, resume versions and DOCX integrity, provider routing, email status suggestions, and HTTP authorization. The JS tests use DOM/Chrome API fixtures. Live provider accounts, actual Windows startup, real Chrome extension behavior, real ATS forms and visual browser rendering still need acceptance tests. Browser installation in the build environment lacks a runnable Chromium binary. No paid requests or real applications were submitted during development.
