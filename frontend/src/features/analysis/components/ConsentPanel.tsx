// 정책 로딩/오류와 명시적 동의를 표시합니다. 정책 실패 시 동의 입력을 제공하지 않습니다.
import type { PolicyState } from '../state/analysisState';
import { LoadingSpinner } from '../../../components/ui/LoadingSpinner';
import { englishText } from '../utils/analysisText';
import { safeUrl } from '../../../core/safeUrl';
import { Button } from '../../../components/ui/Button';

type ConsentPanelProps = {
  state: PolicyState;
  consent: boolean;
  disabled: boolean;
  onConsentChange: (checked: boolean) => void;
  onRetry: () => void;
};

export function ConsentPanel({
  state, consent, disabled, onConsentChange, onRetry,
}: ConsentPanelProps) {
  const policy = state.status === 'success' ? state.value : null;
  const policyUrl = policy ? safeUrl(policy.provider_policy_url) : null;

  return (
    <section className="mt-8 rounded-[5px] border border-[#d8ded0] bg-[#f0f2ea] px-[30px] py-[26px] text-sm max-mobile:p-[22px]" aria-labelledby="consent-title">
      <h2 id="consent-title" className="text-lg">Your documents, handled with care.</h2>
      {state.status === 'loading' ? (
        <p role="status"><LoadingSpinner /> Loading the current consent policy…</p>
      ) : state.status === 'failure' ? (
        <div role="alert">
          <p>{state.message}</p>
          <Button variant="secondary" onClick={onRetry}>Retry policy</Button>
        </div>
      ) : policy && (
        <>
          <p>{englishText(policy.notice)}</p>
          <p className="text-[13px]">
            <strong>Temporary retention: up to {policy.retention_hours} hours.</strong>{' '}
            You can delete your analysis earlier. The anonymous ownership session lasts up to{' '}
            {policy.session_retention_days} days; it is not permanent CV storage.
          </p>
          <details className="my-[18px]">
            <summary>External processing and deletion details</summary>
            <p>{englishText(policy.provider_retention_notice)}</p>
            <p>{englishText(policy.deletion_notice)}</p>
            {policyUrl && (
              <a href={policyUrl} target="_blank" rel="noopener noreferrer">
                Read the provider’s terms ↗
              </a>
            )}
          </details>
          <label className="mt-5 flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              checked={consent}
              disabled={disabled}
              onChange={event => onConsentChange(event.target.checked)}
            />
            <span>
              I agree to send these documents to {policy.provider} for this comparison
              and to the temporary processing described above.
            </span>
          </label>
        </>
      )}
    </section>
  );
}
