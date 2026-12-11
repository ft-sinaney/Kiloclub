"""Chapters 8 to 16 and the appendices."""
from __future__ import annotations

from . import diagrams as D
from . import facts as F
from .helpers import c, callout, esc, h1, h2, listing, snippet, table


# ======================================================================================================================
def ch_ai_layer() -> str:
    o = [h1("The AI provider layer", "One shared brain for every model, thin adapters for each service, and a clear rule for whose key is used.")]
    o.append("""<p>The marking code never talks to a vendor. It talks to a <b>provider</b> with six methods: <code>analyse_paper</code>, <code>generate_rubric</code>, <code>structure_rubric</code>,
<code>transcribe</code>, <code>read_text</code> and <code>grade</code>. Three kinds exist:</p>""")
    o.append(table(["Provider", "File", "Used for"], [
        ["<code>ClaudeProvider</code>", "ai/claude_provider.py", "Anthropic API. Default model <code>claude-haiku-5-5</code>, the cheapest current one."],
        ["<code>OpenAICompatProvider</code>", "ai/openai_compat.py", "Anything that speaks the OpenAI chat-completions protocol: Google Gemini (through its compatibility endpoint), ChatGPT, Ollama or other local servers, OpenRouter, Together."],
        ["<code>LocalProvider</code>", "ai/local_provider.py", "The offline baseline. No network. Cannot read images."],
    ], widths=["28%", "26%", "46%"]))
    o.append("<p>The first two inherit from <code>LLMProvider</code> (ai/llm.py) and only implement a single method, <code>_complete</code>: send a system prompt with text and image parts, return the reply text, and record token usage.</p>")

    o.append(h2("Shared logic: never trust the reply"))
    o.append("""<p>All the work that is the same for every model lives in <code>LLMProvider</code>: what to ask (prompts and JSON schemas in <code>prompts.py</code>), how to build the request,
and above all <b>how to treat the answer</b>. Replies are never trusted:</p>
<ul>
<li>Every schema is strict: all fields required, no extra fields (<code>_obj</code> in prompts.py).</li>
<li><code>_loads</code> strips a Markdown code fence if the model added one, and if the text is not pure JSON it extracts the first <code>{...}</code> block.</li>
<li>If the reply is still not a JSON object, the call is <b>retried once</b> with an added message "reply again with ONLY the JSON object". A second failure becomes a plain error and the affected question is flagged for a teacher.</li>
<li>Each field is coerced and bounded: numbers are parsed even from text like "2 marks", status must be <code>full|partial|missing</code> (anything else becomes <code>partial</code>), confidence is clamped to 0..1, question numbers are compared in a normalised form ("Q 2." equals "2").</li>
<li>Rubric replies are fitted to the question's marks by <code>normalize_criteria</code> and a missing question raises an error naming it.</li>
<li>Large inputs are capped: syllabus text at 400,000 characters, 60 page images per request; page images are re-encoded as JPEG no larger than 1600 px on the long side (setting <code>COGRADE_IMAGE_MAX_SIDE</code>) to reduce tokens and cost.</li>
</ul>""")
    o.append(listing("ai/llm.py", ["_loads", "_num", "LLMProvider._call"], caption="Lenient parsing of what a model sends back, and the single retry."))
    o.append(listing("ai/prompts.py", ["_obj"], lines=None, caption="Schema helper. The grading schema (SCHEMA_GRADE) is built from it."))

    o.append(h2("Claude adapter"))
    o.append("""<p>Uses the Anthropic SDK with <b>structured output</b> (<code>output_config.format = json_schema</code>), so the schema is enforced by the service, not just requested.
Two compatibility rules keep it working across models:</p>
<ul><li>The <code>effort</code> setting (<code>COGRADE_EFFORT</code>, default <code>medium</code>; <code>low</code> is cheaper) is sent only to model ids that match a known pattern, because older models reject it.</li>
<li>If the service answers with a bad-request error (an older model without structured output) the call is repeated with the JSON schema written into the system prompt.</li></ul>
<p>Authentication, rate-limit, connection and other API errors become plain-language messages. A <code>refusal</code> or a reply cut off at <code>max_tokens</code> becomes an error rather than partial data.</p>""")
    o.append(listing("ai/claude_provider.py", ["ClaudeProvider._complete"]))

    o.append(h2("OpenAI-compatible adapter (Gemini, ChatGPT, Ollama, …)"))
    o.append("""<p>Models differ in what they accept, so the adapter negotiates. The schema is placed in the system prompt, JSON mode is requested, and:</p>
<ul>
<li><b>HTTP 400</b> that mentions <code>response_format</code>: the field is removed and the request repeated (the prompt still demands JSON). One that mentions <code>max_tokens</code> and <code>max_completion_tokens</code>: renamed (newer OpenAI models). One that mentions <code>temperature</code>: removed (some models allow only the default).</li>
<li><b>HTTP 429 / 500 / 502 / 503 / 504</b>: retried up to 3 times, waiting for the server's <code>Retry-After</code> if given, otherwise 2, 4, 8 seconds (never more than 30). Free tiers rate-limit hard, so this matters.</li>
<li><b>finish_reason</b> <code>length</code> (cut off) and <code>content_filter</code> become errors; network failure, 401/403, 404 (unknown model) each have their own message.</li>
<li>Images are sent as base64 <code>data:image/jpeg</code> URLs.</li>
</ul>""")
    o.append(listing("ai/openai_compat.py", ["OpenAICompatProvider._post"]))
    o.append(callout("warn", "Not proven against the real services", "<p>These adapters were tested against fake servers that return the exact shapes the vendors document (including their error replies), and against recorded request shapes. <b>They have never been run against the real Claude, Gemini or OpenAI endpoints</b>, because the build environment had no keys and no outbound access. Expect to fix small things, such as a model id or a field a vendor changed, on first real use.</p>"))

    o.append(h2("Whose key is used"))
    o.append(D.engine_chain())
    o.append("""<p>Valuation uses the examiner's engine: the key of the <i>person who uploaded the sheet</i>. The chief's key pays for reading the paper and building the rubric. A re-mark uses the key of whoever presses the button.
Each sheet remembers the name of the engine that marked it, so a mix of engines inside one exam is visible. Built providers are cached by (setting id, last update time), so changing a key takes effect immediately.</p>""")
    o.append(listing("ai/__init__.py", ["resolve", "build_from_setting"]))
    o.append("<h3>Keeping keys safe</h3>")
    o.append(table(["Measure", "Where", "How it works"], [
        ["Encrypted at rest", "<code>vault.py</code>", "Fernet (AES-128-CBC with an HMAC). The key is derived as base64(SHA-256(<code>COGRADE_SECRET_KEY</code>)). If the secret changes, saved keys fail to decrypt and the owner sees \"enter it again\" instead of a crash."],
        ["Never returned", "<code>ai_settings._view</code>", "The API returns only <code>has_key</code> and the last four characters (<code>key_hint</code>). No endpoint returns a key. The admin cannot read or change a teacher's own key; only that teacher can."],
        ["Never logged", "<code>_save</code>", "The audit entry records provider and model, never the key."],
        ["Input validated", "<code>_clean_key</code>", "Printable ASCII, 8 to 400 characters, no spaces or line breaks (blocks header injection)."],
        ["Custom servers: admin only", "<code>ai_settings.save_camp</code>", "A server address chosen by a teacher could make this server call internal systems (server-side request forgery). Only the admin may enter one; the address must be http(s)."],
        ["Verified on entry", "<code>POST /api/ai/check</code>", "Asks the provider for its model list. This proves the key works, shows what models it can use, and gives \"the service rejected this key\" instead of a failure later during marking."],
    ], widths=["19%", "22%", "59%"]))
    o.append(listing("vault.py", ["encrypt", "decrypt", "hint"]))
    return "".join(o)


# ======================================================================================================================
def ch_security() -> str:
    o = [h1("Security and privacy", "What is protected, how, and what is deliberately not covered.")]
    o.append(table(["Area", "Measure", "Code"], [
        ["Passwords", "bcrypt hashes. Seed accounts use a default demo password; startup warns loudly while it, the dev JWT secret or the default secret key is still in use.", "security.py, main.startup_warnings, seed.py"],
        ["Sessions", "HS256 JWT, 12 hours by default; user row reloaded on each request so deactivation is immediate.", "security.py"],
        ["Brute force", "5 wrong passwords per account in 300 s block that account until the window passes; same message for unknown user and wrong password.", "routers/auth.py"],
        ["Authorization", "Every endpoint passes through access.py; the interface only hides buttons. 25 tests cover the matrix.", "access.py, tests/test_access.py"],
        ["Data separation", "The admin cannot read papers, sheets or marks (403). Additionals cannot see each other's sheets. The chairperson is read-only.", "access.py"],
        ["Marks integrity", "Original marks kept when a chief edits; approval lock; append-only audit log with who, what and before/after.", "routers/sheets.py, models.AuditLog"],
        ["AI keys", "Encrypted, never returned, never logged, format-validated; custom server addresses are admin-only.", "vault.py, routers/ai_settings.py"],
        ["Prompt injection", "Two layers: the prompt marks the student's text as data and tells the model to ignore instructions inside it; code then clamps marks to the rubric and requires quoted evidence to exist in the answer. The transcription prompts say the same about text on the page.", "ai/prompts.py, ai/grading.py"],
        ["Spreadsheet injection", "CSV cells starting with <code>= + - @</code> get a leading apostrophe.", "routers/sheets._csv_cell"],
        ["Uploads", "Size limit (40 MB each); type checked by extension and magic bytes; files stored under server-generated names only; the static file route verifies the resolved path stays inside the build folder.", "routers/exams._read_uploads, files.py, main.py"],
        ["Accounts", "Never deleted (marks and the audit trail refer to them); an admin can disable and re-enable.", "routers/org.set_active"],
    ], "zebra", ["15%", "62%", "23%"]))
    o.append(h2("Privacy: where student data goes"))
    o.append("""<ul>
<li>With a free reader and the offline engine, <b>nothing leaves the server</b>.</li>
<li>With an AI engine, the page images (AI-vision reading) or the transcribed text (free reader plus AI grading) are sent to that provider under the owner of the key. Cost is billed to the key's owner.</li>
<li>From our reading of provider terms (not verified by us in this project; check them before use): free API tiers of some providers may use prompts for product improvement and let humans review them. <b>Do not send real student data through a free tier.</b> Paid tiers generally do not train on API data, but confirm for the chosen provider.</li>
<li>Pasting a key sends it to this server. Run CoGrade behind HTTPS whenever it is reachable from outside the machine.</li>
</ul>""")
    o.append(h2("Not covered (known gaps)"))
    o.append("""<ul>
<li><b>No HTTPS inside the app.</b> It must come from the deployment (the free tunnel option provides it).</li>
<li><b>No password change or reset screen</b>; passwords are set when the admin creates the account (8 to 72 characters).</li>
<li>The JWT is kept in the browser's <code>localStorage</code>, which a cross-site-scripting bug could read. The interface renders text through React, which escapes it, but there has been no security review beyond our own.</li>
<li>Upload size is checked <b>after</b> the file has been read into memory, so a very large upload still costs memory before being refused.</li>
<li>Login throttling is in memory per account, not per address; there is no general rate limiting.</li>
<li>No two-factor sign-in, no automatic session revocation list.</li>
<li>Backups of the SQLite file and the uploads folder are the operator's job.</li>
</ul>""")
    return "".join(o)


# ======================================================================================================================
def ch_measure() -> str:
    o = [h1("Measuring reading accuracy", "Because the choice of reader decides how useful the system is, there is a tool to measure it on your own pages.")]
    o.append("""<p>The accuracy of handwriting recognition cannot be known from a document; it depends on your students' writing, pens and phone cameras. <code>python -m app.bench</code> compares readers on a folder of
pages for which a person has typed the true text.</p>""")
    o.append(snippet("""python -m app.bench --pages ./my-pages --readers tesseract,trocr,ai --out report.md
python -m app.bench --demo        # quick check on generated printed pages, to see the tool work

# my-pages/ holds   page1.jpg + page1.txt,  page2.png + page2.txt ...   (the .txt is the true text, typed by a person)""", "bash"))
    o.append("""<p>It reports, for every reader, <b>WER</b> (word error rate) and <b>CER</b> (character error rate), plus time and (for an AI reader) the cost. Both are an edit distance divided by the length of the true text:
<code>edit_distance</code> is the smallest number of insertions, deletions and substitutions turning one sequence into the other (a standard dynamic-programming table kept two rows at a time). 0% is perfect; 100% means as many errors as there are words. Case, punctuation and the uncertainty markers are ignored before comparing.</p>""")
    o.append(listing("ai/metrics.py", ["edit_distance", "wer", "cer"]))
    o.append(h2("What has been measured so far"))
    o.append(table(["Test", "Result", "Meaning"], [
        ["Tesseract on a computer-generated printed page that was tilted, unevenly shaded and noisy (full flow through the cleaner and the safety gate)", "Read perfectly; one of four answers still flagged because one word (\"Deadlock\") had low confidence", "The clean-up and the gate work together and the gate is cautious. <b>Printed text says nothing about handwriting.</b>"],
        ["Bench tool on generated printed pages (<code>--demo</code>)", "Runs, reports WER/CER per reader, skips unusable readers with an install hint", "The tool works."],
        ["Any reader on real student handwriting", "<b>Not measured.</b>", "This is the most important missing number."],
    ], widths=["40%", "30%", "30%"]))
    o.append(h2("What the literature suggested (second-hand)"))
    o.append("""<p>During the project we read public benchmarks and papers. These are summaries from memory of that reading, <b>not verified in this document; check the sources before quoting them</b>.</p>
<ul>
<li>TrOCR is a <b>line-level</b> recogniser; it needs pages cut into lines, which is what <code>segment_lines</code> does. In one open benchmark it was the best of the free options; PaddleOCR found only about half of handwritten words.</li>
<li>Large vision-language models read handwriting best but cost money; reported accuracy varied a lot between informal tests.</li>
<li>One study found that recognition errors are common in the best models, yet only a minority of them changed the final grade, which supports reading → flag doubtful → let the grader judge meaning.</li>
<li>Vision models are reported to be unreliable at grading <b>hand-drawn diagrams</b>. This is why CoGrade does not grade drawings: it finds them, shows them to the teacher and never auto-marks them (section 7.15).</li>
</ul>""")
    return "".join(o)


# ======================================================================================================================
API_DOC = {
    ("POST", "/api/auth/login"): ("Sign in with email or staff ID; returns a JWT and the user", "anyone"),
    ("GET", "/api/auth/me"): ("The signed-in user, with their chief if an additional", "signed in"),
    ("GET", "/api/system"): ("Which engine and reader this person's work will use, and whose key", "signed in"),
    ("GET", "/api/org/teachers"): ("List teachers with staff IDs and allocation", "admin, chairperson"),
    ("POST", "/api/org/teachers"): ("Create a teacher account (unique staff ID)", "admin"),
    ("PATCH", "/api/org/users/{user_id}"): ("Disable or re-enable a teacher", "admin"),
    ("POST", "/api/org/chairman"): ("Appoint the one chairperson", "admin"),
    ("GET", "/api/org/summary"): ("Counts for the admin dashboard (no exam content)", "admin"),
    ("GET", "/api/org/catalog"): ("Departments, classes and subjects in one tree", "signed in"),
    ("GET", "/api/org/subjects"): ("List subjects", "signed in"),
    ("POST", "/api/org/subjects"): ("Create a subject", "chairperson"),
    ("POST", "/api/org/departments"): ("Create a department", "chairperson"),
    ("POST", "/api/org/programs"): ("Create a class (program) in a department", "chairperson"),
    ("GET", "/api/camp/overview"): ("Chiefs with codes, their additionals, and the unallocated pool", "chairperson"),
    ("POST", "/api/camp/chiefs"): ("Allocate a teacher as chief (gets CHIEF-00x)", "chairperson"),
    ("POST", "/api/camp/additionals"): ("Allocate a teacher as additional under a chief", "chairperson"),
    ("PATCH", "/api/camp/additionals/{user_id}"): ("Move an additional to another chief", "chairperson"),
    ("DELETE", "/api/camp/members/{user_id}"): ("Remove an allocation (rules apply)", "chairperson"),
    ("GET", "/api/ai/settings"): ("Own key, camp default (key details only for admin), effective engine, reader options", "signed in"),
    ("PUT", "/api/ai/settings/me"): ("Save or replace own API key and model", "teacher"),
    ("DELETE", "/api/ai/settings/me"): ("Remove own key", "teacher"),
    ("PUT", "/api/ai/settings/camp"): ("Save the camp default engine (may be a custom server)", "admin"),
    ("DELETE", "/api/ai/settings/camp"): ("Remove the camp default", "admin"),
    ("POST", "/api/ai/check"): ("Check a key and list the models it can use", "teacher, admin"),
    ("PUT", "/api/ai/reader"): ("Choose the handwriting reader (AI, Tesseract, TrOCR)", "admin"),
    ("GET", "/api/exams"): ("Exams visible to the user", "signed in"),
    ("POST", "/api/exams"): ("Create an exam (class, subject, semester, dates, unique name and number, chief)", "chairperson"),
    ("PATCH", "/api/exams/{exam_id}"): ("Change exam details until sheets exist", "chairperson"),
    ("GET", "/api/exams/{exam_id}"): ("One exam with questions, rubric and permission flags", "bubble, chairperson"),
    ("POST", "/api/exams/{exam_id}/papers"): ("Upload question paper and/or syllabus; reads the questions", "chief"),
    ("PUT", "/api/exams/{exam_id}/questions"): ("Replace the question list (until sheets exist)", "chief"),
    ("POST", "/api/exams/{exam_id}/rubric/generate"): ("Generate the rubric (AI or offline)", "chief"),
    ("PUT", "/api/exams/{exam_id}/rubric"): ("Save the chief's edits to the rubric", "chief"),
    ("GET", "/api/rubric/template.csv"): ("Download the rubric CSV template", "signed in"),
    ("POST", "/api/exams/{exam_id}/rubric/upload"): ("Upload own rubric (JSON, CSV, or a marking-scheme file)", "chief"),
    ("POST", "/api/exams/{exam_id}/rubric/approve"): ("Approve the rubric (the gate before any marking)", "chief"),
    ("GET", "/api/exams/{exam_id}/pages/{kind}/{n}"): ("Page image of the paper or syllabus", "bubble, chairperson"),
    ("GET", "/api/exams/{exam_id}/sheets"): ("Sheets the user may see", "bubble, chairperson"),
    ("POST", "/api/exams/{exam_id}/sheets"): ("Upload one answer sheet (files or typed text)", "additional"),
    ("POST", "/api/exams/{exam_id}/sheets/batch"): ("Upload several sheets at once", "additional"),
    ("GET", "/api/sheets/{sheet_id}"): ("One sheet with answers, quality, raw reading, permission flags", "owner, chief, chairperson"),
    ("GET", "/api/sheets/{sheet_id}/pages/{n}"): ("Page image; <code>?processed=true</code> gives the cleaned copy", "owner, chief, chairperson"),
    ("POST", "/api/sheets/{sheet_id}/evaluate"): ("Run evaluation again (verified answers untouched)", "owner"),
    ("PATCH", "/api/answers/{answer_id}"): ("Edit text, enter marks, note, verify or un-verify", "owner; chief on unverified"),
    ("POST", "/api/answers/{answer_id}/regrade"): ("Mark this one answer again", "owner, chief"),
    ("POST", "/api/sheets/{sheet_id}/accept-ai"): ("Verify every untroubled AI mark in one click", "owner"),
    ("GET", "/api/exams/{exam_id}/results"): ("Totals, per-question marks and statistics", "bubble scope, chairperson"),
    ("GET", "/api/exams/{exam_id}/results.csv"): ("The same as a CSV file", "bubble scope, chairperson"),
    ("POST", "/api/answers/{answer_id}/recheck"): ("Change a verified mark (reason required; original kept)", "chief"),
    ("POST", "/api/sheets/{sheet_id}/recheck"): ("Approve the sheet; locks it", "chief"),
    ("DELETE", "/api/sheets/{sheet_id}/recheck"): ("Reopen an approved sheet", "chief"),
    ("GET", "/api/dashboard"): ("Role-specific summary for the home page", "signed in"),
    ("GET", "/api/overview/results"): ("All exams' results by department and class", "chairperson"),
    ("GET", "/api/health"): ("Liveness check", "anyone"),
}


def ch_api() -> str:
    eps = F.endpoints()
    o = [h1("API reference", f"All {len(eps)} endpoints, generated from the running application's OpenAPI document. Everything is under <code>/api</code> and (except login and health) needs the <code>Authorization: Bearer &lt;token&gt;</code> header.")]
    o.append("""<p>The interface of the running app is also self-documented by FastAPI at <code>/docs</code> while the backend is running. Errors use standard HTTP codes with a readable message in <code>detail</code>:
401 not signed in or token expired, 403 not allowed (with a reason), 404, 409 the action does not fit the current state (for example "rubric must be approved"), 413 file too large, 422 invalid input or a problem list, 429 too many wrong passwords.</p>""")
    groups = {"auth": "Sign-in and status", "org": "Organisation: teachers, departments, classes, subjects", "camp": "Camp allocation", "ai": "AI engine and reader settings", "exams": "Exams, question paper and rubric", "sheets": "Answer sheets, marking, review and results"}
    missing = [(e["method"], e["path"]) for e in eps if (e["method"], e["path"]) not in API_DOC]
    assert not missing, f"undocumented endpoints: {missing}"
    for tag, title in groups.items():
        rows = [[f"<span class='pill'>{e['method']}</span>", f"<code>{esc(e['path'])}</code>", API_DOC[(e['method'], e['path'])][0], f"<span class='small'>{API_DOC[(e['method'], e['path'])][1]}</span>"]
                for e in eps if e["tag"] == tag or (tag == "auth" and e["path"] == "/api/health")]
        if rows:
            o.append(f"<h3>{title}</h3>" + table(["", "Path", "What it does", "Who"], rows, "compact zebra", ["7%", "38%", "37%", "18%"]))
    return "".join(o)


# ======================================================================================================================
def ch_frontend() -> str:
    fl = F.frontend_loc()
    o = [h1("The user interface", "A React single-page app; one codebase for every role, showing only what the role can use.")]
    o.append("""<p>Stack: React 18, TypeScript, Tailwind CSS 3.4, Vite 5, react-router 6. There is no state library; each page fetches what it needs through the small client in <code>api.ts</code>.
<code>vite build</code> produces static files that the backend serves; during development Vite runs on port 5173 and proxies <code>/api</code> to the backend.</p>""")
    o.append(h2("How the pieces fit"))
    o.append("""<ul>
<li><b><code>api.ts</code></b>: one <code>request()</code> function adds the bearer token, sends JSON or form data, turns failures into an <code>ApiError</code> with a human message (including the list of problems the rubric check returns), and calls a handler on 401 to return to the login page. A network failure says "Cannot reach the server".</li>
<li><b><code>auth.tsx</code></b>: a context holding the user; stores the token in <code>localStorage</code>; reloads <code>/auth/me</code> on start.</li>
<li><b><code>types.ts</code></b>: TypeScript types that mirror the API's JSON. <code>npm run typecheck</code> (part of the build) fails if a page uses a field that does not exist.</li>
<li><b><code>App.tsx</code></b>: routes depend on the role. The admin sees only the Admin page; the chairperson gets Results, Team and Setup; chiefs and additionals get Exams, Exam detail, Sheet review and AI engine.</li>
<li><b><code>components/ui.tsx</code></b>: shared building blocks (buttons, badges, spinner, notices).</li>
<li>The server's <code>caps</code> objects (<code>can_prepare</code>, <code>can_valuate</code>, <code>can_edit</code>, <code>can_recheck</code>, <code>view_only</code>) decide which buttons render; the server re-checks every call.</li>
</ul>""")
    desc = {
        "Login.tsx": "Email or staff-ID sign-in; demo logins appear only if built with <code>VITE_DEMO_LOGINS=1</code>.",
        "Dashboard.tsx": "Role-specific summary: what needs attention.",
        "Admin.tsx": "Create teachers, appoint the chairperson, enable/disable accounts.",
        "Setup.tsx": "Chairperson: departments, classes and subjects.",
        "Camp.tsx": "Chairperson: allocate chiefs, then additionals (pop-up lists the chiefs).",
        "Exams.tsx": "List exams; the chairperson creates them (dates, semester, unique name/number, chief).",
        "ExamDetail.tsx": "Paper and syllabus upload, question list, rubric editor, approve, sheet upload and list. The largest page.",
        "SheetReview.tsx": "The review screen: scan beside the reading, per-criterion evidence, confidence, flags, verify, recheck, approve.",
        "Results.tsx": "Chairperson: every result by department and class, with statistics and AI cost.",
        "AiSettings.tsx": "Save or replace your own API key, check it, choose a model; the admin also sets the camp default and the reader.",
    }
    pages = [[f"<code>pages/{k}</code>", str(fl.get(f'src/pages/{k}', '')), v] for k, v in desc.items()]
    o.append(table(["Page", "Lines", "What it does"], pages, "compact zebra", ["24%", "8%", "68%"]))
    o.append(h2("Review screen principles"))
    o.append("""<ul>
<li>The scan (original or cleaned) is next to the reading, so a teacher can check any word.</li>
<li>Uncertain words appear highlighted from their <code>[?word?]</code> markers; flagged questions show the plain reasons and no AI mark; scored ones show the per-criterion breakdown with the quoted evidence and a warning if the evidence could not be verified.</li>
<li>When no question numbers were found in a reader's text, the raw reading is shown under the scan so the teacher can type the answers in.</li>
<li>The top bar always shows which engine is active and whose key it is, so nobody mistakes the offline baseline for an AI.</li>
</ul>""")
    o.append(h2("Layout checks that were run"))
    o.append("<p>Every page for every role was loaded in a headless browser at 390 px width (a phone) and checked for horizontal overflow, after fixes for a squeezed Team page and an overflowing admin table. These browser scripts live outside the repository and are not part of the automated tests.</p>")
    return "".join(o)


# ======================================================================================================================
TEST_DESC = {
    "test_access.py": "Sign-in, staff IDs and chief codes; admin powers and limits; chairperson's view-only rule; allocation order (chiefs first, one role each); bubble visibility; who may prepare, valuate and see what; a second bubble working independently.",
    "test_ai.py": "Safety gate (unsafe readings flagged, one unsure word in a long answer tolerated); totals and clamping; evidence check; marks splitting and rubric parsing; deskew and quality score on synthetic pages; Claude request shape and prompt-injection defence; refusal/truncation handling; engine selection.",
    "test_ai_keys.py": "Encryption round-trip; keys never returned; validation; who may save what; resolution order (own key, camp key, offline); unreadable key gives a message; check-key lists models; newer-model parameter fallbacks.",
    "test_drawings.py": "Which rubric criteria count as drawings (and which subject words do not); drawing notes are not text and never reach the grader; a drawing-only answer is flagged; the detector finds a diagram but not writing or notebook rules; lines inside a drawing are replaced by one note in the right answer; AI marks only the written part, the whole-drawing question gets no AI marks, and a drawing the rubric did not ask for is pointed out; the chief's tick survives saving.",
    "test_migration.py": "A database from an earlier version upgrades in place and gets staff IDs and paper numbers.",
    "test_providers.py": "OpenAI-compatible adapter: request shape, images as data URIs, JSON in a code fence, one retry on bad JSON, rate-limit retry, endpoints without JSON mode, HTTP errors, model required; per-sheet cost recording and summing; unreadable answers cost nothing.",
    "test_readers.py": "Edit distance, WER, CER; markers; splitting incl. numbered lists inside answers; line segmentation on ruled and blank paper; TrOCR adapter (with a stand-in model) incl. confidence failure; Tesseract on a printed page and on a blank one; reader choice is admin-only; the whole free-reader flow costs nothing; garbled pages go to the teacher; bench tool.",
    "test_security.py": "Login throttle and reset on success; startup warnings; seed password handling.",
    "test_workflow.py": "Questions parsed from the paper; rubric generation sums to marks; nothing marked before approval; mismatching rubric cannot be approved; editing an approved rubric needs re-approval; CSV rubric; full valuation flow; verified marks survive re-evaluation; duplicate roll numbers; chief recheck and lock; results and CSV; dashboards by role.",
}


def ch_testing() -> str:
    names = F.test_names()
    o = [h1("Testing", "132 automated test cases across 9 files, plus manual browser walkthroughs that are not part of the repository.")]
    o.append(f"""<p>Run with <code>cd backend &amp;&amp; pytest</code>. The suite takes about 30 seconds, uses a throw-away seeded SQLite database in a temporary folder and needs no network, no API key and (except the Tesseract tests, which are skipped if it is missing) no extra programs.
There are {sum(len(v) for v in names.values())} test functions; some are parametrised, which gives 132 cases.</p>""")
    o.append(table(["File", "Tests", "Covers"], [[f"<code>{k}</code>", str(len(v)), TEST_DESC.get(k, "")] for k, v in names.items()], "zebra", ["21%", "7%", "72%"]))
    o.append(h2("How AI services are tested without them"))
    o.append("""<ul>
<li><b>Claude</b>: a fake client object that records the request it receives and returns a canned reply, so tests assert the request has the right model, schema, image blocks and the injection-defence wording.</li>
<li><b>OpenAI-compatible</b>: <code>httpx</code> <code>MockTransport</code> returns documented response shapes and error codes (400 variants, 429 with <code>Retry-After</code>, 5xx, truncated and filtered replies), with the sleep function replaced so tests do not wait.</li>
<li><b>TrOCR</b>: a stand-in processor and model with the same call shapes check the plumbing (line crops in, text and confidence out). The real network was never loaded.</li>
<li><b>Handwriting</b>: pages are computer-drawn text (an OpenCV script font) rotated, shaded and noised. This tests the code path, not the recognition quality on real handwriting.</li>
</ul>""")
    o.append(h2("Manual browser walkthroughs"))
    o.append("""<p>Using Playwright (headless Chromium) scripts that live in the session scratchpad, not in the repository: complete walkthroughs for every role on fresh databases; phone-width overflow sweeps for every page; a walkthrough of saving a key and marking through a local fake OpenAI-compatible server; and a free-reader walkthrough with Tesseract. All passed after fixes to the scripts themselves; the walkthroughs found real application bugs along the way (an API omitting <code>staff_id</code>, layout overflow), which were fixed.
Turning these scripts into committed end-to-end tests is a worthwhile task.</p>""")
    o.append(h2("Bugs found by testing, as a guide to the risky areas"))
    o.append(table(["Bug", "How it was found", "Fix"], [
        ["A numbered list inside an answer was taken as the next question", "Reviewing the splitter against a realistic answer", "Explicit headings win; bare numbers only count for questions with no explicit heading (section 7.8)"],
        ["Chief's paper and rubric AI cost was not counted", "Test of exam cost totals", "Cost stored on the exam, charged even when the call fails"],
        ["Keyword argument clash in the audit helper", "Allocation test", "Renamed the parameter"],
        ["Missing argument in the key-check endpoint", "Key tests", "Pass the user"],
        ["Team API left out staff IDs; admin table overflowed", "Browser walkthrough", "Added the field; layout fixes"],
        ["Offline rubric tied a rich answer and a thin one", "Quality test of rubric generation", "Anchored criteria to the matching syllabus section; documented the remaining weakness honestly (section 7.10)"],
    ], widths=["38%", "26%", "36%"]))
    return "".join(o)


# ======================================================================================================================
def ch_status() -> str:
    o = [h1("What is proven and what is not", "The honest status. Read this before relying on any part of the system.", newpage=True)]
    o.append(table(["Area", "Status", "Evidence / gap"], [
        ["Roles, bubbles, permissions, workflow, results, CSV", "<span class='pill ok'>Run and tested</span>", "25 + 17 automated tests; full browser walkthroughs for every role."],
        ["Rubric generation (offline), approval gate, rubric import", "<span class='pill ok'>Run and tested</span>", "Tests and sample files. Offline rubric quality is basic (section 7.5)."],
        ["Image clean-up (deskew, shadow, quality score)", "<span class='pill mid'>Tested on synthetic pages</span>", "Constants (400, 60, thresholds) are reasoned, not tuned. <b>Needs real phone photos.</b>"],
        ["Answer splitting, safety gate, guardrails", "<span class='pill ok'>Run and tested</span>", "Unit tests; but the thresholds have not been tuned on real error rates."],
        ["Free reader: Tesseract", "<span class='pill mid'>Run on printed text only</span>", "Perfect on a degraded printed page. Known to be weak on handwriting; <b>not measured</b>."],
        ["Free reader: TrOCR", "<span class='pill no'>Model never run</span>", "The model could not be downloaded in the build environment. Line cutting is tested; the model call is written from documentation."],
        ["AI vision reading and AI grading (Claude, Gemini, ChatGPT)", "<span class='pill no'>Never run against a real service</span>", "Tested with fakes that copy documented request and reply shapes. First real run may need small fixes. <b>Marking quality of a real model has not been measured.</b>"],
        ["Offline marking engine", "<span class='pill mid'>Works, and is weak</span>", "Shown in section 7.10: cannot tell a rich paraphrase from a thin answer. For testing the workflow only."],
        ["Real handwriting end to end", "<span class='pill no'>Not tested</span>", "No real sample pages were available. This decides whether the product is useful."],
        ["Drawings and diagrams in answers", "<span class='pill mid'>Handled safely, tested on generated pages</span>", "Never marked by the AI: drawing criteria go to the teacher, drawings are noted and outlined on the scan (section 7.15). The detector has not seen real student drawings."],
        ["Online use (laptop + tunnel), packaging", "<span class='pill no'>Not tested</span>", "A guide exists in the README. Cloudflare Quick Tunnel was not run. No Dockerfile. .docx uploads unsupported."],
        ["Load and concurrency", "<span class='pill no'>Not tested</span>", "SQLite and in-process background jobs suit one camp on one machine, not many simultaneous heavy users."],
    ], "zebra", ["33%", "22%", "45%"]))
    o.append(h2("What to do next, in order"))
    o.append("""<ol>
<li><b>Collect real pages.</b> 20 to 50 pages from consenting students (or past scripts with permission), each with a typed copy of the true text, in a folder for <code>app.bench</code>.</li>
<li><b>Run the bench</b> with Tesseract, TrOCR and (with a key) an AI reader. That gives the first honest WER/CER numbers and the cost of each.</li>
<li><b>Try one real AI engine</b> on the sample paper with a key. Fix any adapter issue found, then mark some real answers and compare the AI's marks with a teacher's.</li>
<li><b>Tune</b> <code>COGRADE_OCR_THRESHOLD</code>, <code>COGRADE_UNCERTAIN_FRACTION</code> and the quality constants using what step 2 and 3 showed.</li>
<li>Only then think about hosting and packaging.</li>
</ol>""")
    return "".join(o)


# ======================================================================================================================
def ch_decisions() -> str:
    o = [h1("Decisions and history", "Why the system looks the way it does, and the order in which it was built.")]
    o.append(h2("Design decisions"))
    o.append(table(["Decision", "Reasoning"], [
        ["\"AI suggests, the teacher decides\"", "From the proposal. The AI result is stored apart from the final mark; nothing is final without a person; unsure input is refused rather than guessed."],
        ["Cheapest model by default (Claude Haiku 5.5), any provider allowed", "The hosting budget is zero and cost matters. Prices built into <code>config.py</code> for known Claude models (input / output USD per million tokens: Haiku 0.10 / 0.50, Sonnet 2 / 10, Opus 4 / 20; <b>check the provider's current price list</b>, these are the values we typed in). Other models can be priced by two settings. Cost is shown per sheet and per exam."],
        ["Teachers can bring their own key; the admin sets a camp default", "Whoever owns a key pays; nobody is forced onto one vendor. A key can be replaced or removed at any time."],
        ["Free options exist for every paid step", "Offline rubric and marking (no cost), Tesseract/TrOCR reading (no cost). The honest consequence is lower quality, which the interface states."],
        ["One chief per exam, one rubric per exam", "Simplifies authority and removes disagreement about the scheme. The data model could allow several chiefs later."],
        ["Chairperson read-only", "Separation of duty: the person who organises the camp cannot change marks."],
        ["Accounts are never deleted", "Marks and the audit trail refer to people."],
        ["Drawings are shown to the teacher, never graded", "Research suggested current models are unreliable at hand-drawn diagrams; wrong marks are worse than none. The AI marks the written part only and the teacher marks the drawing."],
        ["Original image always kept next to the reading", "A teacher must be able to see what the student actually wrote."],
    ], widths=["32%", "68%"]))
    o.append(h2("How the role model changed"))
    o.append(table(["Version", "Model", "Why it changed"], [
        ["v1", "Principal, HOD, teacher; teachers linked to subjects; HOD uploads the paper and rubric.", "The first reading of the brief."],
        ["v2", "Admin, chairman, chief, additional, per subject.", "The brief clarified: a camp, not a department; the admin is a technical role."],
        ["v3 (current)", "Camp-wide bubbles: the admin appoints one chairperson; the chairperson allocates chiefs first (unique codes), then additionals under a chief; each exam has one chief; a bubble shares one paper and rubric.", "Exact wording of how a valuation camp is run."],
    ], widths=["14%", "52%", "34%"]))
    o.append(h2("Commit history"))
    o.append(table(["Commit", "Date", "What"], [[f"<code>{h}</code>", d, esc(s)] for h, d, s in F.commits() if "Kilo" not in s and "WhatsApp" not in s], "compact zebra", ["12%", "14%", "74%"]))
    o.append("<p class='small'>The repository also contains an unrelated earlier project (a store and admin panel) which this documentation does not cover.</p>")
    return "".join(o)


def ch_limits() -> str:
    o = [h1("Known limitations and future work")]
    o.append(h2("Limitations"))
    o.append("""<ul>
<li><b>Handwriting quality is unknown</b> for every reader (chapter 14). Plan for many answers to be flagged until a good reader is chosen.</li>
<li><b>Offline engine is weak</b> at meaning (section 7.10); it must not be used for real marks.</li>
<li><b>Deskew only corrects rotation</b> up to ±10°; no perspective correction, no cropping of the page edge or table background.</li>
<li><b>Line segmentation</b> assumes one column of horizontal lines; margin notes, overlapping lines and tables break it.</li>
<li><b>Answers are found by question number</b>. If a student does not write numbers, or writes them in a way the patterns do not match, nothing is matched and the teacher must split the text (the raw reading is shown).</li>
<li><b>Answers that span non-adjacent places</b> (continued later) are not merged by the free readers; the AI transcription prompt asks the model to merge continuations.</li>
<li><b>Drawings are not understood</b>, only found: the AI never marks them and a person does (section 7.15). Mathematical working and tables are not understood either.</li>
<li><b>English only</b> for Tesseract and the stemmer/stop-word list; TrOCR's default model is English handwriting.</li>
<li><b>One server</b>: SQLite, in-process background jobs (restart loses a running evaluation), no job queue, no horizontal scaling.</li>
<li><b>Question marks are per question</b>: sub-parts must be listed as their own questions ("2a", "2b").</li>
<li><b>.docx</b> files are not accepted; export to PDF.</li>
</ul>""")
    o.append(h2("Ideas, roughly in order of value"))
    o.append(table(["Idea", "Why", "Effort"], [
        ["Measure on real pages, tune thresholds", "Everything depends on it", "Small"],
        ["Commit the browser walkthroughs as end-to-end tests", "Protects the working flows when changing code", "Small"],
        ["Show the exam's marks distribution and reader accuracy to the chief", "Calibration across examiners", "Medium"],
        ["Second-examiner comparison: grade the same answers by two engines or two teachers and report disagreement", "A cheap, strong quality check", "Medium"],
        ["Group similar answers and let the teacher mark a group at once", "Time saving for short answers", "Medium"],
        ["Perspective correction and automatic page cropping", "Phone photos at an angle", "Medium"],
        ["Dockerfile and a deployment guide", "One-command install on any machine", "Small"],
        ["Password change and reset; HTTPS and rate limits in front of the app", "Needed before real internet exposure", "Small to medium"],
        ["Test and tune the drawing detector on real scripts; offer a cropped picture of each drawing next to its question", "The detector was only tried on generated pages", "Medium"],
        ["Hindi/Malayalam readers and prompts", "Local-language answer sheets", "Large"],
    ], widths=["48%", "37%", "15%"]))
    return "".join(o)


# ======================================================================================================================
ENV_DOC = {
    "COGRADE_AI": "Engine choice: auto, claude, gemini, openai, local",
    "COGRADE_MODEL": "Model id (required for Gemini and OpenAI-compatible; Claude defaults to Haiku 5.5)",
    "COGRADE_EFFORT": "Claude reasoning effort (low, medium, high…); empty to omit",
    "COGRADE_OPENAI_BASE_URL": "Base URL of an OpenAI-compatible server (Ollama etc.)",
    "COGRADE_OPENAI_API_KEY": "Key for that server, if it needs one",
    "ANTHROPIC_API_KEY": "Claude key; also ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_AUTH_TOKEN": "Alternative Claude credential",
    "GEMINI_API_KEY": "Gemini key (GOOGLE_API_KEY also accepted)",
    "GOOGLE_API_KEY": "Alternative name for the Gemini key",
    "COGRADE_PRICE_IN_PER_M": "USD per million input tokens, to price any model (with the OUT variable)",
    "COGRADE_PRICE_OUT_PER_M": "USD per million output tokens",
    "COGRADE_IMAGE_MAX_SIDE": "Longest side, in pixels, of images sent to an AI",
    "COGRADE_IMAGE_QUALITY": "JPEG quality of those images",
    "COGRADE_READER": "Starting handwriting reader: ai, tesseract, trocr (the admin can change it in the app)",
    "COGRADE_TROCR_MODEL": "Hugging Face id of the TrOCR model",
    "COGRADE_OCR_THRESHOLD": "Below this reading confidence a question goes to the teacher",
    "COGRADE_UNCERTAIN_FRACTION": "Share of unsure words that triggers a flag",
    "COGRADE_GRADE_REVIEW_THRESHOLD": "Below this grader confidence a mark is marked review-recommended",
    "COGRADE_MIN_PAGE_QUALITY": "Below this page score, answers read from it are flagged",
    "COGRADE_PDF_DPI": "Resolution used to render PDF pages",
    "COGRADE_MAX_UPLOAD_MB": "Largest single upload",
    "COGRADE_JWT_SECRET": "Signs login tokens. <b>Set it</b> outside local demos",
    "COGRADE_JWT_EXPIRE_MINUTES": "Login lifetime in minutes",
    "COGRADE_SECRET_KEY": "Encrypts saved API keys. <b>Set it</b> outside local demos",
    "COGRADE_DEMO_PASSWORD": "Password for the seeded demo accounts",
    "COGRADE_DATABASE_URL": "SQLAlchemy URL of the database",
    "COGRADE_DATA_DIR": "Folder for the database and uploads",
    "COGRADE_FRONTEND_DIST": "Folder of the built frontend to serve",
}


def appendices() -> str:
    o = [h1("Environment variables", "Generated by scanning the source for every variable the program reads.", appendix=True, newpage=True)]
    rows = []
    for name, default, where in F.env_vars():
        d = default.strip().replace("f\"sqlite:///{DATA_DIR / 'cograde.db'}\"", "sqlite file in the data folder")
        d = d.strip('"') or "–"
        if d.startswith("BASE_DIR"):
            d = "a folder next to the code"
        rows.append([f"<code>{name}</code>", f"<code>{esc(d)}</code>" if d != "–" else "–", ENV_DOC.get(name, ""), f"<span class='small'>{where}</span>"])
    o.append(table(["Variable", "Default", "Meaning", "Read in"], rows, "compact zebra", ["27%", "17%", "38%", "18%"]))

    o.append(h1("Test index", "Every automated test, by file.", appendix=True))
    names = F.test_names()
    for k, v in names.items():
        o.append(f"<h3>{k} ({len(v)})</h3><div class='cols2'>" + "".join(f"<div><code>{esc(n[5:])}</code></div>" for n in v) + "</div>")

    o.append(h1("Glossary", appendix=True))
    o.append(table(["Term", "Meaning"], [
        ["Bubble", "A chief, the additionals allocated to them, and the exams assigned to that chief. Defines who can read what."],
        ["Chairperson", "The one teacher appointed by the admin to run the camp's set-up. Read-only on marks."],
        ["Chief / additional", "Allocations of teachers: the chief prepares and approves the paper's rubric and reviews; additionals mark their own sheets."],
        ["Rubric", "Per question, a list of criteria with marks, ideas and keywords. Must sum to the question's marks and be approved before marking."],
        ["Flag / flagged", "A question the system will not auto-grade, with plain reasons, because the reading was unsafe."],
        ["Review recommended", "A question that was graded but carries a warning (low confidence, or evidence not found)."],
        ["Verified", "A person has accepted or entered the final mark for a question."],
        ["Approved sheet", "A chief has confirmed the sheet; edits by the examiner are locked."],
        ["Guardrails", "Deterministic code that checks and corrects the AI's output."],
        ["TF-IDF", "A way of turning text into numbers that gives rare, informative words more weight than common ones; cosine similarity then measures how alike two texts are."],
        ["Character n-gram", "A run of 3 to 5 characters. Comparing these instead of whole words tolerates misspellings and word endings."],
        ["Deskew", "Rotating a tilted page until the lines of text are horizontal."],
        ["CLAHE", "Local contrast enhancement that brightens faint writing without washing out the rest of the page."],
        ["WER / CER", "Word / character error rate: edit distance to the true text divided by its length. Lower is better."],
        ["Prompt injection", "Text in the input (for example the student's answer) that tries to give the AI new instructions."],
        ["Structured output", "Forcing a model's reply to follow a JSON schema."],
        ["JWT", "JSON Web Token: the signed login token sent with every request."],
        ["Fernet", "A standard recipe for authenticated symmetric encryption, used for stored API keys."],
        ["OpenAI-compatible", "An API that copies the OpenAI chat-completions format; many vendors and local servers offer one."],
    ], "zebra", ["22%", "78%"]))
    return "".join(o)
