// Controller를 화면에 연결하는 Hook입니다. 인스턴스 생성, 상태 구독과 브라우저 lifecycle을 통합합니다.
import { useEffect, useState, useSyncExternalStore } from 'react';
import { AnalysisController } from '../controllers/analysisController';
import { selectAnalysis } from '../state/analysisState';

// 화면마다 브라우저 이벤트를 한 번 연결합니다. DOM 라이브러리 없이 같은 연결/정리 코드를 테스트할 수 있습니다.
export function connectAnalysisLifecycle(controller: AnalysisController, target: Window) {
  const onHide = () => {
    controller.pause();
    controller.dispatch({ type: 'ClearScreen' });
  };
  const onShow = () => controller.activate();
  const beforeUnload = (event: BeforeUnloadEvent) => {
    if (selectAnalysis(controller.getSnapshot()).hasPrivateData) {
      event.preventDefault();
      event.returnValue = '';
    }
  };
  target.addEventListener('pagehide', onHide);
  target.addEventListener('pageshow', onShow);
  target.addEventListener('beforeunload', beforeUnload);
  controller.activate();
  return () => {
    target.removeEventListener('pagehide', onHide);
    target.removeEventListener('pageshow', onShow);
    target.removeEventListener('beforeunload', beforeUnload);
    controller.pause();
    controller.dispatch({ type: 'ClearScreen' });
  };
}

// 생성된 Controller 하나를 계속 구독합니다. cleanup 뒤 재연결되는 StrictMode 흐름도 허용합니다.
export function useAnalysis(providedController?: AnalysisController) {
  const [controller] = useState(() => providedController ?? new AnalysisController());
  const state = useSyncExternalStore(controller.subscribe, controller.getSnapshot, controller.getSnapshot);
  useEffect(() => connectAnalysisLifecycle(controller, window), [controller]);
  return { ...selectAnalysis(state), dispatch: controller.dispatch };
}
