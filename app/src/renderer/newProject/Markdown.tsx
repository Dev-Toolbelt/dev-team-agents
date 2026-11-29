import { createElement, memo } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';

import { cn } from '@/lib/utils';

type Tag = 'h1' | 'h2' | 'h3' | 'h4' | 'p' | 'ul' | 'ol' | 'li' | 'blockquote' | 'code' | 'pre' | 'th' | 'td';
type ElementProps = { className?: string | undefined; node?: unknown };

/** An element with the app's classes; the parser's `node` is not an attribute and is dropped. */
function styled(tag: Tag, base: string): (props: ElementProps) => React.ReactElement {
  return function Styled(props) {
    const attributes: ElementProps = { ...props };
    delete attributes.node;
    return createElement(tag, { ...attributes, className: cn(base, props.className) });
  };
}

/**
 * Only the elements a document needs, styled with the app's tokens. Nothing here can navigate or
 * load anything: raw HTML is never parsed (no `rehype-raw`), a link keeps its text and loses its
 * target, and an image is not rendered. The renderer's policy (`main/security.ts`) forbids both,
 * and a client document is untrusted text.
 */
const COMPONENTS: Components = {
  a: ({ children }) => <span className="underline decoration-dotted underline-offset-2">{children}</span>,
  img: () => null,
  h1: styled('h1', 'mt-4 mb-2 text-xl font-semibold first:mt-0'),
  h2: styled('h2', 'mt-4 mb-2 text-lg font-semibold first:mt-0'),
  h3: styled('h3', 'mt-3 mb-1.5 text-base font-semibold first:mt-0'),
  h4: styled('h4', 'mt-3 mb-1 text-sm font-semibold first:mt-0'),
  p: styled('p', 'my-2 leading-relaxed'),
  ul: styled('ul', 'my-2 list-disc pl-5'),
  ol: styled('ol', 'my-2 list-decimal pl-5'),
  li: styled('li', 'my-0.5'),
  blockquote: styled('blockquote', 'my-2 border-l-2 pl-3 text-muted-foreground'),
  hr: () => <hr className="my-4 border-border" />,
  code: styled('code', 'rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]'),
  pre: styled('pre', 'my-2 overflow-x-auto rounded-md bg-muted p-3 font-mono text-xs [&_code]:bg-transparent [&_code]:p-0'),
  table: ({ children }) => (
    <div className="my-3 overflow-x-auto">
      <table className="w-full border-collapse text-left text-sm">{children}</table>
    </div>
  ),
  th: styled('th', 'border-b bg-muted/50 px-2 py-1 font-medium'),
  td: styled('td', 'border-b px-2 py-1 align-top'),
};

/** Memoized: parsing a document is the costly part, and its text does not change while a run goes on. */
export const Markdown = memo(function Markdown({ source }: { source: string }) {
  return (
    <div className="text-sm break-words">
      <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml components={COMPONENTS} urlTransform={() => ''}>
        {source}
      </ReactMarkdown>
    </div>
  );
});
