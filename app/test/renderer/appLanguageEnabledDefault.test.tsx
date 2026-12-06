// @vitest-environment jsdom
/**
 * What a view shows with no provider and no stub once Portuguese is enabled (app-language-setting
 * S13): the Settings menu item and the App language control are there. The lock's hidden behavior
 * (S12) stays covered in appLanguageSetting.test.tsx, which passes `enabled: false` explicitly.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';

import { App } from '../../src/renderer/App.js';
import { Settings } from '../../src/renderer/screens/Settings.js';
import { fakeBridge, installBridge } from './support.js';

afterEach(cleanup);

describe('shipped default [spec:app-language-setting#S13]', () => {
  it('shows the Settings menu item with no provider and no stub', async () => {
    installBridge(fakeBridge());
    render(<App />);

    await userEvent.setup().click(await screen.findByRole('button', { name: 'Menu' }));

    expect(await screen.findByRole('menuitem', { name: /^(Settings|Configurações)$/ })).toBeInTheDocument();
  });

  it('shows the App language control on the Settings screen with no provider and no stub', () => {
    installBridge(fakeBridge());
    render(<Settings />);

    expect(screen.getByLabelText(/^(App language|Idioma do app)$/)).toBeInTheDocument();
  });
});
