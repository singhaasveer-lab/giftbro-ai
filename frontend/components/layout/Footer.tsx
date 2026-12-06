import Link from "next/link";
import { Wordmark } from "./Header";
import { NAV_ITEMS } from "./nav";

/**
 * Footer. Stitch layout (brand + tagline, link columns, legal row) with truthful content only:
 * no newsletter (no backend), no legal pages that do not exist, no privacy/security claims.
 */
export function Footer() {
  return (
    <footer className="mt-24 border-t border-outline-variant/60 bg-surface-container-low">
      <div className="mx-auto grid max-w-[1440px] gap-10 px-margin-mobile py-12 md:grid-cols-[1.4fr_1fr_1fr] md:px-gutter">
        <div className="max-w-sm">
          <Wordmark />
          <p className="mt-4 font-display text-title-lg italic text-secondary">
            &ldquo;Every great gift starts with understanding someone.&rdquo;
          </p>
          <p className="mt-3 text-body-md text-on-surface-variant">
            GiftBro asks a few questions, builds a search brief, and looks for real products at the retailers that
            are connected, showing each price with its source and check time.
          </p>
        </div>

        <nav aria-label="Footer">
          <h2 className="font-sans text-label-lg uppercase tracking-wider text-on-surface">Explore</h2>
          <ul className="mt-4 space-y-2.5">
            {NAV_ITEMS.map((item) => (
              <li key={item.href}>
                <Link href={item.href} className="text-body-md text-on-surface-variant transition-colors hover:text-primary-container">
                  {item.label}
                  {item.preview && <span className="ml-2 text-label-sm uppercase text-tertiary">Preview</span>}
                </Link>
              </li>
            ))}
          </ul>
        </nav>

        <div>
          <h2 className="font-sans text-label-lg uppercase tracking-wider text-on-surface">About this build</h2>
          <ul className="mt-4 space-y-2.5 text-body-md text-on-surface-variant">
            <li>Products and prices appear only from retailer integrations that are connected and configured.</li>
            <li>Prices and stock can change; final details are confirmed on the retailer&apos;s site.</li>
            <li>Pages marked Preview use sample data.</li>
          </ul>
        </div>
      </div>
      <div className="border-t border-outline-variant/60">
        <p className="mx-auto max-w-[1440px] px-margin-mobile py-5 text-body-sm text-on-surface-variant md:px-gutter">
          © GiftBro AI
        </p>
      </div>
    </footer>
  );
}
