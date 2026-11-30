export type Role = "chief" | "hod" | "teacher";

export interface User { id: number; name: string; email: string; role: Role; department_id: number | null; department: string | null }

export interface Criterion { id?: string; label: string; description: string; marks: number; concepts: string[]; keywords: string[] }

export interface Question { id: number; number: string; text: string; max_marks: number; rubric: Criterion[]; rubric_total: number }

export interface ExamSummary {
  id: number; title: string; subject_id: number; subject: string; subject_code: string; program: string; department: string;
  semester: number; status: "draft" | "rubric_draft" | "rubric_approved"; rubric_source: string; rubric_version: number;
  rubric_approved_at: string | null; rubric_approved_by: number | null; created_at: string; created_by: number;
  question_count: number; total_marks: number; sheet_count: number; has_syllabus: boolean; has_question_paper: boolean;
  qp_page_count: number; syllabus_page_count: number;
}

export interface Exam extends ExamSummary { questions: Question[]; rubric_problems: string[]; qp_text: string; syllabus_excerpt: string; warning?: string | null }

export interface SubjectInfo {
  id: number; name: string; code: string; semester: number; program_id: number; program: string;
  department_id: number; department: string; can_write: boolean; teachers: { id: number; name: string }[];
}

export interface OrgDept { id: number; name: string; hods: { id: number; name: string; email: string }[]; programs: { id: number; name: string; subjects: SubjectInfo[] }[] }

export type AnswerStatus = "pending" | "flagged" | "ai_scored" | "verified";

export interface BreakdownRow { id: string; label: string; max: number; awarded: number; status: string; evidence: string; reasoning: string; confidence: number; evidence_verified: boolean }

export interface Answer {
  id: number; sheet_id: number; question_id: number; question_number: string; question_text: string; max_marks: number;
  transcript: string; source: string; ocr_confidence: number | null; attempted: boolean; status: AnswerStatus; flag_reasons: string[];
  ai_marks: number | null; ai_breakdown: BreakdownRow[]; ai_confidence: number | null; ai_comment: string;
  graded_rubric_version: number | null; final_marks: number | null; teacher_note: string;
  uncertain_words: string[]; illegible_count: number;
}

export type SheetState = "uploaded" | "queued" | "evaluating" | "error" | "needs_attention" | "ready_to_verify" | "finalized";

export interface SheetSummary {
  id: number; exam_id: number; roll_no: string; student_name: string; status: string; error: string; engine: string;
  page_count: number; max_total: number; final_total: number; suggested_total: number; questions: number; verified: number;
  flagged: number; review_recommended: number; ai_scored: number; state: SheetState; has_typed_text: boolean;
  usage: Usage | null;
}

export interface Usage { input_tokens: number; output_tokens: number; calls: number; cost_usd: number | null; model: string }

export interface SheetDetail extends SheetSummary { answers: Answer[]; page_quality: { page: number; score: number; issues: string[]; deskew_degrees: number }[]; exam: ExamSummary }

export interface ResultsData {
  exam: ExamSummary; questions: { id: number; number: string; max_marks: number }[];
  rows: (SheetSummary & { sheet_id: number; marks: { question_id: number; final: number | null; suggested: number | null; status: string }[] })[];
  stats: { finalized: number; sheets: number; tokens: number; cost_usd: number | null; average: number | null; highest: number | null; lowest: number | null };
}

export interface Dashboard {
  totals: { exams: number; awaiting_rubric: number; sheets: number; finalized: number; needs_attention: number; ready_to_verify: number; processing: number; flagged_questions: number };
  departments: { department: string; exams: number; sheets: number; finalized: number; needs_attention: number }[];
  recent_exams: ExamSummary[];
}

export interface SystemInfo { engine: string | null; reads_handwriting: boolean; error: string | null; ocr_threshold: number }
