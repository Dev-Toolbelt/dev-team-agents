import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { AboutApp } from './AboutApp.js';
import { AboutPreview } from './Preview.js';
import '../index.css';
import './about.css';

const container = document.getElementById('root');
if (container === null) throw new Error('about.html is missing #root');

const preview = new URLSearchParams(window.location.search).get('preview');

createRoot(container).render(
  <StrictMode>
    {preview === null ? <AboutApp /> : <AboutPreview state={preview} />}
  </StrictMode>,
);
