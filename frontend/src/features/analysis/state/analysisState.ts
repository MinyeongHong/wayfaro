// Event, Discriminated Union State와 화면용 파생 값을 정의합니다. 실제 네트워크 요청은 하지 않습니다.
import type { AnalysisAccepted, AnalysisPolicy, AnalysisView, MatchResult, SubmittedSnapshot } from '../models/analysisTypes';
import { inputProblem } from '../utils/analysisText';

// 사용자 작업만 나열합니다. Event에 담긴 원문도 기록하거나 영구 저장하지 않습니다.
export type AnalysisEvent =
  | { type: 'UpdateText'; field: 'cv' | 'jd'; value: string }
  | { type: 'UpdateConsent'; value: boolean }
  | { type: 'FetchPolicy' }
  | { type: 'AddAnalysis' }
  | { type: 'FetchAnalysis' }
  | { type: 'DeleteAnalysis' }
  | { type: 'AcknowledgeUnknownSubmission' }
  | { type: 'ClearScreen' };

export type AnalysisDispatch = (event: AnalysisEvent) => void | Promise<void>;

export type PolicyState =
  | { status: 'initial' }
  | { status: 'loading' }
  | { status: 'success'; value: AnalysisPolicy }
  | { status: 'failure'; message: string };

// 접수 이후 필요한 handle과 원문 snapshot입니다. 삭제 실패에도 같은 context를 유지합니다.
export type AnalysisContext = {
  accepted: AnalysisAccepted;
  snapshot: SubmittedSnapshot;
  lastView: AnalysisView | null;
};

export type CompletedContext = AnalysisContext & {
  lastView: AnalysisView & { status: 'completed'; result: MatchResult };
};

// status와 step/reason으로 상태를 구분해 불가능한 필드 조합을 타입에서 차단합니다.
export type AnalysisFlow =
  | { status: 'initial'; notice?: 'deleted'; message?: string }
  | { status: 'loading'; step: 'submitting'; snapshot: SubmittedSnapshot }
  | { status: 'loading'; step: 'queued' | 'processing' | 'retrying' | 'deleting'; analysis: AnalysisContext }
  | { status: 'success'; analysis: CompletedContext }
  | { status: 'failure'; reason: 'submit_rejected'; message: string }
  | { status: 'failure'; reason: 'submission_unknown'; snapshot: SubmittedSnapshot; message: string }
  | { status: 'failure'; reason: 'poll' | 'unavailable' | 'server' | 'delete'; analysis: AnalysisContext; message: string };

export type AnalysisState = {
  draft: { cv: string; jd: string; consent: boolean };
  policy: PolicyState;
  flow: AnalysisFlow;
};

// 상태 객체 생성만 담당합니다. 요청 실행, 오류 분류와 재시도 판단은 Controller에 남깁니다.
// satisfies로 기존 Union 계약을 검사하면서 각 함수의 구체적인 판별 타입을 유지합니다.
export const analysisFlow = {
  initial: (message?: string) => ({
    status: 'initial', ...(message === undefined ? {} : { message }),
  } satisfies AnalysisFlow),

  deleted: () => ({
    status: 'initial', notice: 'deleted',
    message: 'Your temporary analysis was deleted. The documents and result have also been cleared from this screen.',
  } satisfies AnalysisFlow),

  submitting: (snapshot: SubmittedSnapshot) => ({
    status: 'loading', step: 'submitting', snapshot,
  } satisfies AnalysisFlow),

  queued: (analysis: AnalysisContext) => ({
    status: 'loading', step: 'queued', analysis,
  } satisfies AnalysisFlow),

  processing: (analysis: AnalysisContext) => ({
    status: 'loading', step: 'processing', analysis,
  } satisfies AnalysisFlow),

  retrying: (analysis: AnalysisContext) => ({
    status: 'loading', step: 'retrying', analysis,
  } satisfies AnalysisFlow),

  deleting: (analysis: AnalysisContext) => ({
    status: 'loading', step: 'deleting', analysis,
  } satisfies AnalysisFlow),

  success: (analysis: AnalysisContext, completedView: CompletedContext['lastView']) => ({
    status: 'success', analysis: { ...analysis, lastView: completedView },
  } satisfies AnalysisFlow),

  submitRejected: (message: string) => ({
    status: 'failure', reason: 'submit_rejected', message,
  } satisfies AnalysisFlow),

  submissionUnknown: (
    snapshot: SubmittedSnapshot,
    message = 'We could not confirm whether your request was accepted. It may already be queued. We have not sent it again. Any accepted data remains subject to the temporary retention policy.',
  ) => ({ status: 'failure', reason: 'submission_unknown', snapshot, message } satisfies AnalysisFlow),

  pollFailed: (analysis: AnalysisContext, message: string) => ({
    status: 'failure', reason: 'poll', analysis, message,
  } satisfies AnalysisFlow),

  unavailable: (analysis: AnalysisContext, message: string) => ({
    status: 'failure', reason: 'unavailable', analysis, message,
  } satisfies AnalysisFlow),

  serverFailed: (analysis: AnalysisContext) => ({
    status: 'failure', reason: 'server', analysis, message: 'This comparison could not be completed.',
  } satisfies AnalysisFlow),

  deleteFailed: (analysis: AnalysisContext, message: string) => ({
    status: 'failure', reason: 'delete', analysis, message,
  } satisfies AnalysisFlow),

};

export const initialState = (): AnalysisState => ({
  draft: { cv: '', jd: '', consent: false }, policy: { status: 'initial' }, flow: analysisFlow.initial(),
});

export function getAnalysisContext(flow: AnalysisFlow): AnalysisContext | null {
  return 'analysis' in flow ? flow.analysis : null;
}

export function isEditing(flow: AnalysisFlow) {
  return flow.status === 'initial' || (flow.status === 'failure' && flow.reason === 'submit_rejected');
}

// 아래 모델은 State에서 매번 계산하는 UI 전달값이며 별도 상태 저장소가 아닙니다.
export type FormModel = {
  mode: 'editing' | 'submitting' | 'submission_unknown';
  draft: AnalysisState['draft'];
  policy: PolicyState;
  message: string;
  deleted: boolean;
  problem: string | null;
  canSubmit: boolean;
  canRefreshPolicy: boolean;
};

export type StatusModel =
  | { kind: 'none' | 'queued' | 'processing' | 'retrying' | 'deleting' }
  | { kind: 'poll_error' | 'unavailable' | 'delete_error'; message: string }
  | { kind: 'server_error'; error: Record<string, string> | null };

export type AnalysisScreen =
  | { kind: 'form'; form: FormModel }
  | {
      kind: 'analysis'; handle: AnalysisAccepted; status: StatusModel;
      result: { result: MatchResult; snapshot: SubmittedSnapshot } | null;
      deleteError: string;
    };

// 화면용 값은 원본 상태에서 계산할 뿐 저장하지 않습니다. Page는 서버 상태와 빈 필드 조합을 해석하지 않습니다.
export function selectAnalysis(state: AnalysisState) {
  const { draft, flow, policy } = state;
  const analysis = getAnalysisContext(flow);
  const isLoading = flow.status === 'loading';
  const isSubmitting = isLoading && flow.step === 'submitting';
  const isDeleting = isLoading && flow.step === 'deleting';
  const isPolicyLoading = policy.status === 'loading';
  const problem = policy.status === 'success' ? inputProblem(draft.cv, draft.jd, policy.value) : null;
  const canSubmit = isEditing(flow) && policy.status === 'success' && draft.consent && !problem;
  const canDelete = analysis !== null && !isDeleting;
  const canRetryPoll = flow.status === 'failure' && ['poll', 'unavailable', 'delete'].includes(flow.reason);
  const hasPrivateData = !!(draft.cv || draft.jd || analysis);
  let screen: AnalysisScreen;

  if (!analysis) {
    screen = { kind: 'form', form: {
      mode: isSubmitting ? 'submitting'
        : flow.status === 'failure' && flow.reason === 'submission_unknown' ? 'submission_unknown' : 'editing',
      draft, policy, problem, canSubmit,
      canRefreshPolicy: flow.status === 'failure' && flow.reason === 'submit_rejected',
      deleted: flow.status === 'initial' && flow.notice === 'deleted',
      message: 'message' in flow ? flow.message ?? '' : '',
    } };
  } else {
    let status: StatusModel = { kind: 'none' };
    if (flow.status === 'loading' && flow.step !== 'submitting') status = { kind: flow.step };
    if (flow.status === 'failure') {
      switch (flow.reason) {
        case 'poll': status = { kind: 'poll_error', message: flow.message }; break;
        case 'unavailable': status = { kind: 'unavailable', message: flow.message }; break;
        case 'delete': status = { kind: 'delete_error', message: flow.message }; break;
        case 'server': status = { kind: 'server_error', error: analysis.lastView?.error ?? null }; break;
      }
    }

    const showResult = flow.status === 'success'
      || (flow.status === 'failure' && flow.reason === 'delete')
      || (flow.status === 'loading' && flow.step !== 'deleting');
    const view = analysis.lastView;
    const result = showResult && view?.status === 'completed' && view.result
      ? { result: view.result, snapshot: analysis.snapshot } : null;
    if (result && flow.status === 'loading') status = { kind: 'none' };
    screen = { kind: 'analysis', handle: analysis.accepted, status, result,
      deleteError: flow.status === 'failure' && flow.reason === 'delete' ? flow.message : '' };
  }

  return { screen, isLoading, isSubmitting, isDeleting, isPolicyLoading, canSubmit, canDelete, canRetryPoll, hasPrivateData };
}
