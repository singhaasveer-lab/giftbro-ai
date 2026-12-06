"use client";

import { useEffect, useState } from "react";
import { account, type Occasion } from "./account-client";
import { todayLocal } from "./calendar";

export type PlannedOccasion = { id: string; title: string; word: string; recipientId: string; recipientName: string | null; date: string | null };

export const plannedFrom = (o: Occasion): PlannedOccasion => ({
  id: o.id, title: o.title, word: o.kind === "birthday" || o.kind === "anniversary" ? o.kind : o.title.slice(0, 60),
  recipientId: o.recipient_id ?? "", recipientName: o.recipient_name, date: o.next_date,
});

/** `?plan=<occasion id>`: the occasion to plan, read for the signed-in person only. The address carries nothing but the opaque id. */
export function usePlannedOccasion(): PlannedOccasion | null {
  const [planned, setPlanned] = useState<PlannedOccasion | null>(null);
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("plan") ?? "";
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(id)) return;
    let live = true;
    void (async () => {
      try {
        await account.me();
        const o = await account.occasion(id, todayLocal());
        if (live) setPlanned(plannedFrom(o));
      } catch {
        /* signed out, or not this account's occasion: the page works as usual */
      }
    })();
    return () => {
      live = false;
    };
  }, []);
  return planned;
}
