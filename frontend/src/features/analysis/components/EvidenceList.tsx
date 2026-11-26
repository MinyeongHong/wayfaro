// 제출 원문과 일치하는 인용만 표시합니다. 긴 인용문을 접어도 내용과 위치는 유지합니다.
import type { Evidence } from '../models/analysisTypes';
import { matchingEvidence } from '../utils/analysisText';

type EvidenceListProps = { title: string; spans: Evidence[]; source: string };

export function EvidenceList({ title, spans, source }: EvidenceListProps) {
  return (
    <div className="min-w-0 rounded-[3px] border border-[#e0e2d8] bg-[#f3f3ed] px-[22px] py-[18px]">
      <h3 className="mt-0 text-[13px]">{title}</h3>
      {spans.length ? spans.map((span, index) => (
        <figure key={`${span.start}-${span.end}-${index}`}>
          {matchingEvidence(source, span) ? (
            <>
              {Array.from(span.quote).length > 280 ? (
                <details>
                  <summary>Read full quotation ({Array.from(span.quote).length} characters)</summary>
                  <blockquote className="mt-3">{span.quote}</blockquote>
                </details>
              ) : <blockquote>{span.quote}</blockquote>}
              <figcaption>Characters {span.start}–{span.end} · end exclusive</figcaption>
            </>
          ) : (
            <p className="text-[#833c32]">
              This quotation could not be verified against the submitted document.
            </p>
          )}
        </figure>
      )) : <p className="text-muted">No supporting passage identified.</p>}
    </div>
  );
}
