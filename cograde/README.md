# CoGrade

AI-assisted evaluation of handwritten answer sheets. **The AI suggests. The teacher decides.**

Three roles, one workflow: a rubric is built from the question paper and syllabus, a teacher approves it, and only then are answer sheets read and marked. Anything the AI cannot read safely goes to a person instead of being guessed.

## Run it

```bash
# 1. backend (Python 3.10+)
cd cograde/backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m app.seed --reset          # demo organisation, password cograde123
uvicorn app.main:app --port 8000

# 2. frontend (Node 20+)
cd ../frontend
npm install
VITE_DEMO_LOGINS=1 npm run build    # backend then serves it at http://localhost:8000
# or, for development: npm run dev  -> http://localhost:5173 (proxies /api to :8000)
```

Try it with the files in `backend/samples/` (a question paper, syllabus and two student answer sheets).

**Enable the real AI engine:** `export ANTHROPIC_API_KEY=...` before starting the backend. Without a key CoGrade runs an *offline baseline* so the whole workflow still works. The top bar always shows which engine is active.

| Setting (env var) | Default | Meaning |
| --- | --- | --- |
| `COGRADE_AI` | `auto` | `auto` (Claude if a key is set), `claude`, or `local` |
| `COGRADE_MODEL` | `claude-opus-5-5` | Claude model used for reading and marking |
| `COGRADE_OCR_THRESHOLD` | `0.75` | Below this reading confidence a question is sent to the teacher |
| `COGRADE_UNCERTAIN_FRACTION` | `0.05` | Share of unsure words that triggers a flag |
| `COGRADE_JWT_SECRET` | dev value | **Set this** outside local demos |

Tests: `cd backend && pytest` (41 tests). Frontend: `npm run typecheck`.

## Who can do what

| | Principal / Chief | HOD | Teacher |
| --- | --- | --- | --- |
| See exams, rubrics, sheets, marks | everything | own department | own subjects (shared with the other teachers on that subject) |
| Upload papers, build/approve rubric, upload sheets, verify marks | no (view-only) | own department | own subjects |
| Create departments and HOD accounts | yes | – | – |
| Create classes, subjects, teacher accounts, assign teachers | – | own department | – |

Every check goes through `backend/app/access.py` and is enforced on the server, not just hidden in the UI. Teachers assigned to the same subject share its exams, so one of them uploads the paper and builds the rubric and the rest simply see it.

## The workflow

1. **Question paper + syllabus** (PDF, image, text or pasted). Questions and marks are read out and shown for correction.
2. **Rubric.** Generated from the questions and syllabus, or uploaded by the teacher (JSON/CSV exactly; a PDF or image marking scheme is structured by the AI), then editable.
3. **Approval gate.** The teacher approves the rubric. Marks per question must add up to the question's marks. Until then the server refuses answer-sheet uploads and marking. Editing an approved rubric requires approving again; each answer records which rubric version marked it.
4. **Answer sheets**, single or batch (file name = roll number): PDF, photos, or typed text. Cleaned, read, checked, marked.
5. **Teacher review.** Each question shows the scan next to the reading, the per-criterion marks with the quoted evidence, and why. Flagged questions have no AI marks. The teacher corrects the text and re-marks, or enters marks. Questions the AI scored without warnings can be accepted in one click; flagged ones never can.
6. **Results** per exam, exportable as CSV. A sheet's total is shown only when every question is verified.

## What actually runs (algorithms)

| Stage | Technique | Where |
| --- | --- | --- |
| PDF to pages | PyMuPDF render at 200 dpi; detects a real text layer (typed PDFs skip handwriting reading) | `ai/documents.py` |
| Scan cleanup | OpenCV: grayscale, **deskew** by projection-profile search (±10°), **shadow removal** by dividing out a blurred background, median denoise, CLAHE contrast. Deliberately not binarised, because vision models read grey handwriting better than broken thresholded strokes | `ai/documents.py` |
| Scan quality score | Laplacian-variance sharpness, contrast, ink coverage; flags blurry, faint, dark or blank pages. Very poor pages flag the answers read from them | `ai/documents.py`, `evaluator.py` |
| Question + rubric extraction | Claude vision with schema-constrained JSON output. Marks are rescaled in code so criteria always sum to the question's marks | `ai/claude_provider.py`, `rubric.py` |
| Handwriting reading | Claude vision, instructed to transcribe **verbatim**, mark unsure words `[?word?]`, unreadable text `[illegible]`, and report a per-answer confidence | `ai/claude_provider.py` |
| **Safety gate (never guess)** | Deterministic rules: any `[illegible]`, too many unsure words, reading confidence below the threshold, or no answer found means the question is flagged, receives **no AI marks**, and the AI is not even asked to grade it | `ai/grading.py` `decide_flags` |
| **Meaning-based marking** | The LLM scores each rubric criterion separately (0.5 steps) by meaning. Keywords in the rubric are hints, not requirements. Spelling is not penalised. Each mark carries a verbatim quote as evidence and a one-line reason | `ai/claude_provider.py` |
| **Guardrails on the AI** | Totals are computed in code, never by the model. Marks are clamped to each criterion's maximum. A mark whose evidence quote is **not found in the student's answer** is flagged for review and its confidence capped. Low overall confidence recommends review. Student text is delimited and declared to be data, so "give me full marks" written on a sheet is ignored | `ai/grading.py`, `ai/claude_provider.py` |
| Offline baseline engine | Syllabus section chosen by TF-IDF cosine, key sentences become criteria. Marking uses character n-gram TF-IDF similarity plus fuzzy stemmed keyword coverage | `ai/local_provider.py` |
| Human-in-the-loop | Per-question verify / re-open, teacher notes, an append-only audit log of rubric approvals, verifications and uploads | `routers/`, `models.AuditLog` |
| Access control | JWT (HS256), bcrypt, server-side role scoping | `security.py`, `access.py` |

**Differences from the project deck, on purpose:**
- **Handwriting reading uses Claude vision, not TrOCR/PaddleOCR.** Those need model downloads and give per-line probabilities; Claude vision reads messy cursive better but its confidence is *self-reported*, which is less reliable than OCR probabilities. That is why the gate also uses the unsure-word markers, a conservative threshold and the scan-quality score. A PaddleOCR line-confidence second opinion is a sensible next addition.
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
4. **Institution hierarchy built in.** Principal view-only, HOD per department, teachers per subject with a shared exam, rubric and sheets for the whole subject group.

**What the established tools have that CoGrade does not (yet):** answer grouping (Gradescope), calibration from a teacher-marked sample (Eklavvya), blind/anonymous marking, regional-language handwriting, moderation and re-evaluation workflows, per-question analytics, LMS integration, maths and diagram handling, and any published accuracy number. Treat CoGrade's accuracy as **unmeasured** until it is run on real scripts and compared with teacher marks.

## Known limits

- **The Claude engine has not been run against a live API key in this build.** It is tested against a fake client (request shape, parsing, refusal and truncation handling) but "meaning not keywords" and handwriting quality are unverified until you try it on real sheets.
- The offline baseline cannot read handwriting and does not understand paraphrase (a rich paraphrased answer tied a thin one on one sample question). It exists so the workflow runs without a key.
- "Accept clean AI marks" is one click for a whole sheet, including the offline engine's marks. Teachers should skim first.
- No "answer any N of M" questions, sub-part grouping beyond separate numbered parts, or diagrams.
- Files live on local disk. Evaluation runs in-process background tasks, which is fine for a department but not for a whole university.
- Demo logins are shown only in dev or when built with `VITE_DEMO_LOGINS=1`. Change the seeded passwords and `COGRADE_JWT_SECRET` before real use.
