// 여러 feature가 공유할 공개 API 주소 설정입니다. 서버 비밀키를 이곳에 넣지 않습니다.
export const API = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');
