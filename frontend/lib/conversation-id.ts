/**
 * The ONLY thing the browser remembers about a discovery conversation: its opaque id, in sessionStorage.
 *
 * sessionStorage belongs to one tab and is cleared when the tab closes. The id is a random capability token with no meaning of its
 * own; the server accepts it only from the anonymous session that created the conversation, and only for two hours. Nothing a person
 * types or receives (messages, the recipient, interests, budget, products, ideas) is ever written to any browser storage.
 *
 * Every access is wrapped: storage can be unavailable (private windows, blocked site data) and the page must then simply start fresh.
 */
const KEY = "giftbro.conversation";
/** Same format the API and the proxy accept (a `secrets.token_urlsafe(32)` is 43 of these characters). */
export const CONVERSATION_ID = /^[A-Za-z0-9_-]{20,64}$/;

export function readConversationId(): string | null {
  try {
    const v = window.sessionStorage.getItem(KEY);
    if (v === null) return null;
    if (CONVERSATION_ID.test(v)) return v;
    window.sessionStorage.removeItem(KEY); // anything that is not a conversation id is discarded, never sent anywhere
    return null;
  } catch {
    return null;
  }
}

export function saveConversationId(id: string): void {
  if (!CONVERSATION_ID.test(id)) return;
  try {
    window.sessionStorage.setItem(KEY, id);
  } catch {
    /* storage unavailable: the conversation simply cannot be resumed after a refresh */
  }
}

export function clearConversationId(): void {
  try {
    window.sessionStorage.removeItem(KEY);
  } catch {
    /* nothing to clear */
  }
}
