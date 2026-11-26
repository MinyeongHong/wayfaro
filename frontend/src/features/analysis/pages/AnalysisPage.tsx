// 분석 Screen입니다. Hook의 화면 모델을 렌더링하며 서버 응답 조합을 직접 판단하지 않습니다.
import { useEffect, useRef, useState } from 'react';
import type { AnalysisController } from '../controllers/analysisController';
import { useAnalysis } from '../hooks/useAnalysis';
import { AnalysisForm } from '../components/AnalysisForm';
import { AnalysisStatus } from '../components/AnalysisStatus';
import { AnalysisResults } from '../components/AnalysisResults';
import { DeleteAnalysisDialog } from '../components/DeleteAnalysisDialog';
import { Button } from '../../../components/ui/Button';

export function AnalysisPage({ controller }: { controller?: AnalysisController }) {
  const { screen, dispatch, isDeleting, canDelete } = useAnalysis(controller);
  const hero = useRef<HTMLHeadingElement>(null);
  // 확인창 열림 여부는 서버 상태가 아닌 로컬 UI 상태입니다.
  const [confirmDelete, setConfirmDelete] = useState(false);
  const isForm = screen.kind === 'form';
  const deleted = isForm && screen.form.deleted;
  useEffect(() => { if (isForm) setConfirmDelete(false); }, [isForm]);
  useEffect(() => { if (deleted) hero.current?.focus(); }, [deleted]);

  return (
    <div>
      {screen.kind === 'form' ? (
        <>
          <section className="mt-[68px] mb-12 max-w-[800px] max-mobile:mt-10" aria-labelledby="hero-title">
            <p className="eyebrow">A CLEARER NEXT APPLICATION</p>
            <h1 id="hero-title" ref={hero} tabIndex={-1}>
              See where your experience<br className="max-mobile:hidden" /> meets the opportunity.
            </h1>
            <p className="max-w-[620px] text-lg leading-[1.7] text-[#59675e] max-mobile:text-base">
              Compare your CV with a job description. Understand the evidence, what remains unverified, and what to clarify next.
            </p>
            <p className="mt-6 text-[13px] text-[#5a665e]">No account. Text only. Temporary by design.</p>
          </section>
          <AnalysisForm model={screen.form} dispatch={dispatch} />
          <p className="session-note">Documents and results are held only in this page’s memory. Refreshing or leaving the site clears this screen; an accepted server analysis may remain until deletion or expiry.</p>
        </>
      ) : (
        <>
          <div className="my-[42px] flex items-center justify-between gap-5 max-mobile:gap-3">
            <span className="eyebrow max-mobile:text-[10px]">PRIVATE COMPARISON</span>
            <Button variant="dangerText" disabled={!canDelete} onClick={() => setConfirmDelete(true)}>Delete temporary analysis</Button>
          </div>
          <AnalysisStatus status={screen.status} confirmDelete={confirmDelete} dispatch={dispatch} onConfirmDelete={() => setConfirmDelete(true)} />
          {screen.result && <AnalysisResults {...screen.result} />}
          <p className="session-note">Temporary analysis expires {new Date(screen.handle.expires_at).toLocaleString('en-US')}. Expired records are removed by the running worker. Deletion does not undo external processing.</p>
          {confirmDelete && <DeleteAnalysisDialog busy={isDeleting} error={screen.deleteError} onCancel={() => setConfirmDelete(false)} onDelete={() => void dispatch({ type: 'DeleteAnalysis' })} />}
        </>
      )}
    </div>
  );
}
