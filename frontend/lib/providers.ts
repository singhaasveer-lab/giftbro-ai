import type { ProviderStatus } from "@/lib/discovery-types";

/**
 * Development test adapters (MockMart A/B/C) are not shops. The backend registers them under ids
 * `mock_*` and marks every one of their listings `is_mock`. The UI uses this to keep them visibly
 * separate from configured retailers (Amazon India, Flipkart).
 */
export const isTestProvider = (provider: string) => provider.startsWith("mock_") || provider.startsWith("dev_mock");

export function splitProviders(all: ProviderStatus[]) {
  return { retailers: all.filter((p) => !isTestProvider(p.provider)), testAdapters: all.filter((p) => isTestProvider(p.provider)) };
}
