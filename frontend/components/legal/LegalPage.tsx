import { Eyebrow, GbContainer } from "@/components/gb";

export type LegalSection = { heading: string; body: string[] };

const anchor = (heading: string) => "legal-" + heading.replace(/[^a-z0-9]+/gi, "-").toLowerCase();

/** A plain reading page for the privacy notice and the terms. The wording is a draft and says so at the top. */
export function LegalPage({ eyebrow, title, updated, intro, sections }: { eyebrow: string; title: string; updated: string; intro: string; sections: LegalSection[] }) {
  return (
    <GbContainer className="py-10 md:py-14">
      <Eyebrow>{eyebrow}</Eyebrow>
      <h1 className="mt-2 font-editorial text-[clamp(2rem,5vw,3.5rem)] font-semibold leading-[1.05] tracking-[-0.03em] text-burgundy">{title}</h1>
      <p className="mt-3 text-[0.9375rem] text-ink/80">Last updated {updated}</p>
      <p role="note" className="mt-5 max-w-[44rem] rounded-plane bg-powder-wash px-4 py-3 text-ink">
        This is a plain-language draft. It describes what GiftBro does today and has not been reviewed by a lawyer.
      </p>
      <p className="mt-5 max-w-[44rem] text-ink">{intro}</p>
      <div className="mt-8 grid max-w-[44rem] gap-8">
        {sections.map((s) => (
          <section key={s.heading} aria-labelledby={anchor(s.heading)}>
            <h2 id={anchor(s.heading)} className="font-editorial text-[1.5rem] font-semibold text-burgundy">
              {s.heading}
            </h2>
            {s.body.map((p) => (
              <p key={p} className="mt-3 text-ink">
                {p}
              </p>
            ))}
          </section>
        ))}
      </div>
    </GbContainer>
  );
}
