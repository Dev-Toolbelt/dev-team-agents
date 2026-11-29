/** What the file preview window may load: the one file, and for a PDF the built-in viewer's own pages. */
import { pathToFileURL } from 'node:url';

import { describe, expect, it, vi } from 'vitest';

vi.mock('electron', () => ({ BrowserWindow: class {}, session: { fromPartition: vi.fn() } }));

import { filePreviewWebPreferences, isFilePreviewRequestAllowed, prepareFilePreview } from '../src/main/filePreview.js';
import { PREVIEW_PROXY, PREVIEW_WEBRTC_POLICY } from '../src/main/workflowPreview.js';

const FILE = '/work/site/client-inputs/briefing/brief.pdf';
const url = pathToFileURL(FILE).href;

describe('isFilePreviewRequestAllowed', () => {
  it('lets the file itself through, with or without a fragment or a query', () => {
    for (const kind of ['image', 'audio', 'pdf'] as const) {
      expect(isFilePreviewRequestAllowed(url, FILE, kind)).toBe(true);
      expect(isFilePreviewRequestAllowed(`${url}#page=2`, FILE, kind)).toBe(true);
    }
  });

  it('refuses every other file, however it is spelled', () => {
    for (const other of [
      pathToFileURL('/work/site/client-inputs/briefing/other.pdf').href,
      pathToFileURL('/work/site/client-inputs/briefing/brief.pdf.bak').href,
      pathToFileURL('/work/site/client-inputs/briefing/').href,
      pathToFileURL('/Users/you/.ssh/id_rsa').href,
      'file:///work/site/client-inputs/briefing/../briefing/../../../../etc/passwd',
    ]) {
      expect(isFilePreviewRequestAllowed(other, FILE, 'pdf'), other).toBe(false);
    }
  });

  it('refuses the network and anything that is not a URL', () => {
    for (const other of ['https://example.com/a.png', 'http://127.0.0.1:8080/', 'ws://example.com', 'ftp://example.com/a', 'not a url', '']) {
      for (const kind of ['image', 'audio', 'pdf'] as const) expect(isFilePreviewRequestAllowed(other, FILE, kind), other).toBe(false);
    }
  });

  it("opens the built-in PDF viewer's own pages for a PDF only", () => {
    const viewer = ['chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/index.html', 'chrome://resources/js/assert.js'];
    for (const page of viewer) {
      expect(isFilePreviewRequestAllowed(page, FILE, 'pdf')).toBe(true);
      expect(isFilePreviewRequestAllowed(page, FILE, 'image')).toBe(false);
      expect(isFilePreviewRequestAllowed(page, FILE, 'audio')).toBe(false);
    }
    expect(isFilePreviewRequestAllowed('chrome-extension://someoneelsesextensionidaaaaaaaaaaaaa/index.html', FILE, 'pdf')).toBe(false);
    expect(isFilePreviewRequestAllowed('chrome://settings/', FILE, 'pdf')).toBe(false);
  });

  it('allows data URLs and only local blobs', () => {
    expect(isFilePreviewRequestAllowed('data:image/png;base64,AAAA', FILE, 'image')).toBe(true);
    expect(isFilePreviewRequestAllowed('blob:null/1f0e', FILE, 'image')).toBe(true);
    expect(isFilePreviewRequestAllowed('blob:https://example.com/1f0e', FILE, 'image')).toBe(false);
  });
});

describe('filePreviewWebPreferences', () => {
  it('keeps every window flag, and turns plugins on for a PDF alone', () => {
    for (const kind of ['image', 'audio', 'pdf'] as const) {
      const prefs = filePreviewWebPreferences(kind, true);
      expect(prefs).toMatchObject({ contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true, webviewTag: false, devTools: false });
      expect('preload' in prefs).toBe(false);
      expect(prefs.plugins).toBe(kind === 'pdf' ? true : undefined);
    }
  });
});

describe('prepareFilePreview', () => {
  it('closes the network and denies permissions before it loads the file', async () => {
    const order: string[] = [];
    let filter: ((details: { url: string }, callback: (answer: { cancel: boolean }) => void) => void) | null = null;
    const preview = {
      setProxy: vi.fn(() => {
        order.push('proxy');
        return Promise.resolve();
      }),
      setPermissionRequestHandler: vi.fn(),
      setPermissionCheckHandler: vi.fn(),
      on: vi.fn(),
      webRequest: {
        onBeforeRequest: vi.fn((listener: typeof filter) => {
          filter = listener;
        }),
      },
    };
    const contents = {
      setWebRTCIPHandlingPolicy: vi.fn(() => order.push('webrtc')),
      setWindowOpenHandler: vi.fn(),
      on: vi.fn(),
      loadURL: vi.fn(() => {
        order.push('load');
        return Promise.resolve();
      }),
    };
    await prepareFilePreview(preview as never, contents, FILE, 'image');

    expect(order).toEqual(['proxy', 'webrtc', 'load']);
    expect(preview.setProxy).toHaveBeenCalledWith({ ...PREVIEW_PROXY });
    expect(contents.setWebRTCIPHandlingPolicy).toHaveBeenCalledWith(PREVIEW_WEBRTC_POLICY);
    expect(contents.loadURL).toHaveBeenCalledWith(url);
    const deny = contents.setWindowOpenHandler.mock.calls[0]?.[0] as (() => unknown) | undefined;
    expect(deny?.()).toEqual({ action: 'deny' });

    const answers: boolean[] = [];
    for (const asked of [url, 'https://example.com/x']) filter!({ url: asked }, (answer) => answers.push(answer.cancel));
    expect(answers).toEqual([false, true]);
  });
});
