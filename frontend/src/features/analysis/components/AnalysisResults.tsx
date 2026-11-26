// 분석 결과 Widget입니다. 필터는 화면 표시만 바꾸며 원래 판정과 집계는 유지합니다.
import { useEffect, useRef, useState } from 'react';
import type { MatchResult, SubmittedSnapshot } from '../models/analysisTypes';
import { englishText } from '../utils/analysisText';
import { EvidenceList } from './EvidenceList';
import { RequirementCard } from './RequirementCard';

type RequirementFilter = 'all' | 'UNVERIFIED' | 'MATCHED';

// 표시할 항목만 고릅니다. 서버의 원래 순서, 객체와 판정은 변경하지 않습니다.
export function filterRequirements(result: MatchResult, filter: RequirementFilter) {
  return result.requirements.filter(requirement => filter === 'all'
    || result.assessments.some(item => item.requirement_id === requirement.id && item.status === filter));
}

export function AnalysisResults({ result, snapshot }: { result: MatchResult; snapshot: SubmittedSnapshot }) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [filter, setFilter] = useState<RequirementFilter>('all');
  const visibleRequirements = filterRequirements(result, filter);
  useEffect(() => { heading.current?.focus(); }, []);

  return (
    <section aria-labelledby="analysis-result-title">
      <p className="eyebrow">YOUR COMPARISON</p>
      <h1
        id="analysis-result-title"
        className="mb-[22px] max-w-[650px] text-[38px] max-mobile:text-[30px]"
        tabIndex={-1}
        ref={heading}
      >
        The evidence, requirement by requirement.
      </h1>
      <div className="my-[26px] flex flex-wrap gap-7 text-sm max-mobile:gap-3 [&_strong]:mr-1.5 [&_strong]:text-2xl [&_strong]:font-medium">
        <span><strong>{result.matched_count}</strong> with matching evidence</span>
        <span><strong>{result.unverified_count}</strong> not verified</span>
      </div>
      <p className="notice">
        UNVERIFIED means the documents do not establish a match. It does not mean you lack
        the skill. CV gaps and skill gaps are not confirmed in this analysis.
      </p>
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
                <input
                  type="radio"
                  name="requirement-filter"
                  value={value}
                  checked={filter === value}
                  onChange={() => setFilter(value)}
                  className="accent-brand"
                />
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
      {!result.requirements.length && (
        <p className="rounded-[5px] border border-line bg-surface p-6 max-mobile:p-[18px]">
          No career requirements were identified. Review the job description before drawing conclusions.
        </p>
      )}
      {result.requirements.length > 0 && !visibleRequirements.length && (
        <p className="notice">No requirements in this view. Choose another filter to review the other requirements.</p>
      )}
      {visibleRequirements.map(requirement => (
        <RequirementCard
          key={requirement.id}
          requirement={requirement}
          assessment={result.assessments.find(item => item.requirement_id === requirement.id)!}
          suggestions={result.cv_suggestions.filter(item => item.requirement_id === requirement.id)}
          snapshot={snapshot}
        />
      ))}
      <aside className="border-t border-line py-7 text-sm">
        <h2 className="text-[21px]">Keep the context in view</h2>
        <p>Exact quotations show where evidence comes from. They do not guarantee that the interpretation is correct.</p>
        <details className="my-5">
          <summary>Read the analysis limitations</summary>
          <ul>
            {result.limitations.map((text, index) => (
              <li className="my-2" key={index}>
                {englishText(text) ?? 'Interpretations may be incomplete. Check the original documents.'}
              </li>
            ))}
          </ul>
        </details>
        <p>
          <strong>Work eligibility: not assessed.</strong>{' '}
          This comparison does not evaluate visas, sponsorship, or permission to work.
        </p>
        {result.excluded_eligibility_evidence.length > 0 && (
          <details className="my-5">
            <summary>Job description passages excluded from career-fit assessment</summary>
            <EvidenceList
              title="Work eligibility references · not assessed"
              spans={result.excluded_eligibility_evidence}
              source={snapshot.jd}
            />
          </details>
        )}
        <p className="text-[13px] text-muted">
          Quotations use the submitted text, unchanged. Positions count Unicode code points,
          not browser UTF-16 units.
        </p>
      </aside>
    </section>
  );
}
