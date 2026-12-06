import { redirect } from "next/navigation";

// Retired before public launch (see app/api/recommend/route.ts). Old links land on conversational discovery. DiscoverFlow.tsx is kept
// beside this file, unused.
export const dynamic = "force-dynamic";

export default function LegacyDiscoverPage() {
  redirect("/discover");
}
