// 외부 링크에 사용할 수 있는 주소만 허용합니다. 인증 정보나 위험한 프로토콜은 거부합니다.
export function safeUrl(value: string | null): string | null {
  if (!value || /[\s\\\u0000-\u001f]/.test(value)) return null;
  try {
    const url = new URL(value);
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}
