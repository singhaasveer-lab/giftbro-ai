import { ChatDiscover } from "./ChatDiscover";

export const metadata = { title: "Discover · GiftBro AI" };

// No Suspense boundary here: this page is rendered per request, so `useSearchParams` does not need one, and a boundary makes React send
// the whole page inside a hidden block that only JavaScript reveals.
export default function DiscoverPage() {
  return <ChatDiscover />;
}
