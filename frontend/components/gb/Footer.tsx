import Link from "next/link";
import { NAV_ITEMS } from "@/components/layout/nav";
import { GbContainer } from "./Layout";
import { GbWordmark } from "./Nav";

/**
 * Footer: a burgundy monolith with a ghosted wordmark. Only claims the product can back up.
 * No quote, newsletter, legal pages that do not exist, or unverified promises.
 */
export function GbFooter() {
  return (
    <footer className="relative mt-6 overflow-hidden rounded-t-[2.5rem] bg-burgundy pb-28 pt-12 text-cream md:mt-8 md:pb-12 md:pt-16">
      <span
        aria-hidden
        data-watermark=""
        className="pointer-events-none absolute -bottom-10 left-1/2 -translate-x-1/2 select-none whitespace-nowrap font-editorial text-[26vw] font-extrabold leading-none tracking-[-0.05em] text-cream/[0.06] xl:text-[22rem]"
      >
        GiftBro
      </span>
      <GbContainer className="relative flex flex-col gap-8 lg:flex-row lg:items-start lg:justify-between lg:gap-12">
        <div className="max-w-md">
          <GbWordmark tone="cream" className="text-3xl" />
          <p className="mt-5 text-[1.0625rem] leading-relaxed text-cream/90">
            GiftBro helps you understand who you are gifting, remembers the preferences you approve, suggests personalised gift ideas, and helps
            you organise them and create something thoughtful.
          </p>
        </div>
        {/* Four links: one row on desktop (never wraps), a tidy 2x2 grid on phones, one row again from sm up */}
        <nav aria-label="Footer" className="grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-4 lg:flex lg:flex-none lg:flex-nowrap lg:items-center lg:gap-x-2">
          {NAV_ITEMS.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className="inline-flex min-h-11 items-center whitespace-nowrap rounded-full px-4 text-[0.9375rem] font-semibold text-cream transition-colors duration-[140ms] hover:bg-cream/12 focus-visible:bg-cream/12 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-powder"
            >
              {item.label}
            </Link>
          ))}
        </nav>
      </GbContainer>
      <GbContainer className="relative mt-10">
        <p className="meta text-cream/85">Gift ideas are not verified product listings. Prices and availability are determined by the stores you visit.</p>
        <nav aria-label="Legal" className="mt-3 flex gap-5 text-[0.9375rem] font-semibold">
          <Link href="/privacy" className="inline-flex min-h-11 items-center text-cream underline underline-offset-4 hover:text-powder focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-powder">
            Privacy
          </Link>
          <Link href="/terms" className="inline-flex min-h-11 items-center text-cream underline underline-offset-4 hover:text-powder focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-powder">
            Terms
          </Link>
        </nav>
      </GbContainer>
    </footer>
  );
}
