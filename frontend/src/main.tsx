import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './styles/base.css';
import './styles/studio.css';

const container = document.getElementById('root');

if (!container) {
  throw new Error('The root element for the FallbackVerdict review was not found.');
}

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
