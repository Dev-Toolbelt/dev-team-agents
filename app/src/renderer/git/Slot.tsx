import { Fragment, type ReactNode } from 'react';

/**
 * A translated sentence with elements inside it: `{name}` in the text is replaced by the element of that name, so the
 * word order stays the translator's and the element (a path, a command, a branch name) is shown as received.
 */
export function Slot({ text, slots }: { text: string; slots: Readonly<Record<string, ReactNode>> }) {
  return (
    <>
      {text.split(/(\{\w+\})/).map((part, index) => {
        const name = /^\{(\w+)\}$/.exec(part)?.[1];
        const node = name !== undefined ? slots[name] : undefined;
        return node !== undefined ? <Fragment key={index}>{node}</Fragment> : part;
      })}
    </>
  );
}
