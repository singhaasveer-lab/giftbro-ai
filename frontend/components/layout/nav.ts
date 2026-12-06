export type NavItem = {
  href: string;
  label: string;
  /** Pages whose backend is not built yet are labelled honestly. */
  preview?: boolean;
};

/**
 * Primary navigation. Derived from the Stitch header (Home, AI Assistant, Recommendations,
 * Gift Bundler, Surprise Me, Recipient Memory, Studio, Dashboard), reduced to the pages that exist.
 * "Discover" is the recommendation flow. Gift memory, gift history, the wishlist and saved bundles live under the Dashboard
 * (deep links: /dashboard?tab=memory|history|wishlist|bundles|recipients), so they are one click away without a crowded bar.
 */
export const NAV_ITEMS: NavItem[] = [
  { href: "/", label: "Home" },
  { href: "/discover", label: "Discover" },
  { href: "/bundler", label: "Bundler" },
  { href: "/studio", label: "Studio" },
  { href: "/dashboard", label: "Dashboard" },
];

export function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}
