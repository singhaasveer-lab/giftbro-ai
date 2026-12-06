"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ChevronDown, ExternalLink, RotateCcw, Send } from "lucide-react";
import { IdeaList } from "@/components/discover/IdeaList";
import { PriceBands } from "@/components/discover/PriceBands";
import { MemoryPrompt } from "@/components/discover/MemoryPrompt";
import { ProfilePanel, type RecipientChip } from "@/components/discover/ProfilePanel";
import { PlanPanel } from "@/components/discover/PlanPanel";
import { usePlannedOccasion } from "@/lib/planned-occasion";
import { todayLocal } from "@/lib/calendar";
import { account, getCsrf } from "@/lib/account-client";
import { ProductResultCard } from "@/components/discover/ProductResultCard";
import { RequirementPanel } from "@/components/discover/RequirementPanel";
import { ChatMessageAnimation, StreamedText } from "@/components/motion/chat";
import {
  Eyebrow,
  GbButton,
  GbChip,
  GbContainer,
  GbExternalLink,
  GbTag,
  KineticHeading,
  Sculpture,
  SCULPTURE_LABEL,
  Surface,
  type SculptureState,
} from "@/components/gb";
import { splitProviders } from "@/lib/providers";
import { cn } from "@/lib/utils";
import { gbTransition } from "@/lib/motion-tokens";
import { GiftReveal, ReplayRevealButton } from "@/components/gift/GiftReveal";
import { DailyLimitNotice, RateLimitNotice } from "@/components/discover/RateLimitNotice";
import { ApiError, CODE_DAILY_LIMIT, CODE_UNAVAILABLE, parseRetryAfter } from "@/lib/rate-limit";
import { clearConversationId, readConversationId, saveConversationId } from "@/lib/conversation-id";
import type { DiscoverOp, MemoryKind, MemoryReview, ProfileSummary, Recommendation, Requirement, ResumeResult, TurnResult } from "@/lib/discovery-types";

type Msg = { id: number; role: "user" | "assistant"; text: string; fresh?: boolean };

const REFINE = ["Something more romantic", "Give me something unusual", "More affordable", "Find something premium", "Nothing in jewellery", "Show me alternatives"];
const RETAIL_ACTIONS = ["search", "alternatives", "compare"];

/** What to tell the person. A failed connection or an unreadable answer is reported in plain words, never as the browser's own error text. */
const failureText = (e: unknown) =>
  e instanceof TypeError || e instanceof SyntaxError || !(e instanceof Error)
    ? "We couldn't reach GiftBro. Check your connection and try again."
    : e.message;

export function ChatDiscover() {
  const params = useSearchParams();
  const first = (params.get("q") ?? "").slice(0, 500);
  const [cid, setCid] = useState<string | null>(null);
  const [signedIn, setSignedIn] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [turn, setTurn] = useState<TurnResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [retailBusy, setRetailBusy] = useState(false);
  const [replied, setReplied] = useState(false);
  const [focused, setFocused] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Resuming a conversation after a refresh or a return visit. While it is in progress (or has failed and is waiting for the person to
  // choose), nothing can be sent: a message typed now would otherwise start a SECOND conversation and abandon the one being restored.
  const [resuming, setResuming] = useState(false);
  const [resumeError, setResumeError] = useState<string | null>(null);
  const resumeId = useRef<string | null>(null);
  // Recipient intelligence. A signed-in person's saved recipients (names and relationships only, held in memory, never in browser
  // storage). Anonymous visitors never see any of this: the sign-in check below simply finds nobody signed in.
  const [recipients, setRecipients] = useState<RecipientChip[]>([]);
  // Gift memory: preferences this conversation could teach GiftBro about the chosen recipient, proposed by the server for the person to
  // review. React state only: nothing here is ever written to browser storage, and nothing is saved until the person approves it.
  const [review, setReview] = useState<MemoryReview | null>(null);
  const [memoryStatus, setMemoryStatus] = useState("");
  // HTTP 429 cooldown: the request that was refused is kept so Retry can send it exactly once (never automatically).
  const [daily, setDaily] = useState<{ resetAt?: string } | null>(null); // individual daily AI allowance used up (HTTP 429, no countdown)
  const [cooldown, setCooldown] = useState<{ until: number; op: DiscoverOp; echo?: string } | null>(null);
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [briefOpen, setBriefOpen] = useState(false);
  const [reveal, setReveal] = useState<Recommendation[] | null>(null);
  const revealedRef = useRef(false);
  const idRef = useRef(0);
  const started = useRef(false);
  const endRef = useRef<HTMLDivElement>(null);
  const hasBrief = useRef(false);

  const push = useCallback((role: Msg["role"], t: string, fresh = false) => {
    const id = ++idRef.current;
    setMsgs((m) => [...m, { id, role, text: t, fresh }]);
    return id;
  }, []);

  const call = useCallback(
    async (op: DiscoverOp, echo?: string) => {
      // The request will query retailers when it is an explicit search-type action, or any change once a brief exists.
      // Skipping a question, starting over and dismissing an idea never query retailers.
      const searching = (op.op === "action" && RETAIL_ACTIONS.includes(op.action)) || (hasBrief.current && op.op !== "start" && !(op.op === "action" && (op.action === "skip" || op.action === "reset" || op.action === "dismiss_idea")));
      setBusy(true);
      setRetailBusy(searching);
      setReplied(false);
      setError(null);
      setDaily(null);
      const echoId = echo ? push("user", echo) : null;
      try {
        // Choosing or removing a saved profile is a state-changing call on the person's behalf: it carries the account's CSRF token.
        const headers: Record<string, string> = { "content-type": "application/json" };
        if (op.op === "profile_apply" || op.op === "profile_remove" || op.op === "plan_occasion") headers["x-csrf-token"] = getCsrf();
        const res = await fetch("/api/discover", { method: "POST", headers, body: JSON.stringify(op) });
        const json = await res.json();
        if (!res.ok) {
          if (res.status === 404) {
            setCid(null);
            clearConversationId(); // the conversation has ended on the server: forget its id
          }
          if (res.status === 401 && op.op.startsWith("profile_")) setRecipients([]); // the login is no longer valid: stop offering saved recipients
          throw new ApiError(res.status, json.detail ?? "Something went wrong.", json.code, parseRetryAfter(json.retry_after ?? res.headers.get("retry-after")), typeof json.reset_at === "string" ? json.reset_at : undefined);
        }
        const t = json as TurnResult;
        hasBrief.current = !!t.brief;
        // Gift reveal: once per result set, only when the backend really returned recommendations.
        if (op.op === "action" && op.action === "reset") revealedRef.current = false;
        if (t.recommendations.length > 0 && !revealedRef.current) {
          revealedRef.current = true;
          setReveal(t.recommendations);
        }
        setCid(t.conversation_id);
        saveConversationId(t.conversation_id); // the opaque id is all the browser keeps, so a refresh can resume this conversation
        if (op.op === "start" && window.location.search) {
          // A homepage search arrives as /discover?q=...: once its conversation exists, drop the query so that refreshing the page
          // resumes THIS conversation instead of starting another from the same text.
          try {
            window.history.replaceState(window.history.state, "", window.location.pathname);
          } catch {
            /* the address bar is cosmetic here */
          }
        }
        setTurn(t);
        setPicked([]);
        const allMock = t.recommendations.length > 0 && t.recommendations.every((r) => r.product.is_mock);
        // The backend counts its test adapters as providers; never call them retailers in the conversation.
        push("assistant", allMock ? t.reply.replace(/\b(\d+) retailers?\b/g, (_m, n) => `${n} test adapter${n === "1" ? "" : "s"}`) : t.reply, true);
        setReplied(true);
      } catch (e) {
        const refused = e instanceof ApiError && (e.status === 429 || e.code === CODE_UNAVAILABLE);
        if (refused) {
          // Nothing was processed: take the message back out of the chat and put the text back in the box. The conversation,
          // the requirement and the brief stay exactly as they were.
          // (fresh: false so the last assistant reply is shown as it was instead of typing itself out again)
          if (echoId !== null) setMsgs((m) => m.filter((x) => x.id !== echoId).map((x) => ({ ...x, fresh: false })));
          if (echo && (op.op === "message" || (op.op === "start" && op.message))) setText(echo);
        }
        if (e instanceof ApiError && e.status === 429 && e.code === CODE_DAILY_LIMIT) {
          setDaily({ resetAt: e.resetAt });
        } else if (e instanceof ApiError && e.status === 429) {
          setCooldown({ until: Date.now() + (e.retryAfter ?? 30) * 1000, op, echo });
        } else {
          setError(failureText(e));
        }
      } finally {
        setBusy(false);
        setRetailBusy(false);
      }
    },
    [push],
  );

  /**
   * Bring back the conversation whose id this tab remembers. The server returns the chat and the last turn exactly as they were
   * (and only to the session that created the conversation); this draws them, without replaying the gift reveal or the typing
   * animation. Outcomes:
   *  - restored: the person carries on in the SAME conversation (nothing new is created);
   *  - 404 (expired after two hours, the server restarted, or not this visitor's): the stale id is dropped and a fresh
   *    conversation starts, with a plain explanation;
   *  - any other failure (offline, rate limited, server trouble): the id is KEPT and nothing new is started, so the conversation is
   *    not lost; the person chooses to try again or to start over.
   */
  const resume = useCallback(
    async (id: string) => {
      resumeId.current = id;
      setResuming(true);
      setResumeError(null);
      setError(null);
      let followUp: (() => Promise<void>) | null = null;
      try {
        const op: DiscoverOp = { op: "resume", conversation_id: id };
        const res = await fetch("/api/discover", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(op) });
        const json = await res.json().catch(() => ({}));
        if (res.status === 404) {
          clearConversationId();
          resumeId.current = null;
          push("assistant", "Your earlier conversation has ended: GiftBro only keeps a conversation for a short while. Let's start a fresh one.");
          followUp = () => call({ op: "start" });
        } else {
          if (!res.ok) throw new ApiError(res.status, json.detail ?? "Something went wrong.", json.code, parseRetryAfter(json.retry_after ?? res.headers.get("retry-after")));
          const r = json as ResumeResult;
          setMsgs(r.messages.map((m) => ({ id: ++idRef.current, role: m.role, text: m.text }))); // not "fresh": no typing animation
          setCid(r.conversation_id);
          saveConversationId(r.conversation_id);
          if (r.turn) {
            hasBrief.current = !!r.turn.brief;
            revealedRef.current = r.turn.recommendations.length > 0; // the reveal already happened for these results; never replay it
            setTurn(r.turn);
          } else {
            // Created but never spoken to: ask the first question in this same conversation.
            followUp = () => call({ op: "action", conversation_id: r.conversation_id, action: "reset" });
          }
        }
      } catch (e) {
        setResumeError(
          e instanceof ApiError && e.status === 429
            ? e.message
            : "We couldn't reach GiftBro to restore your conversation. It hasn't been lost: you can try again.",
        );
      } finally {
        setResuming(false);
      }
      if (followUp) await followUp();
    },
    [call, push],
  );

  // Is someone signed in, and which recipients have they saved? Names and relationships only; nothing about a recipient is read until the
  // person chooses one and reviews it. Nobody signed in (the normal case for visitors) simply leaves this empty and changes nothing.
  useEffect(() => {
    let alive = true;
    void (async () => {
      try {
        await account.me();
        if (alive) setSignedIn(true);
        const { recipients: saved } = await account.recipients();
        if (alive) setRecipients(saved.map((r) => ({ id: r.id, name: r.name, relationship: r.relationship })));
      } catch {
        /* signed out, or accounts unavailable: the ordinary anonymous experience */
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  function startNew() {
    clearConversationId();
    resumeId.current = null;
    setResumeError(null);
    started.current = true;
    void call({ op: "start" });
  }

  // Planning a calendar occasion (arriving with ?plan=). Nothing happens until the person chooses; then a NEW conversation is opened and the
  // occasion is filled in. It never searches by itself.
  const planned = usePlannedOccasion();
  async function startPlan(useProfile: boolean, budget?: number) {
    if (!planned) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/discover", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ op: "start" } satisfies DiscoverOp) });
      const t = (await res.json()) as TurnResult & { detail?: string };
      if (!res.ok) throw new Error(t.detail ?? "Something went wrong.");
      clearConversationId();
      revealedRef.current = false;
      hasBrief.current = false;
      setMsgs([]);
      setTurn(null);
      setReview(null);
      setPicked([]);
      await call({ op: "plan_occasion", conversation_id: t.conversation_id, occasion_id: planned.id, use_profile: useProfile, today: todayLocal(), ...(budget ? { budget } : {}) });
    } catch (e) {
      setError(failureText(e));
      setBusy(false);
    }
  }

  // Begin (or resume) the conversation once (guards against React StrictMode double-invoking effects in development, so exactly ONE
  // of "start" and "resume" is ever sent per page load). A homepage search (?q=) is a new request and always starts a new conversation.
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const stored = first ? null : readConversationId();
    // Deferred by one microtask so that state is not set synchronously inside the effect body.
    queueMicrotask(() => {
      if (stored) void resume(stored);
      else void call({ op: "start", message: first || undefined }, first || undefined);
    });
  }, [call, first, resume]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [msgs, busy]);

  // "responding" lasts while the reply is being written out, then settles to idle/listening.
  useEffect(() => {
    if (!replied) return;
    const t = setTimeout(() => setReplied(false), 2200);
    return () => clearTimeout(t);
  }, [replied, msgs.length]);

  const blocked = busy || cooldown !== null || resuming || resumeError !== null;
  const retry = () => {
    if (!cooldown) return;
    const { op, echo } = cooldown;
    setCooldown(null);
    setText("");
    void call(op, echo);
  };

  function send(message: string) {
    const m = message.trim();
    if (!m || blocked) return;
    setText("");
    if (!cid) {
      started.current = true;
      void call({ op: "start", message: m }, m);
    } else {
      void call({ op: "message", conversation_id: cid, message: m }, m);
    }
  }
  const act = (action: "skip" | "search" | "alternatives" | "reset", echo?: string) => cid && void call({ op: "action", conversation_id: cid, action }, echo);
  const patch = (fields: Partial<Requirement>) => cid && void call({ op: "patch", conversation_id: cid, fields });
  const budget = (max: number) => cid && void call({ op: "action", conversation_id: cid, action: "set_budget", max });
  const dismissIdea = (ideaId: string) => cid && void call({ op: "action", conversation_id: cid, action: "dismiss_idea", idea_id: ideaId });
  // Recipient intelligence. Previewing reads one saved profile (read-only, nothing is applied); applying and removing change the conversation.
  const previewProfile = useCallback(async (recipientId: string): Promise<ProfileSummary> => {
    const op: DiscoverOp = { op: "profile_preview", recipient_id: recipientId };
    const res = await fetch("/api/discover", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(op) });
    const json = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (res.status === 401) setRecipients([]); // the login is no longer valid
      throw new Error(res.status === 404 ? "That saved recipient is no longer available." : res.status === 401 ? "Please sign in again to use a saved recipient." : (json.detail ?? "We couldn't load that profile. Please try again."));
    }
    return (json as { profile: ProfileSummary }).profile;
  }, []);
  // Gift memory calls. Saving and dismissing are state-changing: they carry the account's CSRF token. A failure is thrown as an Error whose
  // message is the server's short, person-readable reason ("That is already saved.").
  const memoryCall = useCallback(async (op: DiscoverOp): Promise<unknown> => {
    const headers: Record<string, string> = { "content-type": "application/json" };
    if (op.op === "memory_save" || op.op === "memory_dismiss" || op.op === "idea_save" || op.op === "repeat_ack") headers["x-csrf-token"] = getCsrf();
    const res = await fetch("/api/discover", { method: "POST", headers, body: JSON.stringify(op) });
    const json = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof json.detail === "string" ? json.detail : "That didn't work. Please try again.");
    return json;
  }, []);
  // Ideas: saving to the wishlist and acknowledging a "looks like a repeat" note. Both are account operations on THIS conversation's own copy of the
  // idea (the server takes the title and reasons itself); the browser only names the idea.
  const [savedIdeas, setSavedIdeas] = useState<string[]>([]);
  const [ideaStatus, setIdeaStatus] = useState("");
  const saveIdea = async (ideaId: string) => {
    if (!cid) return;
    try {
      await memoryCall({ op: "idea_save", conversation_id: cid, idea_id: ideaId });
      setSavedIdeas((s) => [...s, ideaId]);
      setIdeaStatus("Saved to your wishlist. You can find it under Dashboard, Wishlist.");
    } catch (e) {
      const msg = e instanceof Error ? e.message : "";
      if (/already/i.test(msg)) setSavedIdeas((s) => [...s, ideaId]);
      setIdeaStatus(msg || "That didn't save. Please try again.");
    }
  };
  const ackRepeat = async (ideaId: string) => {
    if (!cid) return;
    try {
      const out = (await memoryCall({ op: "repeat_ack", conversation_id: cid, idea_id: ideaId })) as TurnResult;
      if (out && Array.isArray(out.ideas)) setTurn((t) => (t ? { ...t, ideas: out.ideas } : t));
    } catch {
      setIdeaStatus("That didn't work. Please try again.");
    }
  };
  const convId = turn?.conversation_id ?? null;
  const hasProfile = !!turn?.profile;
  // Ask for proposals after each turn of a profile conversation (and when one is resumed). They are computed from the conversation on the
  // server; a stale answer for another recipient is never shown (see the label check where it is rendered).
  useEffect(() => {
    if (!convId || !hasProfile) return;
    let alive = true;
    memoryCall({ op: "memory_candidates", conversation_id: convId })
      .then((r) => {
        if (alive) setReview(r as MemoryReview);
      })
      .catch(() => {
        /* proposals are optional: if they cannot be loaded the conversation is unaffected */
      });
    return () => {
      alive = false;
    };
  }, [convId, hasProfile, msgs.length, memoryCall]);
  const saveMemory = async (kind: MemoryKind, text: string, candidateId?: string) => {
    if (!cid) return;
    const out = (await memoryCall({ op: "memory_save", conversation_id: cid, kind, text, ...(candidateId ? { candidate_id: candidateId } : {}) })) as {
      saved: { kind: string; text: string };
      review: MemoryReview;
      profile: ProfileSummary;
    };
    setReview(out.review);
    setTurn((t) => (t ? { ...t, profile: out.profile } : t)); // the profile card now lists it, truthfully, as saved
    setMemoryStatus(`Saved to ${out.profile.label}'s profile: ${out.saved.text}`);
  };
  const dismissMemory = async (candidateId: string) => {
    if (!cid) return;
    setReview((await memoryCall({ op: "memory_dismiss", conversation_id: cid, candidate_id: candidateId })) as MemoryReview);
  };
  const dismissMemorySection = async () => {
    if (!cid) return;
    setReview((await memoryCall({ op: "memory_dismiss", conversation_id: cid, dismiss_all: true })) as MemoryReview);
    setMemoryStatus("");
  };
  const applyProfile = (recipientId: string) => cid && void call({ op: "profile_apply", conversation_id: cid, recipient_id: recipientId });
  const removeProfile = () => cid && void call({ op: "profile_remove", conversation_id: cid });
  const compare = () => cid && picked.length >= 2 && void call({ op: "action", conversation_id: cid, action: "compare", product_ids: picked }, "Compare the selected products");

  // Sculpture state is derived from real events only.
  const sculpture: SculptureState = error || resumeError ? "error" : busy || resuming ? (retailBusy ? "searching" : "thinking") : replied ? "responding" : focused || text.trim() ? "listening" : "idle";

  const req = turn?.requirement;
  const recs = turn?.recommendations ?? [];
  const panel = req ? <RequirementPanel req={req} brief={turn?.brief ?? null} profile={turn?.profile ?? null} busy={blocked} onPatch={patch} onBudget={budget} /> : null;
  const lastIdx = msgs.length - 1;
  const groups = splitProviders(turn?.providers ?? []);
  // Every recommendation came from development test adapters: say so plainly, they are not shops.
  const allTest = recs.length > 0 && recs.every((r) => r.product.is_mock);

  return (
    <GbContainer className="pb-4 pt-8 md:pb-6 md:pt-12">
      <GiftReveal active={reveal !== null} ready recommendations={reveal ?? []} onDone={() => setReveal(null)} />
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-center gap-4 md:gap-6">
          <Sculpture state={sculpture} decorative className="h-20 w-20 shrink-0 md:h-28 md:w-28" />
          <div>
            <Eyebrow>Conversational discovery</Eyebrow>
            <KineticHeading
              as="h1"
              className="mt-1"
              lines={[{ text: "Find the right gift", className: "font-editorial text-[clamp(2rem,5vw,4rem)] font-semibold leading-[1.02] tracking-[-0.03em] text-burgundy" }]}
            />
            <p role="status" aria-live="polite" data-testid="sculpture-status" data-state={sculpture} className="meta mt-2 text-ink">
              {SCULPTURE_LABEL[sculpture]}
            </p>
          </div>
        </div>
        <GbButton variant="quiet" size="sm" onClick={() => act("reset", "Start over")} disabled={blocked || !cid}>
          <RotateCcw size={14} aria-hidden /> Start over
        </GbButton>
      </div>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_360px]">
        <section aria-label="Conversation" className="min-w-0 space-y-8">
          <PlanPanel offer={planned} active={turn?.plan ?? null} busy={blocked} canSearch={!!cid && !turn?.searched && !(turn?.ideas?.length)} onStart={(p, b) => void startPlan(p, b)} onSearch={() => cid && void call({ op: "action", conversation_id: cid, action: "search" })} />
          {/* Only for a signed-in person with saved recipients; renders nothing for everyone else. */}
          <ProfilePanel recipients={recipients} active={turn?.profile ?? null} busy={blocked} ready={!!cid} onPreview={previewProfile} onUse={applyProfile} onRemove={removeProfile} />
          <Surface tone="sage" radius="slab" className="flex flex-col overflow-hidden">
            <div tabIndex={0} className="max-h-[52dvh] min-h-64 space-y-3 overflow-y-auto p-5 md:p-7" role="log" aria-live="polite" aria-label="Conversation messages">
              {msgs.map((m, i) => (
                <ChatMessageAnimation key={m.id} role={m.role}>
                  <div
                    className={cn(
                      "max-w-[88%] rounded-plane px-5 py-3 text-base leading-relaxed",
                      m.role === "user" ? "rounded-br-md bg-burgundy text-cream" : "rounded-bl-md bg-powder-wash text-ink",
                    )}
                  >
                    {m.role === "assistant" ? <StreamedText text={m.text} active={!!m.fresh && i === lastIdx} /> : m.text}
                  </div>
                </ChatMessageAnimation>
              ))}
              {(busy || resuming) && (
                <ChatMessageAnimation role="assistant">
                  <div className="flex items-center gap-3 rounded-plane rounded-bl-md bg-powder-wash px-4 py-2.5 text-[0.9375rem]" role="status" data-testid={resuming ? "resuming" : undefined}>
                    <Sculpture state={retailBusy ? "searching" : "thinking"} decorative className="h-9 w-9 shrink-0" />
                    {resuming ? "Restoring your conversation…" : retailBusy && turn?.integration_available ? "Checking the connected retailers…" : "Working on it…"}
                  </div>
                </ChatMessageAnimation>
              )}
              <div ref={endRef} />
            </div>

            <div className="space-y-3 rounded-t-[2.125rem] bg-burgundy p-5 text-cream md:p-6">
              <AnimatePresence mode="wait">
                {turn?.question && !busy && (
                  <motion.div data-enter="" key={turn.question.field} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: gbTransition.standard }} exit={{ opacity: 0 }} className="flex flex-wrap gap-2" role="group" aria-label="Suggested answers">
                    {turn.question.chips.map((c) => (
                      <GbChip key={c} disabled={cooldown !== null || resuming || resumeError !== null} className="bg-cream/15 text-cream hover:bg-cream/25" onClick={() => send(c)}>
                        {c}
                      </GbChip>
                    ))}
                  </motion.div>
                )}
              </AnimatePresence>
              {daily && <DailyLimitNotice resetAt={daily.resetAt} />}
              {cooldown && <RateLimitNotice key={cooldown.until} until={cooldown.until} onRetry={retry} />}
              {error && (
                <p role="alert" className="rounded-plane bg-burgundy-wash px-4 py-3 text-[0.9375rem] text-ink">
                  {error}
                </p>
              )}
              {resumeError && (
                <div role="alert" data-testid="resume-error" className="space-y-3 rounded-plane bg-burgundy-wash px-4 py-3 text-[0.9375rem] text-ink">
                  <p>{resumeError}</p>
                  <div className="flex flex-wrap gap-2">
                    <GbButton size="sm" variant="secondary" onClick={() => resumeId.current && void resume(resumeId.current)}>
                      Try again
                    </GbButton>
                    <GbButton size="sm" variant="quiet" onClick={startNew}>
                      Start a new conversation
                    </GbButton>
                  </div>
                </div>
              )}
              <form
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  send(text);
                }}
                className="flex items-center gap-3"
              >
                <input
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  onFocus={() => setFocused(true)}
                  onBlur={() => setFocused(false)}
                  maxLength={1000}
                  disabled={cooldown !== null || resuming || resumeError !== null}
                  aria-label="Your message"
                  placeholder={turn?.question ? "Type an answer, or pick a suggestion…" : "Refine: “nothing in jewellery”, “under ₹1,500”…"}
                  className="min-w-0 flex-1 rounded-full bg-cream/12 px-6 py-3.5 text-base text-cream placeholder:italic placeholder:text-cream/80 focus-visible:outline-powder"
                />
                <GbButton type="submit" variant="ai" disabled={blocked || !text.trim()} aria-label="Send" className="h-12 w-12 !min-h-12 !p-0">
                  <Send size={17} aria-hidden />
                </GbButton>
              </form>
              <div className="flex flex-wrap items-center gap-2">
                {turn?.question?.skippable && (
                  <GbButton variant="quiet" size="sm" className="!text-cream hover:!bg-cream/15" disabled={blocked} onClick={() => act("skip", "Skip")}>
                    Skip this question
                  </GbButton>
                )}
                {!turn?.searched && turn && !turn.question && !turn.brief && (
                  <GbButton variant="ai" size="sm" disabled={blocked} onClick={() => act("search")}>
                    Search now
                  </GbButton>
                )}
              </div>
            </div>
          </Surface>

          {/* Gift memory: only for a signed-in person with a chosen recipient and something worth saying. Nothing is saved without approval. */}
          {turn?.profile && review && review.label === turn.profile.label && (
            <MemoryPrompt review={review} busy={blocked} status={memoryStatus} onSave={saveMemory} onDismiss={dismissMemory} onDismissAll={dismissMemorySection} />
          )}

          {/* Mobile: collapsible brief */}
          <div className="lg:hidden">
            {panel && (
              <Surface tone="burgundy-wash" radius="slab">
                <button
                  type="button"
                  aria-expanded={briefOpen}
                  onClick={() => setBriefOpen((o) => !o)}
                  className="flex min-h-14 w-full items-center justify-between rounded-slab px-6 py-4 font-editorial text-2xl font-semibold text-burgundy"
                >
                  Your search brief
                  <ChevronDown size={20} aria-hidden className={cn("transition-transform duration-[280ms]", briefOpen && "rotate-180")} />
                </button>
                <AnimatePresence initial={false}>
                  {briefOpen && (
                    <motion.div data-enter="" data-expand="" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1, transition: gbTransition.standard }} exit={{ height: 0, opacity: 0, transition: gbTransition.micro }} className="overflow-hidden">
                      <div className="px-6 pb-6">{panel}</div>
                    </motion.div>
                  )}
                </AnimatePresence>
              </Surface>
            )}
          </div>

          {/* No live listings: clearly labelled links to each store's own search page */}
          {turn && !turn.integration_available && turn.brief && (
            <Surface tone="powder-wash" radius="slab" className="p-6 md:p-8" data-testid="store-search-links">
              <h2 className="font-editorial text-3xl font-semibold leading-tight tracking-[-0.02em] text-burgundy">Search the stores</h2>
              <p className="mt-2 max-w-[44rem] text-base leading-relaxed">
                Your search brief is ready. These links open each site&apos;s own <strong>search page</strong>; they are not verified product listings.
              </p>
              <div className="mt-5 flex flex-wrap gap-2">
                {turn.search_links.map((l) => (
                  <GbExternalLink key={l.retailer} href={l.url} variant="secondary" size="sm">
                    {l.label} <ExternalLink size={13} aria-hidden />
                  </GbExternalLink>
                ))}
              </div>
            </Surface>
          )}

          {turn?.integration_available && turn.searched && recs.length === 0 && (
            <Surface tone="powder-wash" radius="slab" className="p-6 md:p-8" role="status">
              <h2 className="font-editorial text-3xl font-semibold tracking-[-0.02em] text-burgundy">Nothing matched</h2>
              <p className="mt-2 text-base leading-relaxed">The connected retailers returned nothing that fits. Try a higher budget or loosening an exclusion.</p>
              <div className="mt-4 flex flex-wrap gap-2">
                {turn.search_links.map((l) => (
                  <GbExternalLink key={l.retailer} href={l.url} variant="secondary" size="sm">
                    {l.label}
                  </GbExternalLink>
                ))}
              </div>
            </Surface>
          )}

          {recs.length > 0 && (
            <div className="space-y-6">
              <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                <h2 tabIndex={-1} data-focus-fallback className="font-editorial text-4xl font-semibold tracking-[-0.03em] text-burgundy outline-none md:text-5xl">Recommendations</h2>
                <span className="text-[0.9375rem] text-ink/85">{allTest ? `${recs.length} sample results from test adapters, not real retailers` : `${recs.length} selected from the connected retailers`}</span>
                <ReplayRevealButton onClick={() => setReveal(recs)} disabled={blocked || reveal !== null} />
              </div>
              {allTest && (
                <Surface tone="powder-wash" radius="plane" shadow={false} className="p-5" role="note" data-testid="test-adapters-banner">
                  <p className="label-caps text-[0.6875rem] text-burgundy">Test adapters, not real shops</p>
                  <p className="mt-1 text-[0.9375rem] leading-relaxed text-ink">
                    No real retailer is connected. These results come from development test adapters
                    {groups.testAdapters.length > 0 && <> ({groups.testAdapters.map((t) => t.display_name).join(", ")})</>}, not from real shops. Every product, price and
                    availability below is sample data and cannot be bought.
                  </p>
                </Surface>
              )}
              <div role="group" aria-label="Refine recommendations" className="flex flex-wrap gap-2">
                {REFINE.map((r) => (
                  <GbChip key={r} disabled={blocked} onClick={() => send(r)}>
                    {r}
                  </GbChip>
                ))}
              </div>
              {picked.length >= 2 && (
                <GbButton variant="ai" size="sm" onClick={compare} disabled={blocked}>
                  Compare {picked.length} selected
                </GbButton>
              )}
              <div className="grid gap-6 md:grid-cols-2">
                <AnimatePresence mode="popLayout">
                  {recs.map((r, i) => (
                    <ProductResultCard
                      key={r.product.id}
                      rec={r}
                      index={i}
                      featured={i === 0}
                      onAlternatives={() => act("alternatives", "Show me alternatives")}
                      compareSelected={picked.includes(r.product.id)}
                      onToggleCompare={() => setPicked((p) => (p.includes(r.product.id) ? p.filter((x) => x !== r.product.id) : [...p, r.product.id].slice(-4)))}
                    />
                  ))}
                </AnimatePresence>
              </div>
            </div>
          )}

          {/* Generated ideas live in their own section, after (and visibly apart from) any real products. */}
          <IdeaList ideas={turn?.ideas ?? []} hasProducts={recs.length > 0} busy={blocked} onlyRetailers={turn?.requirement.only_retailers ?? []} onDismiss={dismissIdea}
            signedIn={signedIn} onSave={saveIdea} onAckRepeat={ackRepeat} saved={savedIdeas} status={ideaStatus} />
          {(turn?.ideas?.length ?? 0) > 0 && (
            <p className="text-[0.9375rem] text-ink" data-testid="build-bundle-link">
              Like a few of these? <Link href="/bundler?from=chat" className="font-bold text-burgundy underline underline-offset-4">Turn this brief into a gift bundle</Link>, or{" "}
              <Link href="/studio" className="font-bold text-burgundy underline underline-offset-4">make something personal in the Studio</Link>.
            </p>
          )}

          {turn?.comparison && (
            <Surface tone="sage" radius="slab" className="space-y-8 p-6 md:p-8">
              <h2 className="font-editorial text-4xl font-semibold tracking-[-0.03em] text-burgundy">Side by side</h2>
              {turn.comparison.map((p) => (
                <div key={p.id}>
                  <h3 className="mb-3 font-display text-2xl font-semibold text-burgundy">{p.title}</h3>
                  <PriceBands product={p} />
                </div>
              ))}
            </Surface>
          )}

          {groups.testAdapters.length > 0 && (
            <Surface tone="powder-wash" radius="plane" shadow={false} className="p-6" data-testid="providers-test-adapters">
              <p className="label-caps text-[0.6875rem] text-burgundy">Test adapters (development only, not real retailers)</p>
              <ul className="mt-3 space-y-2">
                {groups.testAdapters.map((s) => (
                  <li key={s.provider} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-full bg-cream/70 px-5 py-2.5 text-[0.9375rem]">
                    <GbTag tone="burgundy">TEST ADAPTER</GbTag>
                    <span className="font-semibold">{s.display_name}</span>
                    <span>{s.state === "ok" ? `${s.result_count} sample listing${s.result_count === 1 ? "" : "s"}` : s.state === "skipped" ? "skipped by your preference" : s.state === "not_configured" ? "off" : "could not be checked"}</span>
                  </li>
                ))}
              </ul>
            </Surface>
          )}

          {turn?.notices.map((n) => (
            <p key={n} role="note" className={cn("rounded-plane px-5 py-3.5 text-[0.9375rem] leading-relaxed text-ink", n.startsWith("MOCK") ? "bg-powder" : "bg-sage-wash")}>
              {n}
            </p>
          ))}
        </section>

        <aside aria-label="Search brief" className="hidden lg:block">
          <div className="sticky top-24">
            <Surface tone="burgundy-wash" radius="slab" className="p-7">
              <h2 className="mb-5 font-editorial text-3xl font-semibold tracking-[-0.02em] text-burgundy">Your search brief</h2>
              {panel ?? <p className="text-[0.9375rem] text-ink/85">Starting…</p>}
            </Surface>
          </div>
        </aside>
      </div>
    </GbContainer>
  );
}
