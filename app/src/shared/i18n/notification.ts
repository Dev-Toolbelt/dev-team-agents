/**
 * The native notification surface's text, by notification code (ADR-0078). Only codes whose
 * text needs nothing found inside the record's `message` get an entry, and an entry may use
 * only `{projectName}` and `{level}`; every other code shows its `message` as received.
 */

export const en = {
  'notification.health_check.never': 'The health check has never been run on this project! Click here to run it.',
  'notification.layout.upgrade_available':
    'This project still keeps its memory in .dev-team-agents/user-data — run `devteam upgrade` to move it into the store. Nothing moves until you do.',
} as const;

export const ptBR: Record<keyof typeof en, string> = {
  'notification.health_check.never': 'O health check nunca foi executado neste projeto! Clique aqui para executá-lo.',
  'notification.layout.upgrade_available':
    'Este projeto ainda guarda a memória em .dev-team-agents/user-data — execute `devteam upgrade` para movê-la para o store. Nada é movido até você fazer isso.',
};
