// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Settings } from '../../src/renderer/screens/Settings.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import type { IntegratedUpdateSnapshot } from '../../src/shared/update.js';
import { fakeBridge, installBridge } from './support.js';

afterEach(cleanup);

function snapshot(enabled: boolean): IntegratedUpdateSnapshot {
  return { phase: 'current', automaticUpdates: enabled, versions: { app: { installed: '1.0.0', target: null }, cli: { installed: null, target: null }, core: { installed: null, target: null } }, completed: [], progress: { kind: 'indeterminate' }, errorCode: null, retryable: false };
}

function fixture() {
  let emit: (next: IntegratedUpdateSnapshot) => void = () => undefined;
  const bridge = fakeBridge();
  const methods = {
    ...bridge.integratedUpdate,
    updateSnapshot: vi.fn().mockResolvedValue(snapshot(false)),
    setAutomaticUpdates: vi.fn().mockResolvedValue(snapshot(true)),
    onIntegratedUpdateChanged: vi.fn((listener: (next: IntegratedUpdateSnapshot) => void) => { emit = listener; return () => undefined; }),
  };
  installBridge({ ...bridge, integratedUpdate: methods });
  return { methods, emit: (next: IntegratedUpdateSnapshot) => act(() => emit(next)) };
}

describe('automatic update settings', () => {
  it.each([
    ['en', 'Enable automatic updates', 'Could not read this update preference. Try again.', 'Try again'],
    ['pt-BR', 'Ativar atualizações automáticas', 'Não foi possível ler esta preferência. Tente novamente.', 'Tentar novamente'],
  ] as const)('keeps the unknown toggle disabled and retries a failed read in %s', async (language, label, error, retry) => {
    const test = fixture();
    test.methods.updateSnapshot.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(snapshot(true));
    render(<LanguageProvider initial={{ choice: language, resolved: language, systemLanguage: language, regionalLocale: language, enabled: true }} subscribe={() => () => undefined}><Settings /></LanguageProvider>);
    expect(screen.getByRole('switch', { name: label })).toBeDisabled();
    expect(await screen.findByRole('alert')).toHaveTextContent(error);
    expect(test.methods.setAutomaticUpdates).not.toHaveBeenCalled();
    await userEvent.setup().click(screen.getByRole('button', { name: retry }));
    await waitFor(() => expect(screen.getByRole('switch', { name: label })).toBeEnabled());
    expect(screen.getByRole('switch', { name: label })).toBeChecked();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('rolls back the displayed preference when saving fails', async () => {
    const test = fixture();
    test.methods.setAutomaticUpdates.mockRejectedValue(new Error('disk unavailable'));
    render(<Settings />);
    const toggle = screen.getByRole('switch', { name: 'Enable automatic updates' });
    await waitFor(() => expect(toggle).toBeEnabled());
    await userEvent.setup().click(toggle);
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not save this update preference. Try again.');
    expect(toggle).not.toBeChecked();
    expect(toggle).toBeEnabled();
    expect(test.methods.setAutomaticUpdates).toHaveBeenCalledWith(true);
  });

  it('does not overwrite a live consent event with an older initial read', async () => {
    const test = fixture();
    let resolve!: (value: IntegratedUpdateSnapshot) => void;
    test.methods.updateSnapshot.mockReturnValue(new Promise<IntegratedUpdateSnapshot>((settle) => { resolve = settle; }));
    render(<Settings />);
    test.emit(snapshot(true));
    await act(async () => { resolve(snapshot(false)); await Promise.resolve(); });
    expect(screen.getByRole('switch', { name: 'Enable automatic updates' })).toBeChecked();
  });
});
