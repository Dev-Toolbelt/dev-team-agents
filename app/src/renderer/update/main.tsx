import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { LanguageProvider } from '../i18n/LanguageProvider.js';
import { readInitialLanguage } from '../i18n/boot.js';
import { UpdateApp } from './UpdateApp.js';
import '../index.css';
import './update.css';

const container = document.getElementById('root');
if (container === null) throw new Error('update.html is missing #root');

void readInitialLanguage(() => window.devteamUpdate.appLanguage()).then((initial) => {
  createRoot(container).render(
    <StrictMode>
      <LanguageProvider initial={initial} subscribe={(listener) => window.devteamUpdate.onAppLanguageChanged(listener)}>
        <UpdateApp />
      </LanguageProvider>
    </StrictMode>,
  );
});
