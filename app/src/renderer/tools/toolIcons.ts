import { Palette, SearchCheck, Shapes, Wrench, type LucideIcon } from 'lucide-react';

const ICONS: Readonly<Record<string, LucideIcon>> = {
  'logo-kit': Shapes,
  'seo-guide': SearchCheck,
  'design-system': Palette,
};

/** The icon of a tool by its workflow name; a tool this app does not know gets the wrench. */
export function toolIcon(name: string): LucideIcon {
  return Object.hasOwn(ICONS, name) ? (ICONS[name] ?? Wrench) : Wrench;
}

/** The Tools button's own icon. */
export const TOOLS_BUTTON_ICON: LucideIcon = Wrench;
