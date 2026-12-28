import { ErrorScreen, LoadingScreen } from './components/StatusScreens';
import { useStudioData } from './hooks/useStudioData';
import { StudioApp } from './StudioApp';

export default function App() {
  const studio = useStudioData();

  if (studio.status === 'loading') return <LoadingScreen />;
  if (studio.status === 'error') {
    return <ErrorScreen message={studio.message} onRetry={studio.retry} />;
  }

  return <StudioApp data={studio.data} />;
}
