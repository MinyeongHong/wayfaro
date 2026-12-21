// 컴파일로만 검증하는 State/Event 규칙입니다. 앱 실행 번들에서는 이 파일을 불러오지 않습니다.
import { analysisFlow } from '../src/features/analysis/state/analysisState';
import type { AnalysisFlow, AnalysisEvent, PolicyState } from '../src/features/analysis/state/analysisState';
import type { AnalysisAccepted, AnalysisView, SubmittedSnapshot, AnalysisPolicy } from '../src/features/analysis/models/analysisTypes';

declare const accepted: AnalysisAccepted;
declare const snapshot: SubmittedSnapshot;
declare const view: AnalysisView;
declare const policy: AnalysisPolicy;

const queued: AnalysisFlow = { status: 'loading', step: 'queued', analysis: { accepted, snapshot, lastView: null } };
const deleteFailed: AnalysisFlow = { status: 'failure', reason: 'delete', message: 'Not confirmed', analysis: { accepted, snapshot, lastView: view } };
// @ts-expect-error 대기 상태에는 분석 handle과 제출 당시 snapshot이 반드시 있어야 합니다.
const noContext: AnalysisFlow = { status: 'loading', step: 'queued' };
// @ts-expect-error 성공 상태의 분석 결과는 null일 수 없습니다.
const noResult: AnalysisFlow = { status: 'success', analysis: { accepted, snapshot, lastView: { ...view, status: 'completed', result: null } } };
// @ts-expect-error 제출 결과가 불명확한 경우에도 제출 당시 snapshot을 유지해야 합니다.
const ambiguousWithoutSnapshot: AnalysisFlow = { status: 'failure', reason: 'submission_unknown', message: 'Unknown' };
// @ts-expect-error 삭제 실패 상태에는 재시도할 분석 handle이 있어야 합니다.
const deleteWithoutHandle: AnalysisFlow = { status: 'failure', reason: 'delete', message: 'Unknown' };
// @ts-expect-error 정책 실패 상태에 성공 상태의 정책 데이터를 섞을 수 없습니다.
const mixedPolicy: PolicyState = { status: 'failure', message: 'Unknown', value: policy };
// @ts-expect-error 현재 기능에는 분석 수정이나 CV tailoring 이벤트가 없습니다.
const unknownEvent: AnalysisEvent = { type: 'UpdateAnalysis' };
void [queued, deleteFailed, noContext, noResult, ambiguousWithoutSnapshot, deleteWithoutHandle, mixedPolicy, unknownEvent];

// Factory도 판별 타입과 필수 인자를 보존하는지 컴파일 단계에서 확인합니다.
const context = { accepted, snapshot, lastView: view };
const queuedFactory = analysisFlow.queued(context);
const queuedStep: 'queued' = queuedFactory.step;
const unknownFactory = analysisFlow.submissionUnknown(snapshot);
const unknownReason: 'submission_unknown' = unknownFactory.reason;
// @ts-expect-error 대기 상태 Factory에는 분석 context가 필요합니다.
analysisFlow.queued();
// @ts-expect-error 삭제 실패 Factory에도 기존 context가 필수입니다.
analysisFlow.deleteFailed(undefined, 'Unknown');
// @ts-expect-error 불명확한 제출 Factory에는 snapshot이 필수입니다.
analysisFlow.submissionUnknown();
// @ts-expect-error 완료 응답을 만드는 Factory도 null 결과를 허용하지 않습니다.
analysisFlow.success(context, { ...view, status: 'completed', result: null });
void [queuedStep, unknownReason];

// v4/v5 업무는 JD 근거만 가지며 판정이나 중요도를 붙일 수 없습니다.
import type { Responsibility, CurrentMatchResult } from '../src/features/analysis/models/analysisTypes';
const duty: Responsibility = { id: 'd1', text: 'Support users', jd_evidence: [] };
// @ts-expect-error 업무에 MATCHED/UNVERIFIED를 부여하지 않습니다.
const matchedDuty: Responsibility = { ...duty, status: 'MATCHED' };
// @ts-expect-error 업무에 중요도를 부여하지 않습니다.
const preferredDuty: Responsibility = { ...duty, importance: 'PREFERRED' };
// @ts-expect-error 현재 결과는 prompt 4/5/6/7과 schema 2를 사용합니다.
const oldSchema: CurrentMatchResult['schema_version'] = '1';
void [duty, matchedDuty, preferredDuty, oldSchema];

const currentPrompt: CurrentMatchResult['prompt_version'] = '7';
const compatiblePrompt: CurrentMatchResult['prompt_version'] = '4';
// @ts-expect-error 지원하지 않는 미래 prompt version을 허용하지 않습니다.
const futurePrompt: CurrentMatchResult['prompt_version'] = '8';
void [currentPrompt, compatiblePrompt, futurePrompt];

const compatibleV5: CurrentMatchResult['prompt_version'] = '5';
void compatibleV5;

const compatibleV6: CurrentMatchResult['prompt_version'] = '6';
void compatibleV6;
