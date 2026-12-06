import { GbButtonLink, GbContainer } from "@/components/gb";

export const metadata = { title: "Page not found · GiftBro AI" };

export default function NotFound() {
  return (
    <GbContainer className="py-16 md:py-24">
      <h1 className="font-editorial text-5xl font-semibold tracking-[-0.03em] text-burgundy">Page not found</h1>
      <p className="mt-4 max-w-prose text-base leading-relaxed text-ink">There is nothing at this address. It may have moved, or the link may be mistyped.</p>
      <div className="mt-8 flex flex-wrap gap-3">
        <GbButtonLink href="/">Go to the homepage</GbButtonLink>
        <GbButtonLink href="/discover" variant="ai">Find gift ideas</GbButtonLink>
      </div>
    </GbContainer>
  );
}
