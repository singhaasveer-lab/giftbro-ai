"use client";

import { useSyncExternalStore } from "react";

export type WishItem = { name: string; category: string; price: number; savedAt: number };

const KEY = "giftbro.wishlist.v1";
const listeners = new Set<() => void>();
let cache: WishItem[] | null = null;

function read(): WishItem[] {
  if (cache) return cache;
  try {
    const raw = localStorage.getItem(KEY);
    cache = raw ? (JSON.parse(raw) as WishItem[]) : [];
  } catch {
    cache = [];
  }
  return cache;
}

function write(items: WishItem[]) {
  cache = items;
  try {
    localStorage.setItem(KEY, JSON.stringify(items));
  } catch {
    /* storage unavailable: keep in-memory only */
  }
  listeners.forEach((l) => l());
}

export function toggleWish(item: Omit<WishItem, "savedAt">) {
  const items = read();
  write(
    items.some((i) => i.name === item.name)
      ? items.filter((i) => i.name !== item.name)
      : [{ ...item, savedAt: Date.now() }, ...items],
  );
}

/** Forget every hearted item in this browser. Called when a signed-in session ends (sign-out, expiry, account deletion), so the next
 *  person using the browser, or the next account, does not see what was saved. */
export function clearSaved() {
  write([]);
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* storage unavailable: nothing was kept */
  }
}

const EMPTY: WishItem[] = [];

export function useWishlist(): WishItem[] {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    read,
    () => EMPTY,
  );
}
