// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Settings } from '../../src/renderer/screens/Settings.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import type { KeepAwakeAnswer, KeepAwakeState } from '../../src/shared/api.js';
import { fakeBridge, installBridge } from './support.js';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function fixture(platform: 'darwin' | 'win32' | 'other' = 'darwin') {
  const bridge = fakeBridge();
  const state: KeepAwakeState = { active: false, supported: platform !== 'other', platform };
  const keepAwakeState = vi.fn().mockResolvedValue(state);
  const setKeepAwake = vi.fn<(enabled: boolean) => Promise<KeepAwakeAnswer>>((enabled) => Promise.resolve({ ok: true, state: { ...state, active: enabled } }));
  installBridge({ ...bridge, keepAwakeState, setKeepAwake });
  return { keepAwakeState, setKeepAwake };
}

function mount(language: 'en' | 'pt-BR' = 'en') {
  return render(<LanguageProvider initial={{ choice: language, resolved: language, systemLanguage: language, regionalLocale: language, enabled: true }} subscribe={() => () => undefined}><Settings /></LanguageProvider>);
}

describe('Auto Pilot readiness', () => {
  it('[spec:autopilot-readiness-settings#S5] makes Codex the first and selected provider tab', async () => {
    fixture();
    mount();
    expect(await screen.findByRole('tab', { name: 'Codex', selected: true })).toBeInTheDocument();
    expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toEqual(['Codex', 'Claude Code', 'OpenCode']);
    expect(screen.getByRole('heading', { name: 'Codex' })).toHaveClass('sr-only');
    expect(screen.getByRole('tablist')).toHaveAttribute('data-variant', 'line');
    expect(screen.getByRole('heading', { level: 2, name: 'Settings' })).toBeInTheDocument();
    expect(screen.getByText('$devteam-autopilot start')).toBeInTheDocument();
  });

  it('[spec:autopilot-readiness-settings#S6] copies exact commands without starting a run', async () => {
    const test = fixture();
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.spyOn(navigator.clipboard, 'writeText').mockImplementation(writeText);
    mount();
    await screen.findByRole('tab', { name: 'Codex', selected: true });
    await user.click(screen.getByRole('button', { name: 'Copy command' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Command copied'));
    expect(writeText).toHaveBeenCalledWith('$devteam-autopilot start');
    expect(test.setKeepAwake).not.toHaveBeenCalled();
    await user.click(screen.getByRole('tab', { name: 'Claude Code' }));
    await user.click(screen.getByRole('button', { name: 'Copy command' }));
    expect(writeText).toHaveBeenLastCalledWith('/devteam:autopilot start');
    await user.click(screen.getByRole('tab', { name: 'OpenCode' }));
    await user.click(screen.getByRole('button', { name: 'Copy command' }));
    expect(writeText).toHaveBeenLastCalledWith('/devteam:autopilot start');
  });

  it('[spec:autopilot-readiness-settings#S6] reports a clipboard failure without starting a run', async () => {
    const test = fixture();
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('blocked'));
    mount();
    await screen.findByRole('tab', { name: 'Codex', selected: true });
    await user.click(screen.getByRole('button', { name: 'Copy command' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Could not copy the command');
    expect(test.setKeepAwake).not.toHaveBeenCalled();
  });

  it('[spec:autopilot-readiness-settings#S1] turns the confirmed keep-awake state on', async () => {
    const test = fixture();
    mount();
    const toggle = await screen.findByRole('switch', { name: 'Keep this computer awake during Auto Pilot' });
    await userEvent.setup().click(toggle);
    await waitFor(() => expect(toggle).toBeChecked());
    expect(test.setKeepAwake).toHaveBeenCalledWith(true);
    await userEvent.setup().click(toggle);
    await waitFor(() => expect(toggle).not.toBeChecked());
    expect(test.setKeepAwake).toHaveBeenLastCalledWith(false);
  });

  it('[spec:autopilot-readiness-settings#S3] disables an unknown state and retries a read', async () => {
    const test = fixture();
    test.keepAwakeState.mockRejectedValueOnce(new Error('unavailable')).mockResolvedValueOnce({ active: false, supported: true, platform: 'darwin' });
    mount();
    const toggle = screen.getByRole('switch', { name: 'Keep this computer awake during Auto Pilot' });
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not read the keep-awake setting. Try again.');
    expect(toggle).toBeDisabled();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(toggle).toBeEnabled());
  });

  it('[spec:autopilot-readiness-settings#S3] preserves a confirmed state after a failed write', async () => {
    const test = fixture();
    test.setKeepAwake.mockResolvedValue({ ok: false, message: 'keep_awake_failed', state: { active: false, supported: true, platform: 'darwin' } });
    mount();
    const toggle = await screen.findByRole('switch', { name: 'Keep this computer awake during Auto Pilot' });
    await userEvent.setup().click(toggle);
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not change the keep-awake setting. Try again.');
    expect(toggle).not.toBeChecked();
    expect(toggle).toBeEnabled();
  });

  it('[spec:autopilot-readiness-settings#S3] keeps a confirmed active switch on after a failed stop and permits retry', async () => {
    const test = fixture();
    test.keepAwakeState.mockResolvedValue({ active: true, supported: true, platform: 'darwin' });
    test.setKeepAwake.mockResolvedValueOnce({ ok: false, message: 'keep_awake_failed', state: { active: true, supported: true, platform: 'darwin' } });
    test.setKeepAwake.mockResolvedValueOnce({ ok: true, state: { active: false, supported: true, platform: 'darwin' } });
    mount();
    const toggle = await screen.findByRole('switch', { name: 'Keep this computer awake during Auto Pilot' });
    expect(toggle).toBeChecked();
    await userEvent.setup().click(toggle);
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not change the keep-awake setting. Try again.');
    expect(toggle).toBeChecked();
    expect(toggle).toBeEnabled();
    await userEvent.setup().click(toggle);
    await waitFor(() => expect(toggle).not.toBeChecked());
    expect(test.setKeepAwake).toHaveBeenLastCalledWith(false);
  });

  it('[spec:autopilot-readiness-settings#S3] disables the control after an unconfirmed write and recovers on retry', async () => {
    const test = fixture();
    test.setKeepAwake.mockResolvedValueOnce({ ok: false, message: 'keep_awake_failed', state: null });
    mount();
    const toggle = await screen.findByRole('switch', { name: 'Keep this computer awake during Auto Pilot' });
    await userEvent.setup().click(toggle);
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not change the keep-awake setting. Try again.');
    expect(toggle).toBeDisabled();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(toggle).toBeEnabled());
  });

  it('[spec:autopilot-readiness-settings#S4] leaves the unsupported platform switch disabled', async () => {
    fixture('other');
    mount();
    const toggle = await screen.findByRole('switch', { name: 'Keep this computer awake during Auto Pilot' });
    expect(toggle).toBeDisabled();
    expect(screen.getByText('Keep-awake control is available on macOS and Windows.')).toBeInTheDocument();
  });

  it('[spec:autopilot-readiness-settings#S7] localizes the global Settings order', async () => {
    fixture('win32');
    mount('pt-BR');
    await waitFor(() => expect(screen.getByRole('switch', { name: 'Manter este computador acordado durante o Auto Pilot' })).toBeEnabled());
    expect(screen.getAllByRole('heading', { level: 3 }).map((heading) => heading.textContent)).toEqual(['App', 'Atualizações automáticas', 'Auto Pilot']);
    expect(screen.getByText(/conecte o notebook à energia/i)).toBeInTheDocument();
    expect(screen.getByText(/Ao terminar, desligue esta opção ou encerre o app/)).toBeInTheDocument();
  });
});
