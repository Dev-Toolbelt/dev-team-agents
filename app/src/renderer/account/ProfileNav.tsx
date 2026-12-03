import { useEffect, useState } from 'react';

export interface NavItem {
  readonly id: string;
  readonly label: string;
}

/**
 * Real anchors to the groups, the visible one highlighted. Under 700px it is a scrollable
 * strip above the groups. Scrolling is done here, not by the browser's hash navigation, so
 * the page's address never changes.
 */
export function ProfileNav({ label, items }: { label: string; items: readonly NavItem[] }) {
  const [active, setActive] = useState<string | null>(items[0]?.id ?? null);

  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return undefined;
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (visible !== undefined) setActive(visible.target.id);
      },
      { rootMargin: '0px 0px -60% 0px' },
    );
    for (const item of items) {
      const element = document.getElementById(item.id);
      if (element !== null) observer.observe(element);
    }
    return () => observer.disconnect();
  }, [items]);

  return (
    <nav aria-label={label} className="min-[700px]:sticky min-[700px]:top-0 min-[700px]:self-start">
      <ul className="flex gap-1 overflow-x-auto pb-1 min-[700px]:flex-col min-[700px]:overflow-visible min-[700px]:pb-0">
        {items.map((item) => (
          <li key={item.id} className="shrink-0">
            <a
              href={`#${item.id}`}
              aria-current={active === item.id ? 'location' : undefined}
              className={`block rounded-md px-3 py-2 text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 max-[700px]:py-2.5 ${
                active === item.id ? 'bg-muted font-medium text-tab-active' : 'text-muted-foreground hover:bg-muted/60'
              }`}
              onClick={(event) => {
                event.preventDefault();
                setActive(item.id);
                document.getElementById(item.id)?.scrollIntoView?.({ block: 'start' });
              }}
            >
              {item.label}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}
