import { LegalPage, type LegalSection } from "@/components/legal/LegalPage";

export const metadata = { title: "Privacy · GiftBro AI" };

const SECTIONS: LegalSection[] = [
  {
    heading: "Who runs GiftBro",
    body: [
      "GiftBro is a personal project run by Aasveer Singh. Questions, requests and problems can be raised at github.com/singhaasveer-lab/giftbro-ai/issues.",
    ],
  },
  {
    heading: "Using GiftBro without an account",
    body: [
      "Discover, the Gift Bundler and the Studio work without signing in. What you type there is sent to GiftBro's server to build ideas. Conversations are held in the server's temporary memory while you use the site and are not saved to any account. Hearts you tap are kept only in your own browser.",
    ],
  },
  {
    heading: "What an account stores",
    body: [
      "If you create an account, GiftBro stores your e-mail address and a scrambled form of your password (the password itself is never kept). It also stores what you choose to save: recipients, notes about them that you approve, gift history, wishlist items, bundles and calendar occasions.",
      "Signing in sets a session cookie so the site knows it is you. It is needed for the account to work. GiftBro does not set advertising or tracking cookies.",
      "Notes about other people stay private to your account. Please keep them to what is useful for choosing a gift, and think before saving sensitive details about someone else, such as allergies.",
    ],
  },
  {
    heading: "AI models and analytics",
    body: [
      "At the time of writing, GiftBro does not send your text to an AI model, and it collects no usage analytics. If that changes, this page will be updated before it does.",
    ],
  },
  {
    heading: "Where your data lives",
    body: [
      "The website is served through Cloudflare. The account database is kept on the operator's own computer and reached through a Cloudflare Tunnel, so Cloudflare handles the traffic between the website and that database.",
      "The database is backed up in encrypted form. Backups expire and are removed after at most 30 days.",
    ],
  },
  {
    heading: "Your choices",
    body: [
      "In your dashboard you can download your data as a file, switch memory and reminders on or off, delete a recipient, and delete your whole account. Deleting removes your records straight away. Copies in backups disappear when those backups expire, within 30 days.",
      "Sign-in attempts are logged using scrambled values of the e-mail and address, only to stop password guessing.",
    ],
  },
  {
    heading: "Age",
    body: ["GiftBro is meant for people aged 18 or over."],
  },
  {
    heading: "Changes",
    body: ["If this notice changes in a way that matters, the date at the top changes too."],
  },
];

export default function PrivacyPage() {
  return (
    <LegalPage
      eyebrow="Privacy"
      title="How GiftBro handles your information"
      updated="16 December 2026"
      intro="Short version: GiftBro keeps only what you give it, uses it to suggest gifts, and lets you download or delete it."
      sections={SECTIONS}
    />
  );
}
