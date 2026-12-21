// 서버와 주고받는 데이터 계약입니다. 화면의 로딩/실패 상태 정의와 분리합니다.
export interface AnalysisPolicy {
  policy_version: string;
  provider: string;
  consent_required: boolean;
  retention_hours: number;
  session_retention_days: number;
  notice: string;
  provider_retention_notice: string;
  provider_policy_url: string;
  deletion_notice: string;
  limits: { max_document_characters: number; max_request_bytes: number; analyses_per_session: number; global_daily_requests: number };
  score: null;
  work_eligibility: 'NOT_ASSESSED';
}
export interface Evidence { start: number; end: number; quote: string }
export interface Requirement {
  id: string; text: string; importance: 'REQUIRED' | 'PREFERRED' | 'UNSPECIFIED'; jd_evidence: Evidence[];
}
export interface Responsibility {
  id: string; text: string; jd_evidence: Evidence[];
}
export interface Assessment {
  requirement_id: string; status: 'MATCHED' | 'UNVERIFIED'; cv_evidence: Evidence[];
}
export interface LegacyAssessment extends Assessment { rationale: string }
export interface LegacySuggestion {
  requirement_id: string; kind: 'HIGHLIGHT_EXISTING_EVIDENCE' | 'ASK_CONFIRMATION'; text: string;
  cv_evidence: Evidence[]; question: string | null;
}
interface ResultFields {
  requirements: Requirement[]; assessments: Assessment[];
  excluded_eligibility_evidence: Evidence[];
  matched_count: number; unverified_count: number; score: null; work_eligibility: 'NOT_ASSESSED';
  limitations: string[]; provider: 'openai' | 'gemini' | 'claude'; model: string;
}
export interface LegacyMatchResult extends ResultFields {
  provider: 'openai' | 'gemini'; schema_version: '1'; prompt_version: '1' | '2' | '3';
  assessments: LegacyAssessment[]; cv_suggestions: LegacySuggestion[];
}
export interface CurrentMatchResult extends ResultFields {
  schema_version: '2'; prompt_version: '4' | '5' | '6' | '7'; provider: 'gemini' | 'claude'; responsibilities: Responsibility[];
}
export type MatchResult = LegacyMatchResult | CurrentMatchResult;
export type AnalysisStatus = 'pending' | 'processing' | 'completed' | 'failed';
export interface AnalysisAccepted {
  analysis_id: string; task_id: string; status: AnalysisStatus; status_url: string; expires_at: string; csrf_token: string;
}
export interface AnalysisView {
  analysis_id: string; task_id: string; status: AnalysisStatus; expires_at: string;
  result: MatchResult | null; error: Record<string, string> | null;
}
export interface SubmittedSnapshot { cv: string; jd: string }
