/**
 * A project's mark (ADR-0124): its uploaded image, otherwise its initials on its color.
 * Decorative: it always sits beside the project's name, or inside a control that names it.
 */
import { cn } from '@/lib/utils';
import { PROJECT_ICON_COLORS, projectInitials, type ProjectIcon as ProjectIconData } from '../../shared/projectIcons.js';

export function ProjectIcon({
  icon,
  name,
  className,
}: {
  icon: ProjectIconData;
  name: string;
  /** Size and text size; the default is the size of a table or list row. */
  className?: string;
}) {
  return (
    <span
      aria-hidden="true"
      data-project-icon={icon.color}
      className={cn(
        'inline-flex size-6 shrink-0 items-center justify-center overflow-hidden rounded-md text-[10px] leading-none font-semibold text-white select-none',
        className,
      )}
      style={icon.image === null ? { backgroundColor: PROJECT_ICON_COLORS[icon.color] } : undefined}
    >
      {icon.image === null ? projectInitials(name) : <img src={icon.image} alt="" draggable={false} className="size-full object-cover" />}
    </span>
  );
}
