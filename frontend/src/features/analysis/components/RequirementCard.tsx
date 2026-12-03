// 요구사항 하나의 판정과 근거을 표시합니다. 원본 CV나 분석 결과를 수정하지 않습니다.
import type { Assessment, Requirement, SubmittedSnapshot } from '../models/analysisTypes';
import { EvidenceList } from './EvidenceList';

type RequirementCardProps = {
  requirement: Requirement;
  assessment: Assessment;
  snapshot: SubmittedSnapshot;
};

const importanceLabels = {
  REQUIRED: 'Required',
  PREFERRED: 'Preferred',
  UNSPECIFIED: 'Importance not specified',
};

export function RequirementCard({
  requirement, assessment, snapshot,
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
      <details open className="my-[22px]">
        <summary>Review supporting evidence</summary>
        <div className="mt-4 grid grid-cols-2 gap-5 max-mobile:grid-cols-1">
          <EvidenceList title="From the job description" spans={requirement.jd_evidence} source={snapshot.jd} />
          <EvidenceList title="From your CV" spans={assessment.cv_evidence} source={snapshot.cv} />
        </div>
      </details>
    </article>
  );
}
