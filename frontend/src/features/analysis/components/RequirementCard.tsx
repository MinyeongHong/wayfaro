// 요구사항 하나의 판정, 근거와 다음 행동을 표시합니다. 원본 CV나 분석 결과를 수정하지 않습니다.
import type { Assessment, Requirement, SubmittedSnapshot, Suggestion } from '../models/analysisTypes';
import { englishText } from '../utils/analysisText';
import { EvidenceList } from './EvidenceList';

type RequirementCardProps = {
  requirement: Requirement;
  assessment: Assessment;
  suggestions: Suggestion[];
  snapshot: SubmittedSnapshot;
};

const importanceLabels = {
  REQUIRED: 'Required',
  PREFERRED: 'Preferred',
  UNSPECIFIED: 'Importance not specified',
};

export function RequirementCard({
  requirement, assessment, suggestions, snapshot,
}: RequirementCardProps) {
  return (
    <article className="border-t border-line py-8">
      <div className="flex items-center gap-3.5">
        <span className={`rounded-[3px] px-[9px] py-[5px] text-[10px] font-semibold tracking-[.07em] ${assessment.status === 'MATCHED' ? 'bg-[#e7eee3] text-[#2c5742]' : 'bg-[#eee9de] text-[#67563b]'}`}>
          {assessment.status}
        </span>
        <span className="text-xs text-[#6a7168]">{importanceLabels[requirement.importance]}</span>
      </div>
      <h2 className="font-editorial text-2xl font-normal">{requirement.text}</h2>
      <p>
        {englishText(assessment.rationale)
          ?? 'This interpretation is not available in English. Review the original evidence and requirement together.'}
      </p>
      <details open className="my-[22px]">
        <summary>Review supporting evidence</summary>
        <div className="mt-4 grid grid-cols-2 gap-5 max-mobile:grid-cols-1">
          <EvidenceList title="From the job description" spans={requirement.jd_evidence} source={snapshot.jd} />
          <EvidenceList title="From your CV" spans={assessment.cv_evidence} source={snapshot.cv} />
        </div>
      </details>
      <details className="my-5 rounded border border-line bg-surface px-5 py-4 text-sm">
        <summary>
          {assessment.status === 'MATCHED' ? 'Make this evidence clearer in your CV' : 'Clarify your actual experience'}
        </summary>
        <p>Use this guidance when editing your own CV. This analysis remains a comparison of the documents you originally submitted.</p>
        {assessment.status === 'MATCHED' ? (
          <ol className="list-decimal space-y-2 pl-5">
            <li>Read the quoted CV passage together with the requirement.</li>
            <li>Make your own contribution, the work and its scope clear.</li>
            <li>Include only tools, responsibilities and outcomes supported by your actual experience. Add numbers only if you can substantiate them.</li>
          </ol>
        ) : (
          <ol className="list-decimal space-y-2 pl-5">
            <li>Check whether you have personally done work relevant to this requirement.</li>
            <li>If you have, note your role, what you did, the tools you used and the actual outcome.</li>
            <li>If you have no relevant experience or are unsure, leave the claim out. An unverified result does not establish a missing skill.</li>
          </ol>
        )}
      </details>
      {suggestions.length > 0 && (
        <div className="text-sm [&_p]:max-w-[850px]">
          <h3 className="mb-2 text-sm">What you can do next</h3>
          {suggestions.map((suggestion, index) => (
            <div key={index}>
              <p>
                {englishText(suggestion.text)
                  ?? 'This suggestion is not available in English. Review the original evidence above.'}
              </p>
              {suggestion.question && (
                <p className="border-l-2 border-[#b3a181] pl-[15px]">
                  {englishText(suggestion.question)
                    ?? 'This confirmation question is not available in English.'}
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </article>
  );
}
