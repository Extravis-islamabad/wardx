import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import App from './app';
import { reloadOnNewVersion } from './app/newVersion';
import { prepareThisDevice } from './lib/thisDevice';

reloadOnNewVersion();
prepareThisDevice();

const rootElement = document.getElementById('root');
if (rootElement) {
  createRoot(rootElement).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
