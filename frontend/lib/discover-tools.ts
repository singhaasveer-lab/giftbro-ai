"use client";

import { getCsrf } from "./account-client";

/** Calls to the Gift Bundler / Gift Studio endpoints through the same-origin proxy. They work without an account; naming one of the person's
 *  own recipients needs a login (checked by the API, with ownership, consent and the CSRF token). */
export async function toolCall<T>(body: Record<string, unknown>): Promise<T> {
  let res: Response;
  try {
    res = await fetch("/api/discover", { method: "POST", headers: { "content-type": "application/json", "x-csrf-token": getCsrf() }, body: JSON.stringify(body) });
  } catch {
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(res.status === 401 ? "Please sign in to use a saved recipient." : typeof json.detail === "string" ? json.detail : "That didn't work. Please try again.");
  }
  return json as T;
}
