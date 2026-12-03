import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { App } from './App.js';
import { ErrorBoundary } from './ErrorBoundary.js';
import { LanguageProvider } from './i18n/LanguageProvider.js';
import { readInitialLanguage } from './i18n/boot.js';
import './index.css';

const container = document.getElementById('root');
if (container === null) throw new Error('index.html is missing #root');
const root = createRoot(container);

// The language is read first, so no screen paints in the wrong language before the right one.
void readInitialLanguage().then((initial) => {
  root.render(
    <StrictMode>
      <LanguageProvider initial={initial}>
        <ErrorBoundary label="The app">
          <App />
        </ErrorBoundary>
      </LanguageProvider>
    </StrictMode>,
  );
});
