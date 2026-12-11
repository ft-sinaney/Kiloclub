export type Role = "admin" | "chairman" | "teacher";
export type CampRole = "chief" | "additional";

export interface User {
  id: number; name: string; email: string; staff_id: string; role: Role; department_id: number | null; department: string | null;
  camp_role: CampRole | null; chief_code: string | null; chief_id: number | null; active?: boolean;
  chief?: { id: number; name: string; chief_code: string } | null;   // an additional's chief
}

export interface Criterion { id?: string; label: string; description: string; marks: number; concepts: string[]; keywords: string[]; visual?: boolean | null }

export interface Question { id: number; number: string; text: string; max_marks: number; rubric: Criterion[]; rubric_total: number }

export interface ExamSummary {
  id: number; title: string; paper_number: string; subject_id: number; subject: string; subject_code: string; program: string; department: string;
  semester: number; status: "draft" | "rubric_draft" | "rubric_approved"; rubric_source: string; rubric_version: number;
  rubric_approved_at: string | null; rubric_approved_by: number | null; created_at: string; created_by: number;
  question_count: number; total_marks: number; sheet_count: number; has_syllabus: boolean; has_question_paper: boolean;
  qp_page_count: number; syllabus_page_count: number;
  start_date: string | null; end_date: string | null;
  chief: { id: number; name: string; staff_id: string; chief_code: string } | null;
  // what the signed-in user may do on this exam (the server enforces it too)
  my_role?: CampRole | null; can_prepare?: boolean; can_valuate?: boolean; can_recheck?: boolean; view_only?: boolean;
}

export interface Exam extends ExamSummary { questions: Question[]; rubric_problems: string[]; qp_text: string; syllabus_excerpt: string; warning?: string | null }

export interface SubjectInfo {
  id: number; name: string; code: string; semester: number; program_id: number; program: string; department_id: number; department: string;
}

export interface CatalogDept { id: number; name: string; programs: { id: number; name: string; subjects: SubjectInfo[] }[] }

export interface TeacherRow extends User { active: boolean }

export interface CampPerson { user_id: number; name: string; email: string; staff_id: string; department: string | null; sheets: number }
export interface CampChief extends CampPerson { chief_code: string; exams: { id: number; title: string; paper_number: string }[]; additionals: CampPerson[] }
export interface CampOverview { chairman: { id: number; name: string; staff_id: string } | null; chiefs: CampChief[]; unallocated: CampPerson[] }

export interface ResultsOverviewSheet {
  sheet_id: number; roll_no: string; student_name: string; state: SheetState; total: number; is_final: boolean; max_total: number;
  examiner: { name: string; staff_id: string }; approved_by: string | null;
}
export interface ResultsOverview {
  id: number; name: string;
  classes: { id: number; name: string; exams: (ExamSummary & { sheets: ResultsOverviewSheet[]; ai: { tokens: number; cost_usd: number | null } })[] }[];
}

export type AnswerStatus = "pending" | "flagged" | "ai_scored" | "verified";

export interface BreakdownRow { id: string; label: string; max: number; awarded: number; status: string; evidence: string; reasoning: string; confidence: number; evidence_verified: boolean; needs_teacher?: boolean }

export interface Answer {
  id: number; sheet_id: number; question_id: number; question_number: string; question_text: string; max_marks: number;
  transcript: string; source: string; ocr_confidence: number | null; attempted: boolean; status: AnswerStatus; flag_reasons: string[];
  ai_marks: number | null; ai_breakdown: BreakdownRow[]; ai_confidence: number | null; ai_comment: string;
  graded_rubric_version: number | null; final_marks: number | null; teacher_note: string;
  original_marks: number | null; recheck_note: string; rechecked_by: string | null; rechecked_at: string | null;
  uncertain_words: string[]; illegible_count: number;
}

export type SheetState = "uploaded" | "queued" | "evaluating" | "error" | "needs_attention" | "ready_to_verify" | "finalized";

export interface Usage { input_tokens: number; output_tokens: number; calls: number; cost_usd: number | null; model: string }

export interface SheetSummary {
  id: number; exam_id: number; roll_no: string; student_name: string; status: string; error: string; engine: string;
  page_count: number; max_total: number; final_total: number; suggested_total: number; questions: number; verified: number;
  flagged: number; review_recommended: number; ai_scored: number; state: SheetState; has_typed_text: boolean;
  usage: Usage | null;
  valuer: { id: number; name: string; staff_id: string };
  rechecked_by: string | null; rechecked_at: string | null; recheck_note: string; recheck_changes: number;
}

export interface SheetDetail extends SheetSummary {
  ocr_text?: string; answers: Answer[]; page_quality: { page: number; score: number; issues: string[]; deskew_degrees: number; drawings?: number[][] }[]; exam: ExamSummary;
  can_edit: boolean; can_recheck: boolean;
}

export interface ResultsData {
  exam: ExamSummary; questions: { id: number; number: string; max_marks: number }[];
  rows: (SheetSummary & { sheet_id: number; marks: { question_id: number; final: number | null; suggested: number | null; status: string }[] })[];
  stats: { finalized: number; sheets: number; tokens: number; cost_usd: number | null; valuation_tokens: number; valuation_cost_usd: number | null; prep_tokens: number; prep_cost_usd: number | null; average: number | null; highest: number | null; lowest: number | null };
}

export interface Dashboard {
  admin: { teachers: number; chairman: TeacherRow | null; chiefs: number; additionals: number } | null;
  totals: { exams: number; awaiting_rubric: number; sheets: number; finalized: number; needs_attention: number; ready_to_verify: number; processing: number; flagged_questions: number; awaiting_recheck: number; rechecked: number } | null;
  exams: { id: number; title: string; subject: string; program: string; status: string; my_role: CampRole | null; sheets: number; finalized: number; rechecked: number; needs_attention: number }[];
}

export interface SystemInfo { engine: string | null; source: "your key" | "camp key" | "server" | "offline" | null; reads_handwriting: boolean; error: string | null; ocr_threshold: number; reader?: string }

export type AiProvider = "claude" | "gemini" | "openai" | "custom";
export interface AiSettingView { provider: AiProvider; model: string; key_hint?: string; has_key?: boolean; base_url?: string; price_in?: number | null; price_out?: number | null }
export interface AiSettings {
  mine: AiSettingView | null; camp: AiSettingView | null;
  effective: { engine: string | null; source: SystemInfo["source"]; reads_handwriting: boolean; error: string | null; reader?: string };
  reader: { current: string; options: { id: string; label: string; available: boolean; hint: string }[] };
}
