# CoGrade

AI-assisted evaluation of handwritten answer sheets. **The AI suggests. The teacher decides.**

Built for an exam valuation camp. Everyone is a teacher except the admin. The admin appoints one teacher as chairperson, the chairperson allocates chiefs and additionals, and each chief with their additionals forms a bubble that shares one question paper, answer key and rubric. A rubric is built from the question paper and syllabus, the chief approves it, and only then are answer sheets read and marked by the additionals. Anything the AI cannot read safely goes to a person instead of being guessed.

## Run it

```bash
# 1. backend (Python 3.10+)
cd cograde/backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m app.seed --reset          # demo camp, password cograde123 (accounts are listed when it finishes)
uvicorn app.main:app --port 8000

# 2. frontend (Node 20+)
cd ../frontend
npm install
VITE_DEMO_LOGINS=1 npm run build    # backend then serves it at http://localhost:8000
# or, for development: npm run dev  -> http://localhost:5173 (proxies /api to :8000)
```

Try it with the files in `backend/samples/` (a question paper, syllabus and two student answer sheets). Sign in as `admin@cograde.test`, `meera@` (chairperson), `rajan@` (CHIEF-001), `anupama@` (additional under Rajan), `suresh@` (not allocated yet)… all `@cograde.test`; you can also sign in with a staff ID such as `TCH-0005`. The seed creates ten teachers, as in the design: one chairperson, three chiefs, four additionals and two still in the pool.

**Choose the AI engine** (set before starting the backend). With nothing set, CoGrade runs an *offline baseline* so the whole workflow still works. The top bar always shows which engine is active.

```bash
# Claude (default model is the cheapest current one, Haiku 5.5)
export ANTHROPIC_API_KEY=...

# Gemini (any Flash / Flash-Lite model id from Google's model list)
export COGRADE_AI=gemini GEMINI_API_KEY=... COGRADE_MODEL=<model id>

# A local model through Ollama (or OpenRouter, Together... any OpenAI-compatible endpoint)
export COGRADE_AI=openai COGRADE_OPENAI_BASE_URL=http://localhost:11434/v1 COGRADE_MODEL=<vision model>
```

| Setting (env var) | Default | Meaning |
| --- | --- | --- |
| `COGRADE_AI` | `auto` | `auto` (first configured of Claude, Gemini, OpenAI-compatible), or force `claude`, `gemini`, `openai`, `local` |
| `COGRADE_MODEL` | Haiku 5.5 for Claude; **required** for Gemini and OpenAI-compatible | Model id (ids change, so copy one from the provider's list) |
| `COGRADE_EFFORT` | `medium` | Claude reasoning effort; `low` is cheaper, `""` omits it (needed for older Claude models) |
| `COGRADE_IMAGE_MAX_SIDE` | `1600` | Pages are downscaled to this many pixels before sending; smaller means fewer image tokens |
| `COGRADE_PRICE_IN_PER_M`, `COGRADE_PRICE_OUT_PER_M` | built in for Claude | USD per million tokens, so the app can show a cost for any other model |
| `COGRADE_OCR_THRESHOLD` | `0.75` | Below this reading confidence a question is sent to the teacher |
| `COGRADE_UNCERTAIN_FRACTION` | `0.05` | Share of unsure words that triggers a flag |
| `COGRADE_JWT_SECRET` | dev value | **Set this** outside local demos |
| `COGRADE_READER` | `ai` | Starting handwriting reader: `ai`, `tesseract` or `trocr`. The admin can change it in the app |
| `COGRADE_TROCR_MODEL` | `microsoft/trocr-base-handwritten` | Which TrOCR model to load |
| `COGRADE_DEMO_PASSWORD` | – | Password for the seeded demo accounts (same as `seed --password`) |
| `COGRADE_SECRET_KEY` | the JWT secret | **Set this** outside local demos. Encrypts the API keys people save in the app. If it changes, saved keys cannot be read and their owners enter them again |

Tests: `cd backend && pytest` (121 tests). Frontend: `npm run typecheck`.

## AI keys in the app

Nobody has to touch environment variables. Under **AI engine** in the menu:

- **A teacher** (a chief or an additional) saves their own key for **Claude, Gemini or ChatGPT**, picks a model, and can replace it with another provider's key or remove it at any time. "Check key and load models" asks the provider which models the key can use, so nobody has to guess a model name, and tells them plainly if the key is rejected.
- **The admin** can save a **camp default** for everyone who has no key of their own, and is the only one who can point at a **custom server** (for example a local model in Ollama), because a server address chosen by a teacher could be used to make this server call internal systems.

Whose key is used (first match wins): **the person doing the work** (a chief's paper and rubric, an additional's valuation, a chief's re-mark), then the **camp default**, then the server's environment settings, then the **offline baseline**. The top bar always says which engine is in use and whose key it is. Cost is billed by the provider to whoever owns the key.

**How keys are protected.** Stored encrypted (Fernet, from `COGRADE_SECRET_KEY`); the API only ever returns the last four characters; nobody else can read them, administrators included; keys are kept out of logs and the audit trail; keys containing spaces or line breaks are refused. Pasting a key sends it to this server, so run CoGrade behind HTTPS.

**Switching engines.** Each sheet keeps the name of the engine that marked it, and "Re-evaluate" marks it again with the current one. Different engines inside one exam can mark slightly differently, so it is worth settling on one per exam.

**Cost per exam.** Every sheet records its tokens and cost. The exam also records what the chief's paper and rubric work cost. The chairperson sees the total per exam on **Results**; a chief sees their exam's total; an additional sees only their own sheets.

## Reading handwriting: free readers

Handwriting can be read by the **AI model** (best on messy writing, costs a few cents per sheet) or by a **free reader on the server**. The admin picks one on the **AI engine** page. A free reader plus the built-in marking costs nothing at all; a free reader plus an AI key sends the AI only the text, which is cheaper than sending images.

| Reader | Install | Good at | Status in this build |
| --- | --- | --- | --- |
| **Tesseract** | `sudo apt install tesseract-ocr` (Linux), `brew install tesseract` (Mac), Windows installer from the Tesseract project | Printed and very neat writing. Fast | Run for real in the tests, including a tilted, shaded, noisy photo of printed text, which it read perfectly |
| **TrOCR** | `pip install torch transformers`. The first use downloads about 1 GB from huggingface.co | Handwriting (it is a handwriting model), one line at a time | The line cutting is tested. **The real model could not be downloaded where I built this**, so the model call is written from its documentation and untested. You will be the first to run it |

**Be clear about what is proven.** None of this has been tested on real handwriting; the test pages are computer-drawn text. Free readers are known to be weak on handwriting, so expect many answers to be sent to teachers. Run the comparison below on your own pages before you decide.

Safety rules apply whatever reads the page: unsure words are marked, and low confidence, unreadable words or too many unsure words send the question to the teacher with no AI marks. Because OCR can be confidently wrong, text full of non-words also loses trust. One unsure word in a short answer is already enough to flag it; tune that with `COGRADE_UNCERTAIN_FRACTION`. The teacher sees the scan beside the reading, and a "Raw reading of the scan" panel shows exactly what the reader produced.

**Answers must carry their question numbers** (Q1, 2., Ans 3...). A free reader only produces text, so that is how it tells which answer is which. If it finds text but no numbers, every question is flagged with that reason and the raw reading is shown.

**Compare readers on your own pages.** Put each page in a folder as an image or PDF with a typed copy of what it says beside it (`page1.jpg` + `page1.txt`), then:

```bash
cd cograde/backend
python -m app.bench --pages ./my-pages --readers tesseract,trocr,ai --out report.md
python -m app.bench --demo          # a quick check that the tool works, on generated printed pages
```

It reports word error rate, character error rate, seconds per page, how often the reader doubted itself, and AI cost, for each reader. Use pages from several different writers, and include the messy ones. The `ai` reader uses your `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` (+ `COGRADE_MODEL`).

## Put it online for free (your laptop + a tunnel)

CoGrade runs on your laptop. A **Cloudflare Quick Tunnel** gives it a public https address you can open from your phone, with no account, domain or payment. Cloudflare describes quick tunnels as for testing: no uptime guarantee and a limit of 200 concurrent requests ([docs](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)). That is plenty for a demo. It only works while your laptop is on and the command is running, and the address changes each time. I could not run `cloudflared` where I built this, so these steps follow Cloudflare's documentation and are untested by me.

**Before you share any link (this matters, because strangers could reach it):**

1. Seed with your own password: `python -m app.seed --reset --password 'a-long-password-only-you-know'`. The default `cograde123` is public. CoGrade warns at startup if you forget.
2. Build the website **without** the demo login buttons: `npm run build` (not `VITE_DEMO_LOGINS=1`).
3. Set two long random secrets before starting the server (for example `python -c "import secrets; print(secrets.token_urlsafe(48))"`): `COGRADE_JWT_SECRET` and `COGRADE_SECRET_KEY`.
4. Start the server: `uvicorn app.main:app --port 8000`.
5. In another terminal: `cloudflared tunnel --url http://localhost:8000`. It prints an `https://....trycloudflare.com` address. Open that on your phone. Press Ctrl-C to stop sharing.
6. Use sample sheets from people who agreed, not real students' sheets. Repeated wrong passwords lock an account for five minutes, but a strong password is still your main protection.

**Always-on hosting is harder to get for free.** Render's free tier loses its files (and your SQLite database) on redeploy and sleeps when idle ([source](https://flaviocopes.com/hosting-free-tiers/)). Oracle Cloud's Always Free server stays on, but signing up needs a credit card and phone number (it is not charged unless you upgrade) and free capacity is sometimes unavailable ([Oracle](https://docs.oracle.com/iaas/Content/FreeTier/freetier.htm)). I have not set up either.

## Running it cheaply

The AI bill is tokens: page images dominate, and each sheet is one reading request plus one small marking request per question. Questions flagged as unreadable are never sent for marking, so messy sheets cost less. **The app records the real tokens and cost of every sheet** (shown on the review page and, as a total, on the Results tab), so use those numbers rather than the estimate below.

Rough cost per 8-page sheet with about 5 questions, **assuming ~26k input and ~8k output tokens** (an estimate, not a measurement; Gemini counts image tokens differently, so its real figure may be lower):

| Model | Price per million tokens (in / out) | About, per sheet | About, per 1,000 sheets |
| --- | --- | --- | --- |
| Claude Haiku 5.5 (default) | $0.10 / $0.50 | $0.007 | $7 |
| Gemini Flash-Lite 3.1 | $0.25 / $1.50 (Google's page, check it is current) | $0.019 | $19 |
| Claude Sonnet 5.5 | $2 / $10 | $0.13 | $130 |
| Claude Opus 5.5 | $4 / $20 | $0.26 | $260 |

Cheaper models can read and mark worse. **Nobody has measured CoGrade's accuracy on real scripts yet**, and a cheap model that reads poorly makes more questions go to teachers, which costs teacher time instead. Try the cheapest option on 10-20 real sheets first and compare with teacher marks.

**Free options, and their catch**
- **Gemini free tier:** costs nothing, but Google's terms for unpaid use say prompts may be used to improve its products and read by human reviewers, and advise against sending personal data. Scripts carry names and roll numbers, so use the free tier only with practice or dummy sheets, and the paid tier (no training on your data, per those terms) for real ones. Free tiers also have tight request limits; CoGrade retries with backoff but a big batch will be slow. See [Gemini API terms](https://ai.google.dev/gemini-api/terms) and [pricing](https://ai.google.dev/gemini-api/docs/pricing).
- **A local vision model** (for example Qwen3-VL-8B through Ollama): no per-sheet cost and the scans never leave your machine, but it needs a GPU, and I have not run one here. One informal test reported roughly 5% word error ([benchmark roundup](https://www.docsumo.com/blog/best-ocr-models), [OmniHandwritingOCR](https://arxiv.org/pdf/2608.18586)); treat that as a hint, not a guarantee.

**Why not TrOCR or PaddleOCR, or an OCR of our own?** TrOCR reads one text line at a time, so a full page needs a separate line detector first ([discussion](https://discuss.huggingface.co/t/handwriting-recognition-cant-recognize-multiline-words/39422)). On one 183-page handwriting benchmark, TrOCR was the best free option at 64.3% F1 and PaddleOCR's recogniser found only about half of the handwritten words ([ScanPilot benchmark](https://github.com/ScanPilot/handwriting-ocr-benchmark)). If a third or more of the words are wrong, most questions would be flagged to teachers and the system would save no time. Training your own would need thousands of labelled lines of your students' handwriting. Cheap vision LLMs read whole pages directly and are the better first step; a local OCR is worth adding later only as a second opinion on confidence.

Not built yet: Anthropic's and Google's batch APIs (about half price, for work that can wait hours).

## Who can do what

Everyone except the admin is a teacher with a unique staff ID (like `TCH-0005`), shown wherever they are named and usable to sign in. **Chairperson, chief and additional are roles given to teachers**, one role each: the admin appoints the chairperson, and the chairperson allocates the rest. Each chief gets a unique code (`CHIEF-001`, `CHIEF-002`...).

| | Admin | Chairperson | Chief | Additional |
| --- | --- | --- | --- | --- |
| Add teacher accounts; appoint the chairperson | yes (only this) | – | – | – |
| Create departments, classes, subjects | – | yes | – | – |
| Allocate chiefs, then additionals under a chief | – | yes | – | – |
| Create exams: class, subject, semester, start and end dates, unique name and paper number, and the chief | – | yes | – | – |
| Upload question paper and syllabus; generate, edit, approve the one rubric | – | – | yes, for their exams | – |
| Read the paper, answer key and rubric | – | all | their exams | their chief's exams |
| Upload and valuate answer sheets | – | – | – | yes |
| See answer sheets and marks | none | all, sectioned by department and class | the whole bubble | their own sheets only |
| Edit answers and marks | – | – (read-only) | the bubble's sheets; approving a sheet is optional | their own sheets, until the chief approves |

Every check lives in `backend/app/access.py` and is enforced on the server, not just hidden in the UI. To change a rule, change that one file.

## The workflow

1. **Admin** adds the teachers and appoints one as chairperson. (Chiefs and additionals cannot be chairperson.)
2. **Chairperson** sets up departments, classes and subjects. On the **Team** page the order is fixed: first make some teachers **chiefs** (each gets a unique code), then make the rest **additionals**. "Make additional" opens a pop-up listing the chiefs, and the additional goes under the one you pick.
3. **Chairperson** creates each exam: class, subject, semester, start and end dates, a unique name and paper number, and which chief runs it. One chief per exam; each exam is one subject's paper, so an examination with several subjects is several exams, one chief each.
4. **Chief** uploads the question paper and syllabus (PDF, image or text). Questions and marks are read out for correction. The chief generates **one rubric** (or uploads their own: JSON/CSV, or a marking scheme the AI structures), edits it and **approves it**. Until approval the server refuses answer sheets. Everyone in the bubble can read all of it.
5. **Additionals** upload their own answer sheets (single, batch where the file name is the roll number, or typed). Each sheet is cleaned, read, checked and marked. Unreadable questions get no AI marks. The additional fixes the text, re-marks or enters marks, and verifies each question.
6. **Chief** can read and edit any sheet in the bubble, and may pick a random sheet to review (or none). Marks an additional has verified can be changed, with a reason, and the original is kept. **Approving a sheet** is optional and locks it; the chief can reopen it.
7. **Chairperson** sees every student's result, read-only, sectioned by department and class (for example Computer Science: BSc CS and BCA; Commerce: BCom CA and BCom Finance), with who valuated each sheet and who approved it. Totals appear only when every question is verified.

## What actually runs (algorithms)

| Stage | Technique | Where |
| --- | --- | --- |
| PDF to pages | PyMuPDF render at 200 dpi; detects a real text layer (typed PDFs skip handwriting reading) | `ai/documents.py` |
| Scan cleanup | OpenCV: grayscale, **deskew** by projection-profile search (±10°), **shadow removal** by dividing out a blurred background, median denoise, CLAHE contrast. Deliberately not binarised, because vision models read grey handwriting better than broken thresholded strokes | `ai/documents.py` |
| Scan quality score | Laplacian-variance sharpness, contrast, ink coverage; flags blurry, faint, dark or blank pages. Very poor pages flag the answers read from them | `ai/documents.py`, `evaluator.py` |
| Question + rubric extraction | Claude vision with schema-constrained JSON output. Marks are rescaled in code so criteria always sum to the question's marks | `ai/claude_provider.py`, `rubric.py` |
| Handwriting reading | A vision LLM (Claude, Gemini or any OpenAI-compatible model), instructed to transcribe **verbatim**, mark unsure words `[?word?]`, unreadable text `[illegible]`, and report a per-answer confidence | `ai/claude_provider.py` |
| **Safety gate (never guess)** | Deterministic rules: any `[illegible]`, too many unsure words, reading confidence below the threshold, or no answer found means the question is flagged, receives **no AI marks**, and the AI is not even asked to grade it | `ai/grading.py` `decide_flags` |
| **Meaning-based marking** | The LLM scores each rubric criterion separately (0.5 steps) by meaning. Keywords in the rubric are hints, not requirements. Spelling is not penalised. Each mark carries a verbatim quote as evidence and a one-line reason | `ai/claude_provider.py` |
| **Guardrails on the AI** | Totals are computed in code, never by the model. Marks are clamped to each criterion's maximum. A mark whose evidence quote is **not found in the student's answer** is flagged for review and its confidence capped. Low overall confidence recommends review. Student text is delimited and declared to be data, so "give me full marks" written on a sheet is ignored | `ai/grading.py`, `ai/claude_provider.py` |
| Offline baseline engine | Syllabus section chosen by TF-IDF cosine, key sentences become criteria. Marking uses character n-gram TF-IDF similarity plus fuzzy stemmed keyword coverage | `ai/local_provider.py` |
| Human-in-the-loop | Per-question verify / re-open, teacher notes, an append-only audit log of rubric approvals, verifications and uploads | `routers/`, `models.AuditLog` |
| Access control | JWT (HS256), bcrypt, server-side role scoping | `security.py`, `access.py` |

**Differences from the project deck, on purpose:**
- **Handwriting reading uses a vision LLM, not TrOCR/PaddleOCR** (see "Why not TrOCR or PaddleOCR" above). An LLM's confidence is *self-reported*, which is less reliable than OCR probabilities. That is why the gate also uses the unsure-word markers, a conservative threshold and the scan-quality score. A local OCR line-confidence second opinion is a sensible next addition.
- **Database is SQLite** as planned; the code uses SQLAlchemy, so Postgres is a one-line change.

## How CoGrade compares with what exists

Findings come from vendor pages and papers found while building this; vendor claims are marketing and unverified.

| Product / work | What it does | Source |
| --- | --- | --- |
| **Gradescope** (Turnitin) | Reads handwriting on fixed-template exams, **groups similar answers** so one rubric click grades many, rubric edits recalculate all students. Per the official guide it works on fixed-template PDFs only | [Gradescope guide](https://guides.gradescope.com/hc/en-us/articles/24838908062093) |
| **Eklavvya** | University on-screen marking with OCR, a rubric builder with step marks and alternative answers, **calibration on a 20-25% sample** of teacher-marked scripts, QR identity masking, audit trail, English and Hindi. Reports ~95% AI-human agreement without naming the study | [Eklavvya](https://www.eklavvya.com/ai-answer-sheet-checking/) |
| **GoGrade AI**, **CoGrader** | Upload paper, key/rubric and scans; question-wise marks, feedback, teacher override. CoGrader is essay-focused | [GoGrade](https://www.producthunt.com/products/gograde-ai), [CoGrader](https://cograder.com/) |
| **Pensieve Grader** (research) | Handwritten STEM grading with a **per-transcription confidence level** shown to the grader | [arXiv 2507.01431](https://arxiv.org/html/2507.01431v1) |
| **IIT Bombay study** | AI-assisted (not automatic) grading cut grading time about 31% per response | [arXiv 2408.12870](https://arxiv.org/pdf/2408.12870) |
| **ETH Zürich calculus study** | Unfiltered AI-TA agreement was moderate; strict confidence filtering reached human-level accuracy but left roughly 70% of items to humans | [arXiv 2510.05162](https://arxiv.org/pdf/2510.05162) |
| Student projects (e.g. VIT Chennai) | TrOCR/Gemini transcription plus RAG grading; R² 0.59 | [GitHub](https://github.com/hannahgracelynesam-code/descriptive-answer-evaluator) |

**Are we the same?** The core pipeline (handwriting OCR, then LLM scoring against a rubric, then teacher review) is the same pattern everyone uses. The algorithms are not a research novelty, and confidence-based review already exists (Pensieve). What CoGrade does differently is the *workflow and the safety stance*:

1. **Rubric derived from question paper + syllabus, with a hard approval gate.** The server refuses to mark anything until a teacher approves; marks must add up; the rubric version is recorded per answer. In the material I found, the products above expect the teacher to supply the rubric or answer key (I did not find a syllabus-driven rubric generator with a mandatory approval step, but I could not inspect their products directly).
2. **Never-guess policy.** An unreadable answer gets *no AI marks at all* and the AI is not called on it, instead of a low-confidence guess to be corrected later.
3. **Checked AI output.** Evidence quotes must exist in the student's text, totals are computed in code, and injected instructions in a sheet are ignored.
4. **A camp hierarchy built in.** Chairperson (read-only on marks), chiefs who prepare the rubric and review, additionals who valuate their own sheets, in bubbles, with an audit trail of who changed what.

**What the established tools have that CoGrade does not (yet):** answer grouping (Gradescope), calibration from a teacher-marked sample (Eklavvya), blind/anonymous marking, regional-language handwriting, moderation and re-evaluation workflows, per-question analytics, LMS integration, maths handling, grading of diagrams (CoGrade only finds drawings and hands them to the teacher), and any published accuracy number. Treat CoGrade's accuracy as **unmeasured** until it is run on real scripts and compared with teacher marks.

## Deploy on Railway (a real URL you can open on a phone)

The repo has a `Dockerfile` (builds the React app, installs Tesseract, serves everything from one container), `deploy/start.sh` and `railway.json`. Netlify cannot host CoGrade: it runs only short serverless functions and static files, while CoGrade needs a long-running server, a database file and uploaded images on disk.

1. On railway.com choose **New Project, Deploy from GitHub repo**, pick this repository and the branch you want. In the service's **Settings, Source**, set **Root Directory** to `cograde` (the repository also holds an unrelated store project).
2. **Variables** (all three are required; the container refuses to start without them):
   - `COGRADE_JWT_SECRET` and `COGRADE_SECRET_KEY`: two long random strings, for example `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Do not change `COGRADE_SECRET_KEY` later, or saved AI keys can no longer be read.
   - `COGRADE_DEMO_PASSWORD`: the password for all ten demo accounts (8 to 72 characters). The public default `cograde123` is never used here.
   - Optional: `COGRADE_READER=tesseract` for the free reader, or an AI key (`GEMINI_API_KEY` with `COGRADE_AI=gemini` and `COGRADE_MODEL=<model id>`, or `ANTHROPIC_API_KEY`). Keys can also be saved later in the app under AI engine.
3. **Add a Volume** to the service and mount it at `/data`. Without it, the database and every uploaded page are erased on each deploy.
4. **Settings, Networking, Generate Domain**, then open the address on your phone and sign in with `meera@cograde.test` (or any seeded email) and your `COGRADE_DEMO_PASSWORD`. Demo login buttons are off in this build, so type the email.

Notes: run one instance only (SQLite). Railway's free trial credit and volume size are small and change over time, so check railway.com/pricing. A public URL means anyone who finds it can try to sign in, so keep the password strong and use sample sheets, not real students' work.

## Drawings and diagrams

OCR returns text only, and AI models are unreliable at judging hand-drawn diagrams, so CoGrade does not mark drawings. It makes sure a person does:

- **Rubric:** a criterion is a drawing when the chief ticks *A drawing: the examiner marks this* in the rubric editor, or, with no tick, when its label or description says diagram, draw, sketch, flowchart, schematic or illustrate. The AI is never given those criteria. It marks the written criteria only and the answer carries a warning ("covers the written part only"). If the whole question is a drawing, the AI is not called.
- **Reading:** a vision model writes `[diagram: ...]` where something is drawn. For Tesseract and TrOCR, an OpenCV detector (`detect_drawings`) finds the drawing, drops the garbage the reader made of its labels and writes `[diagram]` instead.
- **Review screen:** the drawing is outlined on the cleaned scan, shown as a chip in the answer, and listed as "You mark · up to N" in the criteria table. The marks box starts empty, and these answers are skipped by "accept clean AI marks".

## Known limits

- **No AI engine has been run against a real provider in this build.** The Claude engine is tested against a fake client. The OpenAI-compatible engine (Gemini, Ollama) is tested with mocked responses and also end to end over real HTTP against a local fake model server, which proves the plumbing, the flagging and the cost tracking. "Meaning, not keywords" and real handwriting quality are unverified until you try a real model on real sheets. The Gemini preset also assumes Google's OpenAI-compatible endpoint behaves as documented; if it rejects JSON mode, CoGrade retries without it.
- The offline baseline cannot read handwriting and does not understand paraphrase (a rich paraphrased answer tied a thin one on one sample question). It exists so the workflow runs without a key.
- "Accept clean AI marks" is one click for a whole sheet, including the offline engine's marks. Teachers should skim first.
- Saving keys through the app is tested with mocked provider responses and a local fake model server. The real Claude, Gemini and OpenAI endpoints have not been called. The model listing and the fallbacks for models that reject certain parameters follow the providers' documented behaviour but are unproven against the live services.
- Handwriting reading is unproven on real handwriting for every reader, the AI ones included. Free readers need answers labelled with question numbers.
- No "answer any N of M" questions or sub-part grouping beyond separate numbered parts.
- **Drawings are found and shown, never marked** (see below). The drawing detector was tuned on generated pages only; it can miss a small or purely curved drawing, and it has not seen real student drawings.
- Files live on local disk. Evaluation runs in-process background tasks, which is fine for a department but not for a whole university.
- Demo logins are shown only in dev or when built with `VITE_DEMO_LOGINS=1`. Change the seeded passwords and `COGRADE_JWT_SECRET` before real use.
