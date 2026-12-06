"use client";

import Link from "next/link";
import { ArrowRight, Compass, MessageCircle, PenTool, Scale, Search, UserRound } from "lucide-react";
import { RevealOnScroll, StaggerContainer, StaggerItem } from "@/components/motion/primitives";
import { AnimatedCard } from "@/components/motion/interactive";
import { Badge, Card } from "@/components/ui";

const steps = [
  { icon: MessageCircle, title: "Tell it in your words", text: "Describe the person, occasion and budget in one message. GiftBro extracts what you already said." },
  { icon: UserRound, title: "Answer only what's missing", text: "A couple of short questions, each skippable. Change any preference at any time." },
  { icon: Search, title: "Search connected retailers", text: "GiftBro searches the retailers that are connected and shows each price with its source and check time." },
];

const pillars = [
  { icon: Compass, title: "Discover", text: "Real products from connected retailers, ranked for the recipient rather than by price alone.", href: "/discover", cta: "Start a conversation", preview: false },
  { icon: Scale, title: "Compare", text: "When the same product is found at more than one retailer, see every verified offer side by side.", href: "/discover", cta: "Try it", preview: false },
  { icon: PenTool, title: "Create", text: "Personal gift concepts, written messages and a bundler that keeps a budget honest. No account needed.", href: "/studio", cta: "Open the Studio" },
];

export function Features() {
  return (
    <>
      <section className="mx-auto w-full max-w-[1440px] px-margin-mobile pb-16 md:px-gutter" aria-labelledby="how">
        <RevealOnScroll>
          <p className="text-label-sm uppercase tracking-wider text-secondary">How it works</p>
          <h2 id="how" className="mt-2 text-headline-lg-mobile text-primary-container sm:text-headline-lg">
            A short conversation, then a real search
          </h2>
        </RevealOnScroll>
        <StaggerContainer inView className="mt-8 grid gap-6 md:grid-cols-3">
          {steps.map(({ icon: Icon, title, text }, i) => (
            <StaggerItem key={title} className="h-full">
              <Card className="h-full p-6">
                <div className="flex items-center gap-3">
                  <span className="grid h-11 w-11 place-items-center rounded-full bg-primary-container text-champagne">
                    <Icon size={20} aria-hidden />
                  </span>
                  <span className="font-display text-headline-sm text-secondary">0{i + 1}</span>
                </div>
                <h3 className="mt-4 font-display text-headline-sm text-primary-container">{title}</h3>
                <p className="mt-1.5 text-body-md text-on-surface-variant">{text}</p>
              </Card>
            </StaggerItem>
          ))}
        </StaggerContainer>
      </section>

      <section className="mx-auto w-full max-w-[1440px] px-margin-mobile md:px-gutter" aria-labelledby="pillars">
        <RevealOnScroll>
          <p className="text-label-sm uppercase tracking-wider text-secondary">What you can do</p>
          <h2 id="pillars" className="mt-2 text-headline-lg-mobile text-primary-container sm:text-headline-lg">
            Discover, compare, create
          </h2>
        </RevealOnScroll>
        <StaggerContainer inView className="mt-8 grid gap-6 md:grid-cols-3">
          {pillars.map(({ icon: Icon, title, text, href, cta, preview }) => (
            <StaggerItem key={title} className="h-full">
              <AnimatedCard className="h-full">
                <Card className="flex h-full flex-col p-6">
                  <div className="flex items-center justify-between">
                    <span className="grid h-11 w-11 place-items-center rounded-full bg-lavender text-primary-container">
                      <Icon size={20} aria-hidden />
                    </span>
                    {preview && <Badge tone="preview">Preview</Badge>}
                  </div>
                  <h3 className="mt-4 font-display text-headline-sm text-primary-container">{title}</h3>
                  <p className="mt-1.5 flex-1 text-body-md text-on-surface-variant">{text}</p>
                  <Link
                    href={href}
                    className="mt-5 inline-flex items-center gap-1.5 text-label-lg text-primary-container underline-offset-4 hover:underline"
                  >
                    {cta} <ArrowRight size={14} aria-hidden />
                  </Link>
                </Card>
              </AnimatedCard>
            </StaggerItem>
          ))}
        </StaggerContainer>
      </section>
    </>
  );
}
