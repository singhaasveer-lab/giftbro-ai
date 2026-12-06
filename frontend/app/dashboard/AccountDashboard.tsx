"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { GbButtonLink, Surface } from "@/components/gb";
import { account, type AccountUser, type DashboardData } from "@/lib/account-client";
import { useWishlist } from "@/lib/wishlist";
import { PreferencesSection, AccountSection } from "./PreferencesAccountSections";
import { PrivacySection } from "./PrivacySection";
import { BundlesSection } from "./BundlesSection";
import { CalendarSection } from "./CalendarSection";
import { ReminderPanel } from "./ReminderPanel";
import { GiftMemorySection } from "./GiftMemorySection";
import { HistorySection } from "./HistorySection";
import { RecipientsSection } from "./RecipientsSection";
import { WishlistSection } from "./WishlistSection";
import { SavedGifts } from "./SavedGifts";
import { Notice, errorText } from "./ui";

// "saved" is the older browser-only list of hearted products; the account wishlist is "wishlist".
const SECTIONS = [["overview", "Overview"], ["recipients", "Recipients"], ["calendar", "Calendar"], ["memory", "Gift memory"], ["history", "Gift history"], ["wishlist", "Wishlist"], ["bundles", "Bundles"], ["saved", "Hearted in this browser"], ["preferences", "Preferences"], ["privacy", "Privacy"], ["account", "Account"]] as const;
type Section = (typeof SECTIONS)[number][0];
const isSection = (v: string | null): v is Section => SECTIONS.some(([id]) => id === v);

/** Deep links such as /dashboard?tab=history&recipient=ID. Read once, after sign-in has finished (this component only renders then). */
function initialFromUrl(): { section: Section; recipient: string; occasion: string } {
  if (typeof window === "undefined") return { section: "overview", recipient: "", occasion: "" };
  const q = new URLSearchParams(window.location.search);
  const tab = q.get("tab");
  const rec = q.get("recipient") ?? "";
  const id = (v: string) => (/^[A-Za-z0-9_-]{1,64}$/.test(v) ? v : "");
  return { section: isSection(tab) ? tab : "overview", recipient: id(rec), occasion: id(q.get("occasion") ?? "") };
}

function Stat({ label, value, testId }: { label: string; value: number; testId?: string }) {
  return (
    <Surface tone="sage" radius="slab" className="p-5">
      <p className="font-editorial text-4xl font-semibold text-burgundy" data-testid={testId}>{value}</p>
      <p className="mt-1 text-[0.9375rem] text-ink">{label}</p>
    </Surface>
  );
}

/** The signed-in dashboard. Everything shown is real account data; parts that are not built yet say so instead of showing samples. */
export function AccountDashboard({ user, onUser, onSignedOut }: { user: AccountUser; onUser: (u: AccountUser) => void; onSignedOut: () => void }) {
  const [start] = useState(initialFromUrl);
  const [section, setSection] = useState<Section>(start.section);
  const [focusRecipient, setFocusRecipient] = useState(start.recipient);
  const [focusOccasion, setFocusOccasion] = useState(start.occasion);
  const [record, setRecord] = useState<{ occasion: string } | null>(null);
  const open = (s: Section, recipientId?: string, newRecord?: { occasion: string }) => {
    setFocusRecipient(recipientId ?? "");
    setRecord(newRecord ?? null);
    setFocusOccasion("");
    setSection(s);
  };
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");
  const saved = useWishlist();

  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((n) => n + 1), []);
  useEffect(() => {
    let live = true;
    account.dashboard().then(
      (d) => { if (live) { setData(d); setError(""); } },
      (e) => { if (live) setError(errorText(e)); },
    );
    return () => { live = false; };
  }, [tick]);

  const memoryConsent = !!data?.consents.find((c) => c.kind === "memory")?.granted;
  const name = user.display_name || user.email.split("@")[0];

  return (
    <div data-testid="account-dashboard">
      <h1 className="font-editorial text-4xl font-semibold tracking-[-0.03em] text-burgundy">Hello, {name}</h1>
      <nav aria-label="Account sections" className="mt-6 flex flex-wrap gap-2">
        {SECTIONS.map(([id, label]) => (
          <button key={id} type="button" onClick={() => open(id)} aria-current={section === id ? "page" : undefined} data-testid={`tab-${id}`}
            className={`min-h-11 rounded-full px-5 py-2 text-[0.9375rem] font-bold transition-colors ${section === id ? "bg-burgundy text-cream" : "bg-sage-wash text-burgundy hover:bg-sage/35"}`}>
            {label}
          </button>
        ))}
      </nav>
      <div className="mt-6"><Notice kind="error">{error}</Notice></div>

      <div className="mt-6">
        {!data ? <p role="status" className="text-ink">Loading your dashboard…</p> : section === "overview" ? (
          <div className="space-y-6">
            <ReminderPanel onChanged={reload} onOpen={(oid) => { open("calendar"); setFocusOccasion(oid); }} onRecipient={(rid) => open("recipients", rid)} />
            <div className="grid gap-4 sm:grid-cols-3">
              <Stat label="Recipients" value={data.counts.recipients} testId="count-recipients" />
              <Stat label="Recipients with memory on" value={data.counts.memories_enabled_recipients} />
              <Stat label="Hearted in this browser" value={saved.length} />
            </div>
            <nav aria-label="Gift tools" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" data-testid="gift-tools">
              {([["calendar", "Gift calendar", "Occasions, reminders and planning."], ["history", "Gift history", "What you planned, bought and gave."], ["wishlist", "Wishlist", "Ideas, concepts and bundles you saved."], ["bundles", "Bundles", "Sets of gifts planned for one budget."], ["memory", "Gift memory", "What GiftBro remembers, and how to change it."]] as const).map(([id, title, text]) => (
                <button key={id} type="button" onClick={() => open(id)} className="rounded-slab bg-sage-wash p-5 text-left transition-colors hover:bg-sage/35" data-testid={`tool-${id}`}>
                  <span className="block font-bold text-burgundy">{title}</span><span className="mt-1 block text-[0.9375rem] text-ink">{text}</span>
                </button>
              ))}
              <Link href="/bundler" className="rounded-slab bg-powder-wash p-5 transition-colors hover:bg-powder"><span className="block font-bold text-burgundy">Gift Bundler</span><span className="mt-1 block text-[0.9375rem] text-ink">Build a set of gifts for a budget.</span></Link>
              <Link href="/studio" className="rounded-slab bg-powder-wash p-5 transition-colors hover:bg-powder"><span className="block font-bold text-burgundy">Gift Studio</span><span className="mt-1 block text-[0.9375rem] text-ink">Personal concepts and messages.</span></Link>
            </nav>
            <Surface tone="powder-wash" radius="slab" className="p-6">
              <h2 className="font-bold text-ink">Not built yet</h2>
              <p className="mt-1 text-[0.9375rem] text-ink">Shared wishlists, and reminders that reach you while you are away from GiftBro (e-mail or push), are not built. Reminders appear only on this site.</p>
            </Surface>
            <div className="flex flex-wrap gap-3">
              <GbButtonLink href="/discover" variant="ai">Find gift ideas</GbButtonLink>
              {data.counts.recipients === 0 && <button type="button" className="font-bold text-burgundy underline underline-offset-4" onClick={() => open("recipients")}>Add your first recipient</button>}
            </div>
            <p className="text-[0.875rem] text-ink/75">Gifts you heart while browsing are kept only in this browser. <Link href="/discover" className="underline underline-offset-4">Browse ideas</Link></p>
          </div>
        ) : section === "recipients" ? <RecipientsSection memoryConsent={memoryConsent} onChanged={reload} onOpen={open} focusRecipient={focusRecipient} />
        : section === "memory" ? <GiftMemorySection memoryConsent={memoryConsent} onOpen={open} />
        : section === "calendar" ? <CalendarSection key={focusOccasion} focusOccasion={focusOccasion} memoryConsent={memoryConsent} onOpen={open} onChanged={reload} />
        : section === "history" ? <HistorySection key={`${focusRecipient}-${record?.occasion ?? ""}`} initialRecipient={focusRecipient} record={record} />
        : section === "wishlist" ? <WishlistSection key={focusRecipient} initialRecipient={focusRecipient} />
        : section === "bundles" ? <BundlesSection />
        : section === "saved" ? <SavedGifts />
        : section === "preferences" ? <PreferencesSection initial={data.preferences} onSaved={reload} />
        : section === "privacy" ? <PrivacySection data={data} onChanged={reload} onDeleted={onSignedOut} />
        : <AccountSection user={user} onUpdated={onUser} onSignedOut={onSignedOut} />}
      </div>
    </div>
  );
}
