export interface NativeNotificationInput {
  readonly platform: NodeJS.Platform;
  readonly title: string;
  readonly body: string;
  readonly persistent: boolean;
  readonly dismissLabel: string;
}

export interface NativeNotificationOptions {
  readonly title: string;
  readonly body: string;
  readonly sound?: string;
  readonly timeoutType?: 'never';
  readonly toastXml?: string;
}

export function nativeNotificationOptions(input: NativeNotificationInput): NativeNotificationOptions {
  const common = {
    title: input.title,
    body: input.body,
    ...(input.persistent ? { timeoutType: 'never' as const } : {}),
  };
  if (input.platform === 'win32') {
    return { ...common, toastXml: windowsToastXml(input) };
  }
  if (input.platform === 'darwin') return { ...common, sound: 'Ping' };
  return common;
}

function windowsToastXml(input: NativeNotificationInput): string {
  const persistence = input.persistent
    ? `<actions><action activationType="system" arguments="dismiss" content="${escapeXml(input.dismissLabel)}"/></actions>`
    : '';
  return `<toast${input.persistent ? ' scenario="reminder"' : ''}><visual><binding template="ToastGeneric"><text>${escapeXml(input.title)}</text><text>${escapeXml(input.body)}</text></binding></visual>${persistence}<audio src="ms-winsoundevent:Notification.IM"/></toast>`;
}

function escapeXml(value: string): string {
  return Array.from(value)
    .filter((character) => {
      const codePoint = character.codePointAt(0)!;
      return codePoint === 0x9 || codePoint === 0xA || codePoint === 0xD
        || (codePoint >= 0x20 && codePoint <= 0xD7FF)
        || (codePoint >= 0xE000 && codePoint <= 0xFFFD)
        || codePoint >= 0x10000;
    })
    .map((character) => ({
      '<': '&lt;',
      '>': '&gt;',
      '&': '&amp;',
      '"': '&quot;',
      "'": '&apos;',
    })[character] ?? character)
    .join('');
}
