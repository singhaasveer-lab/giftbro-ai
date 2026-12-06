import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { DemoReveal } from "./DemoReveal";

// Visual-testing page for the Gift Reveal. It serves labelled DEMO DATA only and returns 404 unless the
// server was started with GIFTBRO_DEMO_FIXTURES=1, so the normal app never exposes it.
export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Gift reveal (demo data)", robots: { index: false, follow: false } };

export default function DemoRevealPage() {
  if (process.env.GIFTBRO_DEMO_FIXTURES !== "1") notFound();
  return <DemoReveal />;
}
