"""Inline SVG diagrams. Small helpers keep the coordinates readable."""
from __future__ import annotations

from .helpers import esc

INK, MUTED, LINE = "#1b2330", "#5b6676", "#9aa6b8"
ACC, ACC_BG = "#274690", "#e8edf8"
GRN, GRN_BG = "#1d7a46", "#e6f4ec"
AMB, AMB_BG = "#a15c07", "#fdf1da"
RED, RED_BG = "#b3261e", "#fbeceb"
GRY_BG = "#f4f6fa"

STYLES = {"acc": (ACC_BG, ACC), "grn": (GRN_BG, GRN), "amb": (AMB_BG, AMB), "red": (RED_BG, RED), "gry": (GRY_BG, LINE), "wht": ("#ffffff", LINE)}


def _svg(w: int, h: int, body: str) -> str:
    return (f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" font-family="Inter, sans-serif" font-size="10">'
            '<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{MUTED}"/></marker></defs>{body}</svg>')


def box(x, y, w, h, title, lines=(), style="wht", bold=True, size=10, sub_size=8.3, align="middle") -> str:
    bg, bd = STYLES[style]
    tx = x + w / 2 if align == "middle" else x + 9
    anchor = "middle" if align == "middle" else "start"
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{bg}" stroke="{bd}" stroke-width="1"/>']
    n = len(lines)
    total = size + n * (sub_size + 3)
    ty = y + (h - total) / 2 + size
    out.append(f'<text x="{tx}" y="{ty:.1f}" text-anchor="{anchor}" font-size="{size}" font-weight="{600 if bold else 400}" fill="{INK}">{esc(title)}</text>')
    for i, l in enumerate(lines):
        out.append(f'<text x="{tx}" y="{ty + (i + 1) * (sub_size + 3):.1f}" text-anchor="{anchor}" font-size="{sub_size}" fill="{MUTED}">{esc(l)}</text>')
    return "".join(out)


def arrow(x1, y1, x2, y2, label="", dashed=False, lx=0, ly=-4, anchor="middle") -> str:
    d = ' stroke-dasharray="4 3"' if dashed else ""
    out = f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{MUTED}" stroke-width="1.1"{d} marker-end="url(#ar)"/>'
    if label:
        out += f'<text x="{(x1 + x2) / 2 + lx}" y="{(y1 + y2) / 2 + ly}" text-anchor="{anchor}" font-size="8" fill="{MUTED}">{esc(label)}</text>'
    return out


def poly(points, label="", lx=0, ly=-4, dashed=False) -> str:
    d = ' stroke-dasharray="4 3"' if dashed else ""
    pts = " ".join(f"{x},{y}" for x, y in points)
    out = f'<polyline points="{pts}" fill="none" stroke="{MUTED}" stroke-width="1.1"{d} marker-end="url(#ar)"/>'
    if label:
        mx = (points[0][0] + points[-1][0]) / 2 + lx
        my = (points[0][1] + points[-1][1]) / 2 + ly
        out += f'<text x="{mx}" y="{my}" text-anchor="middle" font-size="8" fill="{MUTED}">{esc(label)}</text>'
    return out


def text(x, y, s, size=9, fill=MUTED, weight=400, anchor="start") -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}">{esc(s)}</text>'


def group(x, y, w, h, title) -> str:
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="none" stroke="{LINE}" stroke-dasharray="3 3"/>'
            f'<text x="{x + 10}" y="{y + 14}" font-size="8.4" fill="{MUTED}" font-weight="600" letter-spacing="0.8">{esc(title.upper())}</text>')


def figure(svg: str, caption: str) -> str:
    return f'<figure class="diagram">{svg}<figcaption>{caption}</figcaption></figure>'


# ---------------------------------------------------------------------------------------------------------------------

def architecture() -> str:
    b = []
    b.append(group(8, 8, 150, 250, "Browser"))
    b.append(box(22, 34, 122, 52, "React 18 SPA", ["TypeScript · Tailwind", "react-router"], "acc"))
    b.append(box(22, 96, 122, 52, "api.ts", ["fetch + JWT header", "errors → ApiError"], "wht"))
    b.append(box(22, 158, 122, 78, "Pages by role", ["Admin · Team · Setup", "Exams · ExamDetail", "SheetReview · Results", "AI engine"], "wht", sub_size=8))

    b.append(group(185, 8, 330, 250, "One FastAPI process (uvicorn)"))
    b.append(box(199, 34, 142, 44, "routers/", ["auth · org · camp · exams", "sheets · ai_settings"], "acc"))
    b.append(box(355, 34, 146, 44, "security.py + access.py", ["JWT, bcrypt · who may do what"], "amb"))
    b.append(box(199, 92, 142, 44, "evaluator.py", ["background job per sheet"], "acc"))
    b.append(box(355, 92, 146, 44, "ai/grading.py", ["safety gate + guardrails"], "grn"))
    b.append(box(199, 150, 142, 44, "ai/documents.py", ["PDF render · OpenCV clean-up"], "wht"))
    b.append(box(355, 150, 146, 44, "ai/readers.py", ["Tesseract · TrOCR · AI vision"], "wht"))
    b.append(box(199, 206, 302, 40, "ai/ providers", ["Claude · OpenAI-compatible (Gemini, GPT, Ollama) · offline baseline"], "acc", sub_size=8))

    b.append(group(542, 8, 170, 120, "Storage (on the server)"))
    b.append(box(556, 34, 142, 38, "SQLite", ["11 tables via SQLAlchemy"], "wht"))
    b.append(box(556, 80, 142, 38, "uploads/ folder", ["page images, PNG"], "wht"))
    b.append(group(542, 140, 170, 118, "Outside"))
    b.append(box(556, 166, 142, 38, "AI services", ["only if a key is saved"], "gry"))
    b.append(box(556, 212, 142, 36, "Model downloads", ["TrOCR weights (Hugging Face)"], "gry", sub_size=7.6))

    b.append(arrow(144, 122, 199, 56, "HTTPS", lx=-4, ly=22))
    b.append(arrow(341, 56, 355, 56))
    b.append(arrow(270, 78, 270, 92))
    b.append(arrow(341, 114, 355, 114))
    b.append(arrow(270, 136, 270, 150))
    b.append(arrow(341, 172, 355, 172))
    b.append(arrow(430, 136, 430, 150, dashed=True))
    b.append(arrow(501, 56, 556, 53, "SQL", lx=0, ly=-5))
    b.append(arrow(501, 172, 556, 100, "files", lx=10, ly=-2, dashed=True))
    b.append(arrow(501, 226, 556, 185, "HTTPS", lx=6, ly=8, dashed=True))
    return figure(_svg(720, 268, "".join(b)), "Figure 1. Runtime architecture. The backend also serves the built React app, so the whole system is one process, one SQLite file and one uploads folder.")


def pipeline() -> str:
    b = []
    cols = [
        (8, "1 · Upload", ["PDF / photos / typed text", "stored under uploads/"], "wht"),
        (146, "2 · Clean-up", ["grayscale, deskew,", "shadow removal, CLAHE", "quality score per page"], "wht"),
        (284, "3 · Read", ["AI vision | Tesseract |", "TrOCR → text with", "[?word?] / [illegible]"], "acc"),
        (422, "4 · Split", ["answers cut at Q1, Q2 …", "(explicit headings win)"], "wht"),
        (560, "5 · Safety gate", ["unreadable / unsure /", "low confidence →", "flag, no AI marks"], "amb"),
    ]
    for x, t, ls, st in cols:
        b.append(box(x, 10, 130, 66, t, ls, st, sub_size=8))
    for i in range(4):
        b.append(arrow(cols[i][0] + 130, 43, cols[i + 1][0], 43))
    b.append(poly([(625, 76), (625, 96), (75, 96), (75, 112)], ""))
    cols2 = [
        (8, "6 · Grade", ["each rubric criterion:", "marks + verbatim evidence", "+ confidence"], "acc"),
        (146, "7 · Guardrails", ["clamp 0..max, 0.5 steps", "evidence must be in answer", "totals computed in code"], "grn"),
        (284, "8 · Teacher decides", ["verify / edit marks /", "type the text yourself", "(status = verified)"], "wht"),
        (422, "9 · Chief review", ["recheck with reason,", "original marks kept,", "optional approve = lock"], "wht"),
        (560, "10 · Results", ["per exam, per class,", "by department; CSV"], "wht"),
    ]
    for x, t, ls, st in cols2:
        b.append(box(x, 112, 130, 66, t, ls, st, sub_size=8))
    for i in range(4):
        b.append(arrow(cols2[i][0] + 130, 145, cols2[i + 1][0], 145))
    b.append(text(8, 202, "Amber = where the system refuses to guess. Green = deterministic code that checks the AI. Nothing becomes a final mark without step 8.", 8.2))
    return figure(_svg(700, 212, "".join(b)), "Figure 2. The evaluation pipeline for one answer sheet (evaluator.py runs steps 2 to 7 in the background).")


def roles() -> str:
    b = []
    b.append(box(250, 6, 200, 40, "Admin", ["tech person · accounts only", "no papers, no marks"], "gry"))
    b.append(box(250, 70, 200, 44, "Chairperson (1 teacher)", ["creates classes, subjects, exams", "allocates chiefs, additionals", "read-only on papers and marks"], "amb", sub_size=7.8))
    b.append(arrow(350, 46, 350, 70, "appoints", lx=26, ly=3))
    # bubbles
    for i, (x, chief, adds, exams) in enumerate([(10, "CHIEF-001", ["Additional A", "Additional B"], "Exam: OS Internal 1"), (250, "CHIEF-002", ["Additional C", "Additional D"], "Exam: DBMS Internal 1"), (490, "CHIEF-003", ["(none yet)"], "Exam: Maths Internal 1")]):
        b.append(f'<rect x="{x}" y="150" width="200" height="156" rx="10" fill="#fbfcfe" stroke="{ACC}" stroke-dasharray="5 3"/>')
        b.append(text(x + 10, 165, f"BUBBLE {i + 1}", 8, ACC, 700))
        b.append(box(x + 20, 174, 160, 38, f"Chief {chief}", ["uploads paper + syllabus", "builds & approves rubric"], "acc", sub_size=7.8))
        for j, a in enumerate(adds):
            b.append(box(x + 20 + j * 82, 224, 78, 28, a, [], "wht", size=8.6))
        b.append(box(x + 20, 262, 160, 32, exams, ["its sheets are valuated here"], "grn", sub_size=7.6, size=8.8))
        b.append(arrow(350 if i == 1 else (350 + (x + 100 - 350) * 0.0), 114, x + 100, 150, "allocates" if i == 0 else ""))
    b.append(text(10, 322, "Inside a bubble everyone reads the same question paper and rubric. An additional sees only their own sheets; the chief sees the whole bubble's sheets;", 8))
    b.append(text(10, 334, "the chairperson sees every bubble but cannot change anything.", 8))
    return figure(_svg(700, 344, "".join(b)), "Figure 3. The camp: one admin, one chairperson, any number of chiefs, each chief with their own additionals. Access is decided by which bubble a person is in.")


def _table_box(x, y, w, name, cols, style="wht"):
    bg, bd = STYLES[style]
    h = 22 + 12.2 * len(cols)
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h:.0f}" rx="5" fill="#fff" stroke="{bd}"/>',
           f'<rect x="{x}" y="{y}" width="{w}" height="18" rx="5" fill="{bg}" stroke="{bd}"/>',
           f'<rect x="{x}" y="{y + 12}" width="{w}" height="6" fill="{bg}"/>',
           f'<text x="{x + 7}" y="{y + 13}" font-size="9.3" font-weight="700" fill="{INK}">{esc(name)}</text>']
    for i, cname in enumerate(cols):
        out.append(f'<text x="{x + 7}" y="{y + 31 + i * 12.2:.1f}" font-size="7.6" fill="{MUTED}" font-family="JetBrains Mono, monospace">{esc(cname)}</text>')
    return "".join(out), h


def er() -> str:
    b = []
    spec = {
        "departments": (8, 10, 150, ["id PK", "name (unique)"], "wht"),
        "programs": (8, 70, 150, ["id PK", "name", "department_id FK"], "wht"),
        "subjects": (8, 142, 150, ["id PK", "name, code", "semester", "program_id FK"], "wht"),
        "users": (200, 10, 190, ["id PK", "name, email (unique)", "staff_id (unique)", "role: admin|chairman|teacher", "camp_role: chief|additional", "chief_code (unique)", "chief_id FK → users", "department_id FK, active", "password_hash"], "amb"),
        "exams": (200, 168, 190, ["id PK", "title (unique), paper_number", "subject_id FK", "chief_id FK → users", "semester, start/end date", "qp_text, syllabus_text", "status, rubric_version", "rubric_approved_by/at", "usage (tokens, cost)"], "acc"),
        "questions": (440, 168, 150, ["id PK", "exam_id FK", "number, text", "max_marks", "rubric (JSON list)"], "acc"),
        "answer_sheets": (200, 332, 190, ["id PK", "exam_id FK, roll_no", "uploaded_by FK → users", "pages, page_quality (JSON)", "typed_text, ocr_text", "status, engine, usage", "rechecked_by/at (lock)"], "grn"),
        "answers": (440, 332, 160, ["id PK", "sheet_id FK, question_id FK", "transcript, source", "ocr_confidence", "status, flag_reasons", "ai_marks, ai_breakdown", "final_marks", "original_marks, recheck_note"], "grn"),
        "ai_settings": (440, 10, 160, ["id PK", "scope: user|camp", "user_id FK (unique)", "provider, model", "api_key_enc (Fernet)", "key_hint, price in/out"], "gry"),
        "audit_log": (620, 168, 90, ["id PK", "user_id", "action", "target", "detail JSON"], "gry"),
        "app_settings": (620, 10, 90, ["key PK", "value"], "gry"),
    }
    pos = {}
    for name, (x, y, w, cols, st) in spec.items():
        s, h = _table_box(x, y, w, name, cols, st)
        b.append(s)
        pos[name] = (x, y, w, h)

    def mid(n, side):
        x, y, w, h = pos[n]
        return {"l": (x, y + h / 2), "r": (x + w, y + h / 2), "t": (x + w / 2, y), "b": (x + w / 2, y + h)}[side]

    def link(a, sa, bb, sb, label=""):
        x1, y1 = mid(a, sa)
        x2, y2 = mid(bb, sb)
        b.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{LINE}" stroke-width="1.2" marker-end="url(#ar)"/>')
        if label:
            b.append(text((x1 + x2) / 2 + 3, (y1 + y2) / 2 - 2, label, 7.4))

    link("programs", "t", "departments", "b")
    link("subjects", "t", "programs", "b")
    link("exams", "l", "subjects", "r")
    link("questions", "l", "exams", "r")
    link("answer_sheets", "t", "exams", "b")
    link("answers", "t", "questions", "b")
    link("answers", "l", "answer_sheets", "r")
    b.append(text(8, 478, "Each arrow points from the table holding the foreign key to the table it refers to.", 8))
    b.append(text(8, 490, "answer_sheets.uploaded_by, exams.chief_id, users.chief_id and answers.reviewed_by/rechecked_by all point at users.", 8))
    b.append(text(8, 502, "Unique constraints: (exam_id, roll_no) on sheets, (sheet_id, question_id) on answers, (department_id, name) on programs.", 8))
    return figure(_svg(720, 512, "".join(b)), "Figure 4. Entity-relationship overview (11 tables). Colours: amber = people, blue = exam set-up, green = student work, grey = settings and logs.")


def engine_chain() -> str:
    b = []
    steps = [("1 · The person's own key", ["saved in the app by the teacher"], "acc"),
             ("2 · Camp default", ["saved by the admin"], "acc"),
             ("3 · Server environment", ["ANTHROPIC_API_KEY, GEMINI_API_KEY,", "or COGRADE_OPENAI_BASE_URL"], "wht"),
             ("4 · Offline baseline", ["no network, no cost", "TF-IDF + keywords"], "grn")]
    for i, (t, ls, st) in enumerate(steps):
        x = 8 + i * 176
        b.append(box(x, 8, 160, 56, t, ls, st, sub_size=7.2))
        if i < 3:
            b.append(arrow(x + 160, 36, x + 176, 36, "else", ly=-4))
    return figure(_svg(710, 74, "".join(b)), "Figure 5. Which engine does the work. The first one that exists is used; the top bar of the app always says which.")


def states() -> str:
    b = []
    b.append(text(8, 14, "Answer (one question on one sheet)", 9.5, INK, 650))
    st = [(8, 26, "pending", "gry"), (170, 26, "flagged", "amb"), (170, 80, "ai_scored", "acc"), (360, 52, "verified", "grn"), (520, 52, "chief rechecked", "grn")]
    w, h = 110, 30
    for x, y, n, s in st:
        b.append(box(x, y, w, h, n, [], s, size=9.4))
    b.append(arrow(118, 41, 170, 41, "unsafe", ly=-6))
    b.append(arrow(118, 49, 170, 95, "graded", lx=-12, ly=10))
    b.append(arrow(280, 41, 360, 62, "teacher marks", lx=-2, ly=-12))
    b.append(arrow(280, 95, 360, 72, "teacher verifies", lx=-4, ly=18))
    b.append(arrow(470, 67, 520, 67, "chief edits", ly=-8))
    b.append(text(8, 140, "Sheet", 9.5, INK, 650))
    for x, y, n, s in [(8, 150, "uploaded", "gry"), (130, 150, "evaluating", "acc"), (252, 150, "evaluated", "wht"), (374, 150, "all verified", "grn"), (496, 150, "approved (locked)", "grn")]:
        b.append(box(x, y, 112 if n != "approved (locked)" else 130, 28, n, [], s, size=9.2))
    for x1, x2 in [(120, 130), (242, 252), (364, 374), (486, 496)]:
        b.append(arrow(x1, 164, x2, 164))
    b.append(text(8, 200, "Exam", 9.5, INK, 650))
    for x, n, s in [(8, "draft", "gry"), (130, "rubric_draft", "amb"), (252, "rubric_approved", "grn")]:
        b.append(box(x, 210, 112, 28, n, [], s, size=9.2))
    b.append(arrow(120, 224, 130, 224))
    b.append(arrow(242, 224, 252, 224))
    b.append(text(380, 222, "Sheets can only be valuated once the", 8.4))
    b.append(text(380, 234, "rubric is approved. Editing the rubric after", 8.4))
    b.append(text(380, 246, "approval returns the exam to rubric_draft.", 8.4))
    return figure(_svg(700, 256, "".join(b)), "Figure 6. The three small state machines that drive the workflow.")
