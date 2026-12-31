/**
 * Text that leaves the machine in a run log, with anything shaped like a secret replaced by `[redacted]`.
 * A port of `_SECRET_PATTERNS` in `scripts/lib/devteam/tasks.py`, the CLI's rule, applied in the same order;
 * both run `tests/fixtures/redaction-samples.json`.
 */

const GIT_ID = /^[0-9a-f]{40}$/;

/** A long run is a secret when it mixes letters and digits; a 40-hex commit id is not one. */
const longToken = (token: string): string => (GIT_ID.test(token.replace(/=+$/, '')) || !(/\d/.test(token) && /[A-Za-z]/.test(token)) ? token : '[redacted]');

/** `pass is X` / `pwd is X`: masked only when X looks like a credential, not a word or a path. */
function barePass(match: string, word: string, verb: string, value: string): string {
  const bare = value.replace(/[.,;:!?)"']+$/, '');
  const looksSecret = /[^A-Za-z]/.test(bare) || (bare.toLowerCase() !== bare && bare.toUpperCase() !== bare);
  return value.includes('/') || !looksSecret ? match : `${word}${verb}[redacted]`;
}

const KEYWORD =
  '(?:[A-Za-z0-9]+[-_]){0,4}(?:api[-_]?key|access[-_]key|private[-_]key|secret[-_]key|secret|token|password|passwd|pwd|pass|senha|credentials?)(?:[-_][A-Za-z0-9]+){0,4}';

/** Names whose value is a secret whatever it looks like: `KEYWORD` and the ones its separators miss. */
const NAMED = `(?:passphrase|_authToken|_auth|AccountKey|SharedAccessKey|${KEYWORD})`;
/**
 * camelCase names (`accessToken`, `dbPassword`). Matched with case, so `maxTokens` or `secretary` stay readable; the
 * bounded prefix starts after a non-alphanumeric, which keeps a long run linear.
 */
const CAMEL = '(?<![A-Za-z0-9])[A-Za-z0-9]{0,64}[a-z0-9](?:Token|Password|Passwd|Pwd|Secret|ApiKey|AccessKey|SecretKey|PrivateKey|Passphrase)(?![A-Za-z0-9])';
const KEY_MARK = 'PRIVATE KEY(?: BLOCK)?-----';

type Replacement = string | ((match: string, ...groups: string[]) => string);

export const SECRET_PATTERNS: readonly (readonly [RegExp, Replacement])[] = [
  [new RegExp(`-----BEGIN [A-Z ]*${KEY_MARK}.*?(?:-----END [A-Z ]*${KEY_MARK}|$)`, 'gs'), '[redacted]'],
  // An END with no BEGIN: the start of the key was cut off, so everything before it is the key.
  [new RegExp(`^.*?-----END [A-Z ]*${KEY_MARK}`, 's'), '[redacted]'],
  [/(https:\/\/(?:hooks\.slack\.com\/(?:services|workflows|triggers)|discord(?:app)?\.com\/api\/webhooks|[A-Za-z0-9-]{1,63}\.webhook\.office\.com\/webhookb2)\/)(?!\[redacted\])[^\s"']+/gi, '$1[redacted]'],
  // The whole value under any scheme, quoted name or not; a `key="value"` parameter goes with it.
  [/\b(Authorization(?:\\?["'])?\s*[:=]\s*(?:\\?["'])?(?:(?:Bearer|Basic|Token)\s+)?)(?!\s|(?:(?:Bearer|Basic|Token)\s+)?\[redacted\])(?:=\\"(?:(?!\\")[^\r\n])*\\"|="[^"\r\n]*"|[^\r\n"'\\])+/gi, '$1[redacted]'],
  [/\bBearer\s+(?!\[redacted\])\S+/gi, 'Bearer [redacted]'],
  [/\b((?:mysql|mysqldump|mysqladmin|mariadb)\b[^\n]{0,200}?\s-p)(?=\S)[^\s"',;]+/gi, '$1[redacted]'],
  // A password holding `/`, `?` or `#`: everything up to the last `@`. A number after the colon is a port,
  // so `host:8080/@scope` is left alone.
  [/:\/\/[^\s"'/?#:@[]*:(?!\d{1,5}(?:[/?#\s"']|$))[^\s"'/?#@]*[/?#][^\s"']{0,500}@/g, '://[redacted]@'],
  // Userinfo in the authority (a token alone, `:password`, a password holding `@`). A later `@` in the
  // path or query is not reached.
  [/:\/\/(?!\[redacted\]@)[^\s"'/?#]*@/g, '://[redacted]@'],
  [/([?&](?:sig|signature|x-amz-signature)=)(?!\[redacted\])[^&\s"'#]+/gi, '$1[redacted]'],
  [/\b(ConvertTo-SecureString(?:\s+-[A-Za-z]+)*\s+)(?!-|\[redacted\])(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s"';|]+)/gi, '$1[redacted]'],
  [/\b(?:sk|pk|rk)[-_](?:live_|test_|proj-)?[A-Za-z0-9_-]{8,}/g, '[redacted]'],
  [/\b(?:ghp|gho|ghu|ghs|ghr|github_pat|glpat|xox[abprs])[-_][A-Za-z0-9_-]{8,}/g, '[redacted]'],
  [/\bhf_[A-Za-z0-9]{30,}/g, '[redacted]'],
  [/\bAKIA[0-9A-Z]{12,}\b/g, '[redacted]'],
  [/\bAIza[A-Za-z0-9_-]{30,}/g, '[redacted]'],
  [/\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+)?/g, '[redacted]'],
  // A quoted value goes whole, spaces and all, also between escaped quotes (`\"` to the next `\"`); one never
  // closed goes to the end of its line.
  [new RegExp(`\\b(${NAMED})((?:\\\\?["'])?\\s*[=:]\\s*)(\\\\?["'])(?!\\[redacted\\])(?:(?!\\3)(?:\\\\.|[^\\\\\\r\\n]))+(?:\\3)?`, 'gi'), '$1$2$3[redacted]$3'],
  [new RegExp(`\\b(${NAMED})((?:\\\\?["'])?\\s*[=:]\\s*(?:\\\\?["'])?)(?:(?!\\\\["'])[^\\s"',;])+`, 'gi'), '$1$2[redacted]'],
  [new RegExp(`(${CAMEL})((?:\\\\?["'])?\\s*[=:]\\s*)(\\\\?["'])(?!\\[redacted\\])(?:(?!\\3)(?:\\\\.|[^\\\\\\r\\n]))+(?:\\3)?`, 'g'), '$1$2$3[redacted]$3'],
  [new RegExp(`(${CAMEL})((?:\\\\?["'])?\\s*[=:]\\s*(?:\\\\?["'])?)(?:(?!\\\\["'])[^\\s"',;])+`, 'g'), '$1$2[redacted]'],
  [/\b((?:[A-Z0-9]+_)+(?:KEY|TOKEN|SECRET|PASSWORD|PASS|PWD)(?:_[A-Z0-9]+)*|[a-z0-9]+(?:_[a-z0-9]+)*_(?:key|token|secret|password))\s+(?![=:])[^\s"',;]+/g, '$1 [redacted]'],
  [/\b(password|passwd|senha)\s+(is|é|eh)\s+\S+/gi, '$1 $2 [redacted]'],
  [/\b(pass|pwd)(\s+(?:is|é|eh)\s+)(\S+)/gi, barePass],
  [/\b([A-Z][A-Z0-9_]*?(?:_(?:PASS|PASSWORD|SECRET|TOKEN|PWD)|(?<![A-Z0-9])PASS|PASSWORD|SECRET|TOKEN|PWD))(=["']?)(?:(?!\\["'])[^\s"',;])+/g, '$1$2[redacted]'],
  [/\b(curl\b[^\n]{0,200}?\s(?:-u\s*|--user[\s=]+)["']?[^\s:"']*:)[^\s"']+/gi, '$1[redacted]'],
  [/((?:^|\s)--?(?:password|passwd|pass|pwd|token|secret|api[-_]?key|access[-_]?key|auth[-_]?token)\s+)(?!-)(?:"[^"\n]*"|'[^'\n]*'|[^\s"',;]{6,})/gi, '$1[redacted]'],
  [/\b(gh\s+secret\s+set\b[^\n]{0,200}?\s(?:--body|-b)[\s=]+)(?:"[^"\n]*"|'[^'\n]*'|[^\s"']+)/gi, '$1[redacted]'],
  [/\b((?:echo|printf)\s+(?:-[neE]+\s+)?(?:["']%s["']\s+)?)(?:"[^"\n|]*"|'[^'\n|]*'|[^\s"'|]+)(\s*\|\s*(?:sudo\s+-S\b|gh\s+secret\s+set\b))/gi, '$1[redacted]$2'],
  [/\b([A-Z][A-Z0-9_]*_KEY=)(?:"[^"\n]*"|'[^'\n]*'|[^\s"',;]+)/g, '$1[redacted]'],
  [/\b(sshpass\b[^\n]{0,200}?\s-p\s*)\S+/gi, '$1[redacted]'],
  [/\b(redis-cli\b[^\n]{0,200}?\s(?:-a|--pass)\s+)\S+/gi, '$1[redacted]'],
  [/\b(docker\s+login\b[^\n]{0,200}?\s(?:-p\s*|--password[\s=]+))\S+/gi, '$1[redacted]'],
  [/\b((?:Set-)?Cookie\s*:\s*)[^\r\n"']+/gi, '$1[redacted]'],
  [/(?<![\w/.+-])[A-Za-z0-9+_-]{32,}={0,2}(?![\w/.])/g, longToken],
];

/**
 * The CLI's `_INVISIBLE` but for tab and newline, which a log keeps: control and format characters that would hide
 * a secret or a path from the patterns.
 */
// eslint-disable-next-line no-control-regex, no-misleading-character-class -- a set of code points to delete, not of characters as drawn
const INVISIBLE = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u2064\u2066-\u206f\ufe00-\ufe0f\ufeff\u{e0000}-\u{e007f}]/gu;

export const stripInvisible = (text: string): string => text.replace(INVISIBLE, '');

export function redact(text: string): string {
  return SECRET_PATTERNS.reduce((out, [pattern, replacement]) => (typeof replacement === 'string' ? out.replace(pattern, replacement) : out.replace(pattern, replacement)), text);
}
