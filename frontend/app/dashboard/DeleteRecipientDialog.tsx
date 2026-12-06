"use client";

import { useEffect, useState, type FormEvent } from "react";
import { GbButton, GbModal } from "@/components/gb";
import { AccountApiError, account, type DeletionPreview, type Recipient } from "@/lib/account-client";
import { Notice, errorText } from "./ui";

const TYPES: [keyof DeletionPreview["counts"], string, string][] = [
  ["profile", "Recipient profile", "Recipient profile"],
  ["traits", "Profile trait", "Profile traits"],
  ["memories", "Saved memory", "Saved memories"],
  ["gift_history", "Gift history entry", "Gift history entries"],
  ["occasions", "Calendar occasion (with its reminder choices)", "Calendar occasions (with their reminder choices)"],
  ["wishlist_items", "Wishlist item", "Wishlist items"],
  ["bundles", "Gift bundle", "Gift bundles"],
];

/** Shows exactly what deleting a recipient removes, by type and number, and deletes only after the person ticks that they understand. */
function Body({ recipient, onDeleted, onCancel }: { recipient: Recipient; onDeleted: (total: number) => void; onCancel: () => void }) {
  const [preview, setPreview] = useState<DeletionPreview | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [round, setRound] = useState(0);
  useEffect(() => {
    let live = true;
    account.deletionPreview(recipient.id).then(
      (p) => live && setPreview(p),
      (e) => live && setError(errorText(e)),
    );
    return () => {
      live = false;
    };
  }, [recipient.id, round]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!preview || !agreed || busy) return;
    setBusy(true);
    setError("");
    try {
      await account.deleteRecipient(recipient.id, preview.total);
      onDeleted(preview.total);
    } catch (err) {
      setBusy(false);
      setError(errorText(err));
      if (err instanceof AccountApiError && err.code === "records_changed") {
        setAgreed(false); // look again before agreeing again
        setRound((n) => n + 1);
      }
    }
  }

  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-4" data-testid="delete-recipient-form">
      <h2 className="pr-12 font-editorial text-2xl font-semibold text-burgundy">Delete {recipient.name}?</h2>
      {!preview ? (
        !error && <p role="status" className="text-ink">Counting what is linked to {recipient.name}…</p>
      ) : (
        <>
          <p className="text-ink">These {preview.total} records will be permanently deleted:</p>
          <ul className="space-y-1 rounded-plane bg-sage-wash px-5 py-3 text-ink" data-testid="delete-counts">
            {TYPES.map(([key, one, many]) => (
              <li key={key} data-testid={`delete-count-${key}`}>
                <strong>{preview.counts[key]}</strong> {preview.counts[key] === 1 ? one : many}
              </li>
            ))}
          </ul>
          <p className="text-[0.9375rem] text-ink">
            Records for other people are kept; any copy of what you saved about {recipient.name} in them is removed. Open chats that used {recipient.name}&apos;s profile end now. This cannot be undone.
          </p>
          <p className="text-[0.9375rem] text-ink" data-testid="delete-backups">
            Backup copies of the database made before this deletion may still contain these records for up to {preview.backup_retention_days} days, until they expire.
          </p>
          <label className="flex min-h-9 items-start gap-3 text-ink">
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} className="mt-1 h-5 w-5 accent-burgundy" data-testid="delete-recipient-agree" />
            <span>I understand that these records will be permanently deleted.</span>
          </label>
        </>
      )}
      <Notice kind="error">{error}</Notice>
      <div className="flex flex-wrap gap-3">
        <GbButton type="submit" disabled={!preview || !agreed || busy} data-testid="delete-recipient-confirm">{busy ? "Deleting…" : `Delete ${recipient.name} and these records`}</GbButton>
        <GbButton variant="quiet" onClick={onCancel}>Keep {recipient.name}</GbButton>
      </div>
    </form>
  );
}

export function DeleteRecipientDialog({ recipient, onClose, onDeleted }: { recipient: Recipient | null; onClose: () => void; onDeleted: (total: number) => void }) {
  return (
    <GbModal open={recipient !== null} onClose={onClose} label={recipient ? `Delete ${recipient.name}` : "Delete recipient"} className="p-6 md:p-8">
      {recipient && <Body key={recipient.id} recipient={recipient} onDeleted={onDeleted} onCancel={onClose} />}
    </GbModal>
  );
}
