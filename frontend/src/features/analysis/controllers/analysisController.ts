// BLoC 역할입니다. Event를 처리하고 Repository 호출, 요청 취소, polling과 상태 전이를 관리합니다.
import { analysisRepository, AnalysisRepositoryError, csrfCookie, type AnalysisRepository } from '../repositories/analysisRepository';
import { supportedPolicy, resultEvidenceMatches } from '../utils/analysisText';
import { analysisFlow, initialState, isEditing, getAnalysisContext, selectAnalysis, type AnalysisEvent, type AnalysisState, type AnalysisFlow } from '../state/analysisState';

function errorMessage(error: unknown): string {
  if (!(error instanceof AnalysisRepositoryError)) return 'The request could not be completed. Please try again.';

  if (error.kind === 'invalid') return 'The server response could not be safely displayed. Try checking the status again.';

  switch (error.status) {
    case 403: return 'The session security check failed. Use the same browser and host, allow cookies, and try again.';
    case 404: return 'This analysis may have expired, been deleted, or belong to another browser session.';
    case 413: return 'The documents are too large. Shorten them before submitting.';
    case 422: return 'Check your documents and refresh the consent policy before trying again.';
    case 429: return 'The temporary analysis limit has been reached. Please try later.';
    case 503: return 'The analysis service is not available. Please try later.';
    default: return 'The connection could not be completed. You can try again.';
  }
}

type ControllerOptions = {
  repository?: AnalysisRepository;
  csrf?: () => string | undefined;
  schedule?: (callback: () => void, delay: number) => ReturnType<typeof setTimeout>;
  cancel?: (timer: ReturnType<typeof setTimeout>) => void;
};

export class AnalysisController {
  private state = initialState();
  private listeners = new Set<() => void>();
  private active = false;
  private epoch = 0;
  private request: AbortController | null = null;
  private policyRequest: AbortController | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private delay = 1500;
  private repository: AnalysisRepository;
  private csrf: () => string | undefined;
  private schedule: NonNullable<ControllerOptions['schedule']>;
  private cancel: NonNullable<ControllerOptions['cancel']>;

  constructor(options: ControllerOptions = {}) {
    this.repository = options.repository ?? analysisRepository;
    this.csrf = options.csrf ?? csrfCookie;
    // 브라우저 timer를 Controller의 this로 호출하지 않도록 감쌉니다.
    this.schedule = options.schedule ?? ((callback, delay) => setTimeout(callback, delay));
    this.cancel = options.cancel ?? (timer => clearTimeout(timer));
  }

  getSnapshot = () => this.state;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };

  private emit(state: AnalysisState) {
    this.state = state;
    this.listeners.forEach(listener => listener());
  }

  // 최신 State의 draft와 정책은 유지하고 분석 흐름만 바꿉니다.
  private emitFlow(flow: AnalysisFlow) {
    this.emit({ ...this.state, flow });
  }

  // 이전 응답을 무효화한 뒤 진행 중 요청과 다음 polling 예약을 함께 취소합니다.
  private stop() {
    this.epoch += 1;
    this.request?.abort();
    this.request = null;
    if (this.timer !== null) this.cancel(this.timer);
    this.timer = null;
  }

  private isCurrent(epoch: number) { return this.active && epoch === this.epoch; }

  // Flutter BLoC의 이벤트 진입점입니다. 긴 요청이 삭제 이벤트를 가로막도록 직렬화하지 않습니다.
  dispatch = (event: AnalysisEvent): void | Promise<void> => {
    switch (event.type) {
      case 'UpdateText':
        if (isEditing(this.state.flow)) this.emit({ ...this.state,
          draft: { ...this.state.draft, [event.field]: event.value }, flow: analysisFlow.initial() });
        return;
      case 'UpdateConsent':
        if (isEditing(this.state.flow)) this.emit({ ...this.state, draft: { ...this.state.draft, consent: event.value } });
        return;
      case 'FetchPolicy': return this.fetchPolicy();
      case 'AddAnalysis': return this.addAnalysis();
      case 'FetchAnalysis': return this.fetchAnalysis();
      case 'DeleteAnalysis': return this.deleteAnalysis();
      case 'AcknowledgeUnknownSubmission':
        if (this.state.flow.status === 'failure' && this.state.flow.reason === 'submission_unknown') {
          this.emit({ ...this.state, draft: { ...this.state.draft, consent: false }, flow: analysisFlow.initial('If you submit again, it will be a separate request and may incur another AI call.') });
        }
        return;
      case 'ClearScreen': return this.clearScreen();
      default: { const unreachable: never = event; return unreachable; }
    }
  };

  // 중복 활성화로 같은 GET이 여러 번 시작되지 않게 합니다.
  activate() {
    if (this.active) return;

    this.active = true;
    if (this.state.policy.status !== 'success') void this.fetchPolicy();
    const flow = this.state.flow;

    if (flow.status === 'loading' && ['queued', 'processing', 'retrying'].includes(flow.step)) void this.fetchAnalysis();
  }

  // 브라우저 요청 취소는 서버 처리 취소가 아닙니다. 제출/삭제가 불명확하면 handle과 상태를 보존합니다.
  pause() {
    this.active = false;
    this.policyRequest?.abort();
    this.policyRequest = null;
    this.stop();

    let flow = this.state.flow;
    if (flow.status === 'loading' && flow.step === 'submitting') {
      flow = analysisFlow.submissionUnknown(flow.snapshot,
        'The submission was interrupted. It may already be queued. It has not been sent again.');
    } else if (flow.status === 'loading' && flow.step === 'deleting') {
      flow = analysisFlow.deleteFailed(flow.analysis, 'Deletion could not be confirmed. Try deleting again.');
    }

    this.emit({ ...this.state, flow, policy: this.state.policy.status === 'loading' ? { status: 'initial' } : this.state.policy });
  }

  // 정책을 다시 읽을 때는 동의를 초기화하며, 취소된 과거 정책 응답은 반영하지 않습니다.
  private async fetchPolicy() {
    if (!this.active || !isEditing(this.state.flow)) return;

    this.policyRequest?.abort();
    const request = new AbortController();
    this.policyRequest = request;
    this.emit({ ...this.state, draft: { ...this.state.draft, consent: false }, policy: { status: 'loading' } });

    try {
      const policy = await this.repository.getPolicy(request.signal);
      if (request.signal.aborted || !this.active) return;
      if (!supportedPolicy(policy)) throw new Error('unsupported policy');

      this.emit({ ...this.state, policy: { status: 'success', value: policy } });
    } catch {
      if (!request.signal.aborted && this.active) this.emit({ ...this.state, policy: {
        status: 'failure', message: 'The current consent notice could not be loaded in English. Please retry before submitting.',
      } });
    } finally {
      if (this.policyRequest === request) this.policyRequest = null;
    }
  }

  // 첫 await 전에 submitting으로 전이해 중복 제출을 막고, 제출 원문 snapshot을 고정합니다.
  private async addAnalysis() {
    const state = this.state;
    if (!this.active || !selectAnalysis(state).canSubmit || state.policy.status !== 'success') return;

    this.stop();

    const epoch = this.epoch;
    const request = new AbortController();
    this.request = request;
    const snapshot = Object.freeze({ cv: state.draft.cv, jd: state.draft.jd });
    this.emitFlow(analysisFlow.submitting(snapshot));

    try {
      const accepted = await this.repository.addAnalysis({
        cv_text: snapshot.cv, jd_text: snapshot.jd, consent: true,
        policy_version: state.policy.value.policy_version,
      }, request.signal, this.csrf());
      if (!this.isCurrent(epoch)) return;

      this.delay = 1500;
      this.emitFlow(analysisFlow.queued({ accepted, snapshot, lastView: null }));
    } catch (error) {
      if (!this.isCurrent(epoch)) return;

      // 응답 유실, 잘못된 접수 응답과 5xx는 이미 접수됐을 수 있어 자동 재전송하지 않습니다.
      const ambiguous = !(error instanceof AnalysisRepositoryError) || error.kind !== 'http'
        || error.status === null || error.status >= 500;
      this.emitFlow(ambiguous
        ? analysisFlow.submissionUnknown(snapshot)
        : analysisFlow.submitRejected(errorMessage(error)));
    } finally {
      // 과거 요청의 finally가 새 요청 handle을 지우지 않도록 자기 handle만 해제합니다.
      if (this.request === request) this.request = null;
    }

    if (this.isCurrent(epoch) && this.state.flow.status === 'loading') void this.fetchAnalysis();
  }

  // 기존 분석의 GET만 수행합니다. 원문 근거 검증 후 완료/실패에서 polling을 종료합니다.
  private async fetchAnalysis() {
    const flow = this.state.flow;
    const analysis = getAnalysisContext(flow);

    if (!this.active || !analysis) return;

    if (flow.status === 'failure' && ['poll', 'unavailable', 'delete'].includes(flow.reason)) {
      this.stop();
      this.emitFlow(analysisFlow.queued(analysis));
    } else if (flow.status !== 'loading' || !['queued', 'processing', 'retrying'].includes(flow.step)) return;

    if (this.request) return;

    if (this.timer !== null) this.cancel(this.timer);
    this.timer = null;

    const epoch = this.epoch;
    const request = new AbortController();
    this.request = request;

    try {
      const view = await this.repository.fetchAnalysis(analysis.accepted.analysis_id, request.signal);
      if (!this.isCurrent(epoch)) return;

      if (view.analysis_id !== analysis.accepted.analysis_id || view.task_id !== analysis.accepted.task_id
          || (view.result && !resultEvidenceMatches(analysis.snapshot, view.result))) {
        throw new AnalysisRepositoryError(null, 'invalid');
      }

      const context = { ...analysis, lastView: view };

      if (view.status === 'completed') {
        if (!view.result) throw new AnalysisRepositoryError(null, 'invalid');
        this.emitFlow(analysisFlow.success(analysis, {
          ...view, status: 'completed', result: view.result,
        }));
      } else if (view.status === 'failed') {
        this.emitFlow(analysisFlow.serverFailed(context));
      } else {
        if (view.status === 'processing') {
          this.emitFlow(analysisFlow.processing(context));
        } else if (view.error) {
          this.emitFlow(analysisFlow.retrying(context));
        } else {
          this.emitFlow(analysisFlow.queued(context));
        }

        if (!this.isCurrent(epoch)) return;

        this.timer = this.schedule(() => { this.timer = null; void this.fetchAnalysis(); }, this.delay);
        this.delay = Math.min(this.delay * 1.5, 8000);
      }
    } catch (error) {
      if (!this.isCurrent(epoch)) return;

      const message = errorMessage(error);
      this.emitFlow(error instanceof AnalysisRepositoryError && error.status === 404
        ? analysisFlow.unavailable(analysis, message)
        : analysisFlow.pollFailed(analysis, message));
    } finally {
      // 과거 요청의 finally가 새 요청 handle을 지우지 않도록 자기 handle만 해제합니다.
      if (this.request === request) this.request = null;
    }
  }

  // polling부터 취소합니다. DELETE가 실패하면 기존 결과와 handle을 유지해 재시도할 수 있습니다.
  private async deleteAnalysis() {
    const analysis = getAnalysisContext(this.state.flow);

    if (!this.active || !analysis || !selectAnalysis(this.state).canDelete) return;

    this.stop();

    const epoch = this.epoch;
    const request = new AbortController();

    this.request = request;
    this.emitFlow(analysisFlow.deleting(analysis));

    try {
      await this.repository.deleteAnalysis(analysis.accepted.analysis_id,
        this.csrf() ?? analysis.accepted.csrf_token, request.signal);

      if (!this.isCurrent(epoch)) return;

      this.clearScreen(true);
    } catch (error) {
      if (!this.isCurrent(epoch)) return;

      this.emitFlow(analysisFlow.deleteFailed(analysis,
        `Deletion was not confirmed. ${errorMessage(error)}`));
    } finally {
      // 과거 요청의 finally가 새 요청 handle을 지우지 않도록 자기 handle만 해제합니다.
      if (this.request === request) this.request = null;
    }
  }

  // 메모리 정리 자체는 서버 삭제가 아닙니다. deleted=true는 DELETE 204 확인 뒤에만 사용합니다.
  private clearScreen(deleted = false) {
    this.stop();
    this.emit({ ...initialState(), policy: this.state.policy,
      flow: deleted ? analysisFlow.deleted() : analysisFlow.initial() });
  }
}
