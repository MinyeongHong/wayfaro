// 앱 공통 배치입니다. 분석 상태와 lifecycle은 analysis feature가 관리합니다.
import { AnalysisPage } from './features/analysis/pages/AnalysisPage';

export function App() {
  return (
    <>
      <a
        className="absolute -top-20 left-4 z-5 bg-white p-3 focus:top-3"
        href="#main-content"
      >
        Skip to content
      </a>
      <div className="page-width flex items-center justify-between gap-5 border-b border-[#dcded6] py-6 max-mobile:flex-wrap max-mobile:py-[18px]">
        <a className="text-[28px] font-[750] tracking-[-.06em] text-[#243b30] no-underline" href="#main-content">
          wayfaro<span className="text-[#a17435]" aria-hidden="true">.</span>
        </a>
        <span className="text-[13px]">Private CV comparison</span>
      </div>
      <main id="main-content" className="page-width min-h-[65vh]">
        <AnalysisPage />
      </main>
      <footer className="page-width mt-16 flex flex-wrap items-center justify-between gap-5 border-t border-[#dcded6] py-7 text-xs text-[#667267] max-mobile:mt-[45px] max-mobile:gap-2.5">
        <span>Wayfaro</span>
        <p className="m-0 max-w-[390px]">
          Compare your experience with evidence. Your documents stay private.
        </p>
        <span className="text-[13px]">Career fit and work eligibility are separate.</span>
      </footer>
    </>
  );
}
