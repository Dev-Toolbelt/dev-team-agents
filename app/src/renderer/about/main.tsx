import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { AboutApp } from './AboutApp.js';
import { AboutPreview } from './Preview.js';
import { LanguageProvider } from '../i18n/LanguageProvider.js';
import { readInitialLanguage } from '../i18n/boot.js';
import '../index.css';
import './about.css';

const container = document.getElementById('root');
if (container === null) throw new Error('about.html is missing #root');

const preview = new URLSearchParams(window.location.search).get('preview');

const root = createRoot(container);

const noChanges = () => () => undefined;

void readInitialLanguage(() => window.devteamAbout.appLanguage()).then((initial) => {
  root.render(
    <StrictMode>
      <LanguageProvider initial={initial} subscribe={preview === null ? (listener) => window.devteamAbout.onAppLanguageChanged(listener) : noChanges}>
        {preview === null ? <AboutApp /> : <AboutPreview state={preview} />}
      </LanguageProvider>
    </StrictMode>,
  );
});
