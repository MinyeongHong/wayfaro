// 결과 탭과 필터는 로컬 UI 상태이며 API를 호출하거나 원래 판정을 변경하지 않습니다.
import { useEffect, useId, useRef, useState } from 'react';
import type { MatchResult, Responsibility, SubmittedSnapshot } from '../models/analysisTypes';
import { EvidenceList } from './EvidenceList';
import { RequirementCard } from './RequirementCard';

type RequirementFilter = 'all' | 'UNVERIFIED' | 'MATCHED';

export function filterRequirements(result: MatchResult, filter: RequirementFilter) {
  return result.requirements.filter(requirement => filter === 'all'
    || result.assessments.some(item => item.requirement_id === requirement.id && item.status === filter));
}

// 업무에는 판정이나 CV 근거를 부여하지 않습니다. 순서는 서버가 반환한 JD 순서를 유지합니다.
export function ResponsibilityList({ items, source, legacy = false }: {
  items: Responsibility[]; source: string; legacy?: boolean;
}) {
  return (
    <>
      <p className="my-6 text-sm text-muted">{items.length} {items.length === 1 ? 'responsibility' : 'responsibilities'} identified.</p>
      {!items.length && (
        <p className="rounded border border-line bg-surface p-6">
          {legacy ? 'Responsibilities were not extracted in this older analysis.' : 'No responsibilities were identified in the job description.'}
        </p>
      )}
      <ol className="list-none p-0">
        {items.map(item => (
          <li key={item.id} className="border-t border-line py-6">
            <h2 className="font-editorial text-2xl font-normal">{item.text}</h2>
            <details className="my-4">
              <summary>Review job description evidence</summary>
              <div className="mt-4">
                <EvidenceList title="From the job description" spans={item.jd_evidence} source={source} />
              </div>
            </details>
          </li>
        ))}
      </ol>
    </>
  );
}

export function AnalysisResults({ result, snapshot }: { result: MatchResult; snapshot: SubmittedSnapshot }) {
  const heading = useRef<HTMLHeadingElement>(null);
  const tabButtons = useRef<(HTMLButtonElement | null)[]>([]);
  const prefix = useId();
  const [tab, setTab] = useState<'requirements' | 'responsibilities'>('requirements');
  const [filter, setFilter] = useState<RequirementFilter>('all');
  const visibleRequirements = filterRequirements(result, filter);
  const responsibilities = result.schema_version === '2' ? result.responsibilities : [];
  useEffect(() => { heading.current?.focus(); }, []);

  return (
    <section aria-labelledby="analysis-result-title">
      <p className="eyebrow">YOUR COMPARISON</p>
      <h1 id="analysis-result-title" className="mb-[22px] max-w-[650px] text-[38px] max-mobile:text-[30px]" tabIndex={-1} ref={heading}>
        The evidence, requirement by requirement.
      </h1>
      <aside className="notice my-6" aria-label="Analysis limits">
        <p>UNVERIFIED means the documents do not establish a match. It does not mean you lack the skill.
          CV gaps and skill gaps are not confirmed in this analysis. Related experience alone does not establish a match.</p>
        <p>Exact quotations verify source text, not the interpretation. Requirements or responsibilities may be missed or misinterpreted. Review the original context.</p>
        <p><strong>Work eligibility: not assessed.</strong> Visas, sponsorship and permission to work are outside this analysis. No aggregate score is provided.</p>
        {result.excluded_eligibility_evidence.length > 0 && (
          <details className="my-4">
            <summary>Job description passages excluded from career-fit assessment</summary>
            <EvidenceList title="Work eligibility references · not assessed" spans={result.excluded_eligibility_evidence} source={snapshot.jd} />
          </details>
        )}
      </aside>
      <div role="tablist" aria-label="Analysis sections" className="flex gap-3 border-b border-line">
        {(['requirements', 'responsibilities'] as const).map((value, index) => (
          <button
            key={value}
            ref={element => { tabButtons.current[index] = element; }}
            id={`${prefix}-${value}-tab`}
            type="button"
            role="tab"
            aria-selected={tab === value}
            aria-controls={`${prefix}-${value}-panel`}
            tabIndex={tab === value ? 0 : -1}
            className={`min-h-11 px-4 py-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 ${tab === value ? 'border-b-2 border-brand font-semibold' : 'text-muted'}`}
            onClick={() => setTab(value)}
            onKeyDown={event => {
              if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
              event.preventDefault();
              const next = event.key === 'Home' ? 0 : event.key === 'End' ? 1 : 1 - index;
              setTab(next === 0 ? 'requirements' : 'responsibilities');
              tabButtons.current[next]?.focus();
            }}
          >
            {value === 'requirements' ? 'Requirements' : 'Responsibilities'}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${prefix}-requirements-panel`} aria-labelledby={`${prefix}-requirements-tab`} hidden={tab !== 'requirements'} tabIndex={0}>
        <div className="my-[26px] flex flex-wrap gap-7 text-sm max-mobile:gap-3 [&_strong]:mr-1.5 [&_strong]:text-2xl [&_strong]:font-medium">
          <span><strong>{result.matched_count}</strong> with matching evidence</span>
          <span><strong>{result.unverified_count}</strong> not verified</span>
        </div>
        {result.requirements.length > 0 && (
          <fieldset className="my-6" aria-describedby="requirements-shown">
            <legend className="mb-3 text-sm font-semibold">Filter requirements</legend>
            <div className="flex flex-wrap gap-3">
              {([
                ['all', 'All', result.requirements.length],
                ['UNVERIFIED', 'Unverified', result.unverified_count],
                ['MATCHED', 'Matched', result.matched_count],
              ] as const).map(([value, label, count]) => (
                <label key={value} className="flex cursor-pointer items-center gap-2 rounded border border-line px-3 py-2 text-sm">
                  <input type="radio" name="requirement-filter" value={value} checked={filter === value} onChange={() => setFilter(value)} className="accent-brand" />
                  <span>{label} ({count})</span>
                </label>
              ))}
            </div>
          </fieldset>
        )}
        <p id="requirements-shown" role="status" className="text-[13px] text-muted">
          Showing {visibleRequirements.length} of {result.requirements.length} requirements.
          Filters only change this view; the original assessment stays unchanged.
        </p>
        {!result.requirements.length && <p className="rounded border border-line bg-surface p-6">No career requirements were identified. Review the job description before drawing conclusions.</p>}
        {result.requirements.length > 0 && !visibleRequirements.length && <p className="notice">No requirements in this view. Choose another filter to review the other requirements.</p>}
        {visibleRequirements.map(requirement => (
          <RequirementCard key={requirement.id} requirement={requirement} assessment={result.assessments.find(item => item.requirement_id === requirement.id)!} snapshot={snapshot} />
        ))}
      </div>
      <div role="tabpanel" id={`${prefix}-responsibilities-panel`} aria-labelledby={`${prefix}-responsibilities-tab`} hidden={tab !== 'responsibilities'} tabIndex={0}>
        <ResponsibilityList items={responsibilities} source={snapshot.jd} legacy={result.schema_version === '1'} />
      </div>
    </section>
  );
}
