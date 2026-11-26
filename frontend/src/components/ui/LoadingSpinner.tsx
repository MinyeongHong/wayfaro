// 표시 전용 장식입니다. 상태 설명과 버튼 문구는 부모 컴포넌트가 제공합니다.
export function LoadingSpinner() {
  return (
    <span
      aria-hidden="true"
      className="inline-block size-4 shrink-0 rounded-full border-2 border-current border-r-transparent align-middle motion-safe:animate-spin"
    />
  );
}
