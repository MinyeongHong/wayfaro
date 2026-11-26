// 화면용 상태 모델을 표시합니다. 재조회는 Fetch 이벤트이며 새 POST를 만들지 않습니다.
import type { AnalysisDispatch, StatusModel } from '../state/analysisState';
import { Button } from '../../../components/ui/Button';
import { LoadingSpinner } from '../../../components/ui/LoadingSpinner';

type AnalysisStatusProps = {
  status: StatusModel;
  confirmDelete: boolean;
  dispatch: AnalysisDispatch;
  onConfirmDelete: () => void;
};

function diagnostic(error: Record<string, string> | null): string {
  if (!error) return '';
  return ['code', 'error_type', 'stage', 'http_status'].flatMap(key => {
    const value = error[key];
    const safe = key === 'stage' ? ['extraction', 'comparison'].includes(value)
      : key === 'http_status' ? /^[1-5]\d{2}$/.test(value) : /^[A-Z][A-Z0-9_]{0,70}$/.test(value);
    return safe ? [`${key}: ${value}`] : [];
  }).join(' · ');
}

export function AnalysisStatus({ status, confirmDelete, dispatch, onConfirmDelete }: AnalysisStatusProps) {
  switch (status.kind) {
    case 'queued':
    case 'processing':
    case 'retrying':
      return (
        <section className="max-w-[740px] pt-[50px] pb-[70px] max-mobile:pt-[25px]" role="status">
          <LoadingSpinner />
          <h1 className="text-[42px] max-mobile:text-[33px]">
            {{ queued: 'Your analysis is queued.', processing: 'Reading your documents.', retrying: 'Waiting for a server retry.' }[status.kind]}
          </h1>
          <p>{status.kind === 'retrying'
            ? 'The worker encountered a temporary error and has scheduled another attempt. You do not need to submit again.'
            : 'We’ll check for the result automatically. There is no estimated completion time.'}</p>
        </section>
      );
    case 'poll_error':
    case 'unavailable':
      return (
        <div className="notice my-[25px]" role="alert">
          <h2>{status.kind === 'unavailable' ? 'Analysis unavailable' : 'Status check interrupted'}</h2>
          <p>{status.message}</p>
          <Button variant="secondary" onClick={() => void dispatch({ type: 'FetchAnalysis' })}>Check status again</Button>
          {status.kind === 'unavailable' && <Button variant="text" onClick={() => dispatch({ type: 'ClearScreen' })}>Clear this screen only</Button>}
        </div>
      );
    case 'deleting': return <p role="status"><LoadingSpinner /> Deleting your temporary analysis…</p>;
    case 'delete_error':
      return !confirmDelete && (
        <div role="alert">
          <p>{status.message}</p>
          <Button variant="secondary" onClick={onConfirmDelete}>Retry deletion</Button>
          <Button variant="text" onClick={() => void dispatch({ type: 'FetchAnalysis' })}>Check status again</Button>
        </div>
      );
    case 'server_error': {
      const details = diagnostic(status.error);
      return (
        <section className="notice my-[25px]" role="alert">
          <h1 className="text-[32px]">This comparison could not be completed.</h1>
          <p>No conclusion about your qualifications can be drawn from this failure. Delete this temporary analysis to start a new one.</p>
          {details && <details><summary>Safe diagnostic details</summary><p className="font-mono text-xs">{details}</p></details>}
        </section>
      );
    }
    case 'none': return null;
    default: { const unreachable: never = status; return unreachable; }
  }
}
