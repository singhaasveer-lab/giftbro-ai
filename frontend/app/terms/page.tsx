import { LegalPage, type LegalSection } from "@/components/legal/LegalPage";

export const metadata = { title: "Terms · GiftBro AI" };

const SECTIONS: LegalSection[] = [
  {
    heading: "What GiftBro is",
    body: [
      "GiftBro suggests gift ideas and helps you organise them. It is a personal project, not a shop. It does not sell anything, and its ideas are not verified product listings.",
    ],
  },
  {
    heading: "Prices and stores",
    body: [
      "Any price shown is an estimate or a share of your budget. Real prices, stock and delivery are decided by the stores you visit. Check the details there before you buy.",
    ],
  },
  {
    heading: "Using the site",
    body: [
      "Use GiftBro for yourself and lawfully. Do not try to break it, overload it, or get into other people's accounts. Keep your password private and choose a strong one; you are responsible for what is done with your account.",
      "You own what you save. You are responsible for having a good reason to keep notes about other people, and for keeping them respectful.",
    ],
  },
  {
    heading: "No guarantees",
    body: [
      "GiftBro is provided as it is. It may be slow, change, or be offline at times, because it runs on a personal setup. Gift ideas may be unsuitable, so use your own judgement, especially about allergies and safety.",
      "To the extent the law allows, the operator is not liable for losses that come from using, or being unable to use, GiftBro.",
    ],
  },
  {
    heading: "Closing an account",
    body: [
      "You can delete your account at any time from the dashboard. Accounts that break these terms may be disabled.",
    ],
  },
  {
    heading: "The code",
    body: ["GiftBro's source code is open under the MIT licence at github.com/singhaasveer-lab/giftbro-ai."],
  },
  {
    heading: "Changes",
    body: ["These terms may change. The date at the top shows when they last did. Continuing to use GiftBro after a change means you accept it."],
  },
];

export default function TermsPage() {
  return (
    <LegalPage
      eyebrow="Terms"
      title="The terms of using GiftBro"
      updated="16 December 2026"
      intro="Please read these before you create an account. They are short on purpose."
      sections={SECTIONS}
    />
  );
}
