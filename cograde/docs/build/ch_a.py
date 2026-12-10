"""Cover, overview, set-up, architecture, access control, data model, workflow."""
from __future__ import annotations

from datetime import date

from . import diagrams as D
from . import facts as F
from .helpers import c, callout, esc, h1, h2, listing, snippet, table


def cover() -> str:
    sha, branch = F.git("rev-parse", "--short", "HEAD"), F.git("rev-parse", "--abbrev-ref", "HEAD")
    mark = ('<svg class="mark" viewBox="0 0 200 200" fill="none" stroke="#4863b3" stroke-width="1.4">'
            '<rect x="30" y="20" width="110" height="150" rx="8"/><line x1="48" y1="52" x2="122" y2="52"/><line x1="48" y1="72" x2="122" y2="72"/>'
            '<line x1="48" y1="92" x2="104" y2="92"/><line x1="48" y1="112" x2="118" y2="112"/><line x1="48" y1="132" x2="90" y2="132"/>'
            '<circle cx="142" cy="136" r="34" stroke="#7d97e3"/><path d="M126 136 l11 12 l22 -26" stroke="#9db4ee" stroke-width="3"/></svg>')
    return f"""
<section class="cover">{mark}
  <div class="brand">Team No. 2 · Mini project</div>
  <h1>CoGrade</h1>
  <div class="sub">AI-assisted evaluation of handwritten answer sheets. Technical documentation: how it is built, how every algorithm works, and what has and has not been proven.</div>
  <div class="tag">For team members · not a presentation</div>
  <div class="meta">
    <div><span>Project guide</span><b>Anupama M</b></div>
    <div><span>Code version</span><b>{esc(sha)} · {esc(branch)}</b></div>
    <div><span>Document date</span><b>{date.today().strftime('%d %B %Y')}</b></div>
  </div>
</section>"""


def ch_overview() -> str:
    bl, fl = F.backend_loc(), F.frontend_loc()
    names = F.test_names()
    n_funcs = sum(len(v) for v in names.values())
    eps = F.endpoints()
    tabs = F.tables()
    out = [h1("What CoGrade is", "A web application that helps a valuation camp mark handwritten answer sheets faster, without ever letting the machine decide a mark on its own.", newpage=True)]
    out.append("""
<p>CoGrade reads a student's answer sheet, compares each answer against a <b>rubric</b> built from the question paper and the syllabus, and
<b>suggests</b> marks with the evidence it used. A teacher then confirms or changes every mark. The guiding rule, taken from the project proposal, is
<b>"the AI suggests, the teacher decides"</b>. Everything in the design follows from that rule: the system must be cheap enough for a college, honest
about what it could not read, and impossible to bypass for the people who hold the authority to decide marks.</p>""")
    out.append(f"""
<div class="tiles">
  <div class="tile"><b>{sum(bl.values()):,}</b><span>lines of backend Python ({len(bl)} files)</span></div>
  <div class="tile"><b>{sum(fl.values()):,}</b><span>lines of React + TypeScript ({len(fl)} files)</span></div>
  <div class="tile"><b>{len(eps)}</b><span>API endpoints</span></div>
  <div class="tile"><b>{len(tabs)}</b><span>database tables</span></div>
  <div class="tile"><b>121</b><span>automated test cases ({n_funcs} test functions, {F.test_loc():,} lines)</span></div>
  <div class="tile"><b>4</b><span>roles in the camp (admin, chairperson, chief, additional)</span></div>
  <div class="tile"><b>3</b><span>ways to read handwriting (AI vision, Tesseract, TrOCR)</span></div>
  <div class="tile"><b>$0</b><span>to run it end to end with the free options</span></div>
</div>""")
    out.append(h2("The problem and the idea"))
    out.append("""
<p>In a valuation camp, teachers mark hundreds of scripts by hand against a scheme of valuation. It is slow, marking varies between examiners,
and a chief examiner can only re-check a sample. The first idea was simply: <i>OCR extracts the text, a language model compares it with the answer key
conceptually</i>. That is still the core. What the project added on top of it, after several design rounds, is the part that makes it usable in a real
college rather than a demo:</p>
<ul>
<li><b>Safety first.</b> Handwriting recognition is the weakest link. If a word cannot be read with confidence the system marks it <span class="m">[?word?]</span> or
<span class="m">[illegible]</span>, and a question with too many such marks is <b>not graded at all</b>. It goes to a teacher.</li>
<li><b>Concept-based marking, with proof.</b> The grader must quote the exact words of the student that earned each mark. Code then checks that the quote really is in the answer.</li>
<li><b>Real authority structure.</b> Admin, chairperson, chief and additional examiners have different powers, enforced on the server in one file.</li>
<li><b>Cost control.</b> Hosting budget is zero. Any AI provider can be plugged in with a teacher's own key; a fully offline mode and free OCR exist so the system works with no paid service at all.</li>
</ul>""")
    out.append(h2("How to read this document"))
    out.append("""
<p>Chapters 2 to 6 explain the system's structure (set-up, architecture, who may do what, data, workflow). Chapters 7 and 8 are the heart: every algorithm,
with the <b>real code</b> from the repository next to the explanation. Code listings are cut out of the source files automatically when this PDF is built,
so what you read is exactly what is in the repository at the version shown on the cover, with the original line numbers.
Chapters 9 to 13 cover security, accuracy measurement, the API, the user interface and the tests.
Chapter 14 is the one to read before you trust anything: it separates <b>what was actually run</b> from <b>what is written but unproven</b>.</p>""")
    out.append(callout("warn", "Read this first", """
<p>CoGrade has been tested with typed answers, with computer-drawn text pages and with a fake AI server that returns canned replies. It has <b>not</b> been
tested on real student handwriting, against the real Claude, Gemini or ChatGPT services, or with the real TrOCR model. Those are the parts that decide
whether it works in a real camp, and the first thing the team should do is test them. Chapter 14 lists every gap.</p>"""))
    return "".join(out)


def ch_setup() -> str:
    out = [h1("Running it", "Everything needed to start the system on a laptop, and the settings that change its behaviour.")]
    out.append(h2("Prerequisites"))
    out.append(table(["Part", "Needs", "Notes"], [
        ["Backend", "Python 3.10 or newer (built and tested on 3.13)", "Packages come from <code>backend/requirements.txt</code>: FastAPI, SQLAlchemy, PyJWT, bcrypt, PyMuPDF, OpenCV (headless), scikit-learn, numpy, httpx, anthropic, cryptography, pytest."],
        ["Frontend", "Node 20 or newer", "React 18, TypeScript, Tailwind 3.4, Vite 5, react-router 6. Only needed to build; the backend then serves the built files."],
        ["Optional: Tesseract", "<code>apt install tesseract-ocr</code> / <code>brew install tesseract</code>", "Free handwriting/print reader on the server. Version 5.3.4 was used in testing."],
        ["Optional: TrOCR", "<code>pip install torch transformers</code>", "About 1 GB model download on first use. <b>Never run in the build environment</b> (see chapter 14)."],
    ], widths=["16%", "34%", "50%"]))
    out.append(h2("Start-up commands"))
    out.append(snippet("""# 1. backend
cd cograde/backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m app.seed --reset          # demo camp; password cograde123 unless --password is given
uvicorn app.main:app --port 8000

# 2. frontend (one-time build; the backend then serves it at http://localhost:8000)
cd ../frontend
npm install
VITE_DEMO_LOGINS=1 npm run build
# development instead:  npm run dev   -> http://localhost:5173 (Vite proxies /api to :8000)""", "bash",
                       "The seed creates ten teachers: one admin, one chairperson (meera), three chiefs, four additionals and two unallocated. Sign in with an email such as rajan@cograde.test or a staff ID such as TCH-0005."))
    out.append(h2("Choosing the AI engine"))
    out.append("""<p>With nothing configured the system runs an <b>offline baseline</b> so every workflow step still works and can be tested. The engine can be set by environment
variable (below) or, without touching the server, by each teacher or the admin inside the app (section 8.4).</p>""")
    out.append(snippet("""# Claude: default model is the cheapest current one, claude-haiku-5-5
export ANTHROPIC_API_KEY=...

# Gemini through its OpenAI-compatible endpoint (use any Flash / Flash-Lite model id from Google's list)
export COGRADE_AI=gemini GEMINI_API_KEY=... COGRADE_MODEL=<model id>

# A local model with Ollama, or OpenRouter, Together, ... any OpenAI-compatible server
export COGRADE_AI=openai COGRADE_OPENAI_BASE_URL=http://localhost:11434/v1 COGRADE_MODEL=<vision model>""", "bash"))
    out.append(callout("ok", "The full list of settings", "<p>Every environment variable the program reads, with its default and the file that reads it, is generated from the source in Appendix A.</p>"))
    out.append(h2("Where data lives"))
    out.append(table(["What", "Where", "Notes"], [
        ["Database", "<code>backend/data/cograde.db</code> (SQLite)", "Created on start. Change with <code>COGRADE_DATABASE_URL</code> or <code>COGRADE_DATA_DIR</code>."],
        ["Page images", "<code>backend/data/uploads/exam_&lt;id&gt;/sheet_&lt;id&gt;/</code>", "Original pages plus <code>proc_*</code> cleaned copies. Names are generated by the server; user-supplied names are never used on disk (<code>files.py</code>)."],
        ["Question paper pages", "<code>backend/data/uploads/exam_&lt;id&gt;/</code>", "Pages of the question paper and syllabus when they were uploaded as scans."],
    ], widths=["20%", "42%", "38%"]))
    return "".join(out)


def ch_architecture() -> str:
    bl = F.backend_loc()
    out = [h1("Architecture", "One backend process, one SQLite file, one folder of images, and a React app that the backend itself serves.")]
    out.append(D.architecture())
    out.append(h2("Design choices and why"))
    out.append(table(["Choice", "Reason"], [
        ["FastAPI + SQLAlchemy 2 + SQLite", "Matches the project proposal. SQLite means zero database set-up and a single file to back up, which suits a free, single-machine deployment. Switching to another database is a one-line URL change because all access goes through SQLAlchemy."],
        ["Backend serves the built frontend", "One process to run and one address to open. Matters for the free online option (a laptop plus a tunnel): only one port to expose. In <code>main.py</code> a catch-all route returns <code>index.html</code> for any path that is not <code>/api/...</code> or a real file, with a check that the resolved path stays inside the build folder."],
        ["JWT in the <code>Authorization</code> header", "Stateless sessions, 720-minute lifetime. The token carries only the user id and role; the user row is re-read on every request so a disabled account stops working at once."],
        ["All authorization in <code>access.py</code>", "One file decides who may do what, so changing a rule means changing one place, and tests can target it directly (25 tests)."],
        ["Background evaluation with FastAPI <code>BackgroundTasks</code>", "Marking a sheet takes seconds to minutes. The upload returns at once and the page polls. No queue server is needed. <b>Trade-off:</b> jobs live in the process, so a restart in the middle of evaluation leaves that sheet unfinished until someone presses Re-evaluate."],
        ["Provider-agnostic AI layer", "Claude, Gemini, ChatGPT or a local model can be swapped without touching the marking logic. All validation of AI output lives in one shared class (section 8.1)."],
        ["Guardrails in plain code, outside the AI", "Totals, clamping, evidence checking, and the decision \"may this answer be graded at all\" are ordinary deterministic functions that can be unit-tested and cannot be talked out of their rules by a student's text."],
    ], widths=["30%", "70%"]))
    out.append(h2("Code map"))
    rows = []
    desc = {
        "app/main.py": "App start-up, tiny migration, startup security warnings, serves the frontend",
        "app/config.py": "All environment-driven settings and thresholds",
        "app/db.py": "SQLAlchemy engine and session",
        "app/models.py": "The 11 tables",
        "app/access.py": "Role and bubble rules (every permission decision)",
        "app/security.py": "bcrypt, JWT, current-user dependency",
        "app/ids.py": "Staff IDs, chief codes, paper numbers",
        "app/vault.py": "Fernet encryption for saved API keys",
        "app/rubric.py": "Rubric cleaning, validation, CSV/JSON import",
        "app/serializers.py": "Database rows to JSON, with permission flags",
        "app/evaluator.py": "Background pipeline for one answer sheet",
        "app/files.py": "File storage with server-made names only",
        "app/seed.py": "Demo camp of ten teachers and sample exam",
        "app/bench.py": "Command-line reader comparison (WER / CER)",
        "app/ai/__init__.py": "Engine selection and key-based providers",
        "app/ai/types.py": "Shared dataclasses and the Provider protocol",
        "app/ai/documents.py": "PDF/image loading, OpenCV clean-up, quality score",
        "app/ai/textutil.py": "Tokens, stems, markers, mark splitting, answer splitting",
        "app/ai/readers.py": "Tesseract, TrOCR, AI reader; markers; per-question confidence",
        "app/ai/grading.py": "Safety gate and grade guardrails",
        "app/ai/llm.py": "Shared LLM logic: prompts to results, validation, retry",
        "app/ai/prompts.py": "System prompts and JSON schemas",
        "app/ai/claude_provider.py": "Anthropic API engine",
        "app/ai/openai_compat.py": "Gemini / ChatGPT / Ollama engine with retries",
        "app/ai/local_provider.py": "Offline baseline engine (TF-IDF + keywords)",
        "app/ai/usage.py": "Token and cost accounting",
        "app/ai/metrics.py": "Edit distance, WER, CER",
        "app/routers/auth.py": "Login, current user, system status",
        "app/routers/org.py": "Departments, programs, subjects, teachers",
        "app/routers/camp.py": "Chief / additional allocation",
        "app/routers/exams.py": "Exams, question paper, rubric",
        "app/routers/sheets.py": "Sheets, answers, recheck, results, dashboard",
        "app/routers/ai_settings.py": "Saved API keys and reader choice",
    }
    for path, n in bl.items():
        if path.endswith("__init__.py") and n == 0:
            continue
        rows.append([f"<code>{path}</code>", str(n), desc.get(path, "")])
    out.append(table(["File", "Lines", "Responsibility"], rows, "compact zebra", ["34%", "8%", "58%"]))
    out.append(f"<p class='small'>Total backend: {sum(bl.values()):,} lines. Tests: {F.test_loc():,} lines in <code>backend/tests/</code>. Frontend: {sum(F.frontend_loc().values()):,} lines in <code>frontend/src/</code>.</p>")
    out.append(h2("One request, end to end"))
    out.append("""<p>Take "a teacher opens a sheet". The browser calls <code>GET /api/sheets/42</code> with the JWT. <code>current_user</code> (security.py) decodes the token and loads the user.
The router calls <code>require_sheet_read</code> (access.py), which checks the user's bubble against the exam's chief and the sheet's uploader, and answers 403 with a plain-language reason if not.
The serializer then builds the JSON, adding a <code>caps</code> object (<code>can_edit</code>, <code>can_recheck</code>) so the interface can hide buttons. The interface never decides permission; it only hides buttons.
Every later action repeats the check on the server.</p>""")
    return "".join(out)


def ch_access() -> str:
    out = [h1("Roles and access control", "Who may do what, and how that is enforced in one file.")]
    out.append(D.roles())
    out.append(h2("The four roles"))
    out.append("""<p>At account level there are only three kinds: <code>admin</code>, <code>chairman</code> and <code>teacher</code>. <i>Chief</i> and <i>additional</i> are not account types; they are
<b>allocations</b> (<code>users.camp_role</code>) that the chairperson gives to teachers. That is why the same person can be moved from additional to chief by changing one row, and why the admin never sees exam data.</p>""")
    out.append(table(["Role", "Question paper & rubric", "Answer sheets", "Marks"], [
        ["<b>Admin</b><br><span class='small'>the tech person</span>", "None. Accounts only.", "None.", "None."],
        ["<b>Chairperson</b><br><span class='small'>one teacher, appointed by admin</span>", "Creates classes, subjects and exams; read-only on papers and rubrics.", "Sees every sheet, sectioned by department and class.", "View only."],
        ["<b>Chief</b><br><span class='small'>CHIEF-001, 002 …</span>", "Uploads paper and syllabus, builds and approves the one rubric for their exam.", "Reads and edits every sheet in their bubble.", "May change an additional's verified marks (reason required, original kept); may approve a sheet (locks it)."],
        ["<b>Additional</b><br><span class='small'>under one chief</span>", "Reads the paper and rubric of their chief's exams.", "Uploads and evaluates only their own sheets.", "Edits their own until the chief approves."],
    ], widths=["22%", "28%", "25%", "25%"]))
    out.append(h2("The bubble model in code"))
    out.append("""<p>A <b>bubble</b> is a chief, the additionals allocated to that chief, and the exams assigned to that chief. Everything in access.py reduces to one question:
<i>which chief's bubble is this person in, and is it the same bubble as the exam?</i></p>""")
    out.append(listing("access.py", ["bubble_chief_id", "exam_role", "valuer_scope"], caption="The three functions every other rule is built from."))
    out.append("""<p>On top of those, small <code>require_*</code> functions express each permission. Each one raises HTTP 403 with a sentence a teacher can understand ("Only the chief of this exam prepares the question paper and rubric").</p>""")
    out.append(listing("access.py", ["require_prepare", "require_sheet_valuer", "require_sheet_editor"], caption="Who may prepare a paper, and who may edit a sheet. Note the lock: once a chief has approved a sheet, nobody can edit it until it is reopened."))
    out.append(listing("access.py", ["exam_caps", "sheet_caps"], caption="Capability flags sent to the interface so it can hide buttons. The server still enforces every action."))
    out.append(h2("Identity: staff IDs, passwords and tokens"))
    out.append("""<ul>
<li><b>Staff IDs and codes</b> (<code>ids.py</code>): people get <code>TCH-0001…</code>, the admin <code>ADM-0001</code>, the chairperson <code>CHM-0001</code>; chiefs get <code>CHIEF-001…</code> in the order they are allocated; papers get <code>QP-0001…</code>. Each generator reads the highest existing number and adds one. Uniqueness is also enforced by database unique indexes. Hand-typed IDs go through <code>clean_code</code> (2 to 20 characters of letters, digits and <code>- _ / .</code>).</li>
<li><b>Sign-in</b> accepts an email address <i>or</i> a staff ID. Passwords are hashed with bcrypt (truncated to the 72 bytes bcrypt supports, so long passwords never raise an error).</li>
<li><b>Tokens</b> are HS256 JWTs holding the user id, role and expiry. The user row is reloaded on every request, so a deactivated account loses access immediately.</li>
</ul>""")
    out.append(listing("security.py", ["hash_password", "verify_password", "create_token", "current_user"]))
    out.append(listing("routers/auth.py", ["_throttled", "login"], caption="Login throttling: five wrong passwords for one account within 300 seconds blocks that account for the rest of the window. Unknown user and wrong password give the same message."))
    out.append(callout("warn", "Known trade-off", "<p>The throttle is per account and kept in memory, so a restart clears it, and someone who keeps guessing can lock a real user out for a few minutes. It slows password guessing; it does not replace a strong password.</p>"))
    return "".join(out)


def ch_data() -> str:
    tabs = F.tables()
    out = [h1("Data model", "Eleven tables. The shape follows the camp: people, the exam set-up, and the student work.")]
    out.append(D.er())
    out.append(h2("Tables"))
    notes = {
        "departments": "Top of the hierarchy (e.g. Computer Science, Commerce).",
        "programs": "A class inside a department (BSc CS, BCA, BCom Finance…). Unique per (department, name).",
        "subjects": "A subject of a program for a semester.",
        "users": "Everyone who can sign in. <code>role</code> is the account type; <code>camp_role</code>, <code>chief_code</code> and <code>chief_id</code> hold the chairperson's allocation.",
        "exams": "One exam = one subject's paper. Unique title and paper number, one chief, dates, semester, the paper and syllabus text, rubric status/version/approver and the AI cost of preparing it.",
        "questions": "Questions of an exam; the approved rubric is stored here as a JSON list of criteria.",
        "answer_sheets": "One student's script for one exam (unique per exam and roll number). Holds pages, per-page quality, engine used, cost, and the chief's approval lock.",
        "answers": "One question on one sheet. Keeps the AI's suggestion and the teacher's final mark side by side, so the AI can never overwrite a human decision.",
        "audit_log": "Append-only record of who did what (verify, recheck, rubric approval, key changes, allocations).",
        "ai_settings": "Saved API keys. Scope <code>user</code> (one teacher's own) or <code>camp</code> (the admin's default). Keys encrypted; only the last four characters are ever shown.",
        "app_settings": "Camp-wide switches. Currently the chosen handwriting reader.",
    }
    out.append(table(["Table", "Columns", "Purpose"], [[f"<code>{t['name']}</code>", str(t["n"]), notes.get(t["name"], "")] for t in tabs], widths=["18%", "9%", "73%"]))
    out.append(h2("Design points worth knowing"))
    out.append("""<ul>
<li><b>AI fields and human fields are separate columns.</b> <code>answers.ai_marks</code>, <code>ai_breakdown</code>, <code>ai_confidence</code> hold what the machine said; <code>final_marks</code> is set only by a person. A re-run of the AI may rewrite the AI columns but skips any answer whose status is <code>verified</code> (evaluator.py).</li>
<li><b>The chief's change never destroys the original.</b> The first time a chief edits a verified mark, <code>original_marks</code> keeps the examiner's value, with <code>recheck_note</code>, <code>rechecked_by</code> and <code>rechecked_at</code>.</li>
<li><b>The rubric is versioned.</b> Approval increments <code>exams.rubric_version</code>; each graded answer records <code>graded_rubric_version</code>, so a mark can be traced to the rubric that produced it.</li>
<li><b>Cost is recorded where it is spent.</b> <code>answer_sheets.usage</code> and <code>exams.usage</code> are JSON with input tokens, output tokens, number of calls, cost in USD and the model. Cost is priced at the time of the work and then fixed.</li>
<li><b>JSON columns</b> (rubric, per-criterion breakdown, flag reasons, page quality) keep the schema small. The trade-off is that you cannot query inside them with plain SQL.</li>
</ul>""")
    out.append(h2("Migration without a migration tool"))
    out.append("""<p>The database changed shape several times while the roles were redesigned. Rather than adopt a migration framework for a mini project, <code>main.py</code> runs a small
forward-only step at start-up: it compares each table's columns with a list and issues <code>ALTER TABLE ... ADD COLUMN</code> for anything missing, then gives staff IDs and paper numbers to
rows that predate them and creates the unique indexes. A test (<code>test_migration.py</code>) builds an old-style database and checks it upgrades.</p>""")
    out.append(listing("main.py", ["_add_missing_columns"]))
    out.append("<p class='small'>Limits: it can only add columns. Renaming, dropping or changing a column type needs a manual change or a real tool such as Alembic.</p>")
    out.append(h2("Status values"))
    out.append(D.states())
    return "".join(out)


def ch_workflow() -> str:
    out = [h1("End-to-end workflow", "What happens, in order, from creating accounts to exporting results, and which role does each step.")]
    steps = [
        ("1", "Admin", "Creates teacher accounts (each gets a unique staff ID) and appoints <b>one</b> teacher as chairperson.", "<code>POST /api/org/teachers</code>, <code>POST /api/org/chairman</code>"),
        ("2", "Chairperson", "Creates departments, classes (programs) and subjects.", "<code>POST /api/org/departments|programs|subjects</code>"),
        ("3", "Chairperson", "Allocates <b>chiefs first</b> (each gets CHIEF-00x), then <b>additionals under a chief</b> (a pop-up lists the chiefs).", "<code>POST /api/camp/chiefs</code>, <code>POST /api/camp/additionals</code>"),
        ("4", "Chairperson", "Creates the exam: class, subject, semester, start and end dates, a unique name, a unique paper number and the chief in charge.", "<code>POST /api/exams</code>"),
        ("5", "Chief", "Uploads the question paper and syllabus (PDF, photos or typed). The system reads the questions and marks.", "<code>POST /api/exams/{id}/papers</code>"),
        ("6", "Chief", "Generates <b>one</b> rubric (AI, or offline from the syllabus) or uploads their own (JSON, CSV, or a marking-scheme file). Edits it. <b>Approves</b> it. Approval is a hard gate: no sheet can be uploaded or marked before it.", "<code>POST .../rubric/generate|upload|approve</code>, <code>PUT .../rubric</code>"),
        ("7", "Additional", "Uploads answer sheets (PDF or photos; a batch is possible), or pastes typed text. Each sheet is evaluated in the background.", "<code>POST /api/exams/{id}/sheets[/batch]</code>"),
        ("8", "System", "Cleans each page, reads the handwriting, marks unsure words, splits answers by question, applies the safety gate, grades, applies guardrails. Result: <i>suggestions</i>.", "<code>evaluator.evaluate_sheet</code>"),
        ("9", "Additional", "Opens the sheet beside the scan. Fixes any misread text, re-runs marking if needed, enters marks for flagged questions, and <b>verifies</b> each question. Can accept all untroubled AI marks in one click.", "<code>PATCH /api/answers/{id}</code>, <code>POST /api/sheets/{id}/accept-ai</code>"),
        ("10", "Chief", "Reviews sheets in the bubble (random checks are fine). May change a verified mark with a written reason (the original is kept). May <b>approve</b> a sheet, which locks it against further edits; may reopen it.", "<code>POST /api/answers/{id}/recheck</code>, <code>POST|DELETE /api/sheets/{id}/recheck</code>"),
        ("11", "Chairperson", "Sees results for every exam, sectioned by department and class, with statistics and AI cost. Cannot edit anything.", "<code>GET /api/overview/results</code>, <code>GET /api/exams/{id}/results[.csv]</code>"),
    ]
    out.append(table(["#", "Who", "What", "Endpoints"], [[a, f"<b>{b}</b>", c_, d] for a, b, c_, d in steps], "zebra", ["4%", "11%", "47%", "38%"]))
    out.append(D.pipeline())
    out.append(h2("Where a human is always in the loop"))
    out.append("""<ul>
<li>The rubric must be approved by the chief before any marking (a rubric that does not add up to the question's marks cannot be approved: <code>rubric_problems</code>).</li>
<li>No mark counts in the <i>final</i> total until a person has verified it. Suggested marks are tracked in a separate "suggested" total and never enter the final one.</li>
<li>A question the system could not read safely carries <b>no AI mark at all</b>, so there is nothing to rubber-stamp by accident.</li>
<li>"Accept all AI marks" only accepts questions that were scored <i>and</i> have no warnings; flagged and review-recommended ones are skipped.</li>
</ul>""")
    return "".join(out)
