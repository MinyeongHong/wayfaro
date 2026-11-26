// 입력과 제출 UI입니다. 사용자 행동을 Event로 전달하고 비동기 처리는 Controller에 맡깁니다.
import { useState } from 'react';
import type { FormModel, AnalysisDispatch } from '../state/analysisState';
import { Button } from '../../../components/ui/Button';
import { ConsentPanel } from './ConsentPanel';
import { DocumentInput } from './DocumentInput';
import { LoadingSpinner } from '../../../components/ui/LoadingSpinner';

type AnalysisFormProps = { model: FormModel; dispatch: AnalysisDispatch };

export function AnalysisForm({ model, dispatch }: AnalysisFormProps) {
  const [understandDuplicate, setUnderstandDuplicate] = useState(false);
  const { draft, policy, problem, message, mode, deleted, canSubmit, canRefreshPolicy } = model;
  const submitting = mode === 'submitting';
  const inputDisabled = mode !== 'editing';
  const limit = policy.status === 'success' ? policy.value.limits.max_document_characters : undefined;

  return (
    <form
      aria-label="Compare your CV and job description"
      onSubmit={event => { event.preventDefault(); void dispatch({ type: 'AddAnalysis' }); }}
    >
      <div className="grid grid-cols-2 gap-7 max-mobile:grid-cols-1">
        <DocumentInput
          name="cv"
          label="Your CV"
          number="01"
          help="Paste the experience you want to compare. Remove personal details you do not need to share."
          placeholder="Paste your CV text here…"
          value={draft.cv}
          limit={limit}
          disabled={inputDisabled}
          onChange={value => dispatch({ type: 'UpdateText', field: 'cv', value })}
        />
        <DocumentInput
          name="jd"
          label="Job description"
          number="02"
          help="Paste the role and its requirements. This document is used only for your private comparison."
          placeholder="Paste the job description here…"
          value={draft.jd}
          limit={limit}
          disabled={inputDisabled}
          onChange={value => dispatch({ type: 'UpdateText', field: 'jd', value })}
        />
      </div>
      <ConsentPanel
        state={policy}
        consent={draft.consent}
        disabled={inputDisabled}
        onConsentChange={value => dispatch({ type: 'UpdateConsent', value })}
        onRetry={() => void dispatch({ type: 'FetchPolicy' })}
      />
      {message && (
        <p className="notice" role={deleted ? 'status' : 'alert'}>
          {message}
        </p>
      )}
      {problem && (draft.cv || draft.jd) && (
        <p className="text-[13px]" id="input-problem">{problem}</p>
      )}
      {mode === 'submission_unknown' ? (
        <div className="notice [&>button]:mt-[18px]">
          <label className="mt-5 flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              checked={understandDuplicate}
              onChange={event => setUnderstandDuplicate(event.target.checked)}
            />
            <span>I understand that a new submission may duplicate an accepted request.</span>
          </label>
          <Button
            variant="secondary"
            disabled={!understandDuplicate}
            onClick={() => {
              dispatch({ type: 'AcknowledgeUnknownSubmission' });
              setUnderstandDuplicate(false);
            }}
          >
            Return to inputs without resending
          </Button>
        </div>
      ) : (
        <div className="mt-7 flex items-center gap-6 max-mobile:flex-col max-mobile:items-stretch max-mobile:gap-2.5">
          <Button
            type="submit"
            size="large"
            disabled={!canSubmit}
          >
            {submitting && <LoadingSpinner />}
            {submitting ? 'Submitting once…' : 'Compare my documents'}
            <span className="ml-[18px]" aria-hidden="true"> ↗</span>
          </Button>
          <p className="text-[13px] text-muted">No match score. No visa or work-eligibility assessment.</p>
        </div>
      )}
      {canRefreshPolicy && (
        <Button variant="text" onClick={() => void dispatch({ type: 'FetchPolicy' })}>Refresh consent policy</Button>
      )}
    </form>
  );
}
