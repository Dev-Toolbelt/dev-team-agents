import { describe, expect, it } from 'vitest';

import { nativeNotificationOptions } from '../src/main/nativeNotification.js';

describe('nativeNotificationOptions', () => {
  it('uses the Dev Team sound in a complete Windows toast payload', () => {
    const options = nativeNotificationOptions({
      platform: 'win32',
      title: 'Store & <project>\u0000',
      body: 'Review "this" > that\u000B',
      persistent: false,
      dismissLabel: "Close & 'dismiss'\u0000",
    });

    expect(options).toMatchObject({ title: 'Store & <project>\u0000', body: 'Review "this" > that\u000B' });
    expect(options.toastXml).toBe('<toast><visual><binding template="ToastGeneric"><text>Store &amp; &lt;project&gt;</text><text>Review &quot;this&quot; &gt; that</text></binding></visual><audio src="ms-winsoundevent:Notification.IM"/></toast>');
    expect(options.timeoutType).toBeUndefined();
  });

  it('keeps critical Windows notifications persistent with a localized dismiss action', () => {
    const options = nativeNotificationOptions({
      platform: 'win32',
      title: 'Critical',
      body: 'Needs attention',
      persistent: true,
      dismissLabel: 'Dispensar & <agora>',
    });

    expect(options.toastXml).toContain('<toast scenario="reminder">');
    expect(options.toastXml).toContain('<action activationType="system" arguments="dismiss" content="Dispensar &amp; &lt;agora&gt;"/>');
    expect(options.toastXml).toContain('ms-winsoundevent:Notification.IM');
  });

  it('uses Ping on macOS while retaining persistent notification behavior', () => {
    expect(nativeNotificationOptions({
      platform: 'darwin',
      title: 'Dev Team Agents',
      body: 'Done',
      persistent: true,
      dismissLabel: 'Close',
    })).toEqual({ title: 'Dev Team Agents', body: 'Done', timeoutType: 'never', sound: 'Ping' });
  });

  it('keeps the platform default sound elsewhere', () => {
    expect(nativeNotificationOptions({
      platform: 'linux',
      title: 'Dev Team Agents',
      body: 'Done',
      persistent: false,
      dismissLabel: 'Close',
    })).toEqual({ title: 'Dev Team Agents', body: 'Done' });
  });
});
