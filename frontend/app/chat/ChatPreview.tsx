"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { PanelLeft, Send } from "lucide-react";
import { PreviewBanner } from "@/components/gift/PreviewBanner";
import { ChatMessageAnimation, StreamedText, SuggestionChips, TypingIndicator, VoiceWaveform } from "@/components/motion/chat";
import { SmoothAccordion } from "@/components/motion/interactive";
import { cn } from "@/lib/utils";
import { spring } from "@/lib/motion-tokens";

type Msg = { id: number; role: "user" | "assistant"; text: string; stream?: boolean };

// Static sample script used only to demonstrate the interface motion.
const SCRIPT: { user: string; reply: string }[] = [
  { user: "I need a birthday gift for my girlfriend.", reply: "Happy to help. What's your approximate budget?" },
  { user: "₹3,000.", reply: "Got it. What does she enjoy?" },
  { user: "Painting, reading and handmade things.", reply: "Sample reply: in the live assistant, this is where ranked, explained picks from the recommendation engine would appear." },
];

const CONVERSATIONS = ["Girlfriend birthday (sample)", "Dad's retirement (sample)", "Team farewell (sample)"];

export function ChatPreview() {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [typing, setTyping] = useState(false);
  const [step, setStep] = useState(0);
  const [sidebar, setSidebar] = useState(true);
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const idRef = useRef(0);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [msgs, typing]);

  function play() {
    if (busy || step >= SCRIPT.length) return;
    setBusy(true);
    const s = SCRIPT[step];
    setMsgs((m) => [...m, { id: ++idRef.current, role: "user", text: s.user }]);
    setTyping(true);
    setTimeout(() => {
      setTyping(false);
      setMsgs((m) => [...m, { id: ++idRef.current, role: "assistant", text: s.reply, stream: true }]);
    }, 900);
  }

  const chips = step < SCRIPT.length ? [SCRIPT[step].user] : ["Something more unique", "Under ₹1,500", "More romantic"];

  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-8">
      <PreviewBanner>
        Interface preview. The conversational assistant is not built yet, so this plays a short <strong>sample script</strong> to demonstrate the chat motion. Nothing here is AI output.
      </PreviewBanner>

      <div className="mt-5 flex h-[70dvh] min-h-[460px] overflow-hidden rounded-3xl border border-outline-variant bg-surface-container-lowest shadow-ambient">
        <AnimatePresence initial={false}>
          {sidebar && (
            <motion.aside
              aria-label="Conversations"
              initial={{ width: 0, opacity: 0 }}
              animate={{ width: 240, opacity: 1, transition: spring.stitch }}
              exit={{ width: 0, opacity: 0 }}
              className="hidden shrink-0 overflow-hidden border-r border-outline-variant bg-surface sm:block"
            >
              <div className="w-60 p-3">
                <p className="px-2 pb-2 text-xs font-medium uppercase tracking-wide text-on-surface-variant">Conversations</p>
                <ul className="space-y-1">
                  {CONVERSATIONS.map((c, i) => (
                    <li key={c} className={cn("rounded-xl px-3 py-2 text-sm", i === 0 ? "bg-surface-container-lowest text-primary-container shadow-ambient" : "text-on-surface-variant")}>{c}</li>
                  ))}
                </ul>
              </div>
            </motion.aside>
          )}
        </AnimatePresence>

        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex items-center gap-2 border-b border-outline-variant px-3 py-2">
            <button
              onClick={() => setSidebar((s) => !s)}
              aria-label={sidebar ? "Hide conversations" : "Show conversations"}
              aria-expanded={sidebar}
              className="hidden rounded-xl p-2 text-on-surface-variant hover:bg-lavender sm:block"
            >
              <PanelLeft size={18} />
            </button>
            <p className="text-sm font-medium text-on-surface">GiftBro assistant (preview)</p>
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto p-4" role="log" aria-live="polite" aria-label="Conversation">
            {msgs.length === 0 && <p className="text-sm text-on-surface-variant">Press the suggestion below to play the sample conversation.</p>}
            {msgs.map((m) => (
              <ChatMessageAnimation key={m.id} role={m.role}>
                <div className={cn("max-w-[80%] rounded-2xl px-4 py-2.5 text-sm", m.role === "user" ? "bg-primary-container text-on-primary" : "bg-lavender text-on-surface")}>
                  {m.role === "assistant" ? (
                    <StreamedText text={m.text} active={!!m.stream} onDone={() => { setBusy(false); setStep((s) => s + 1); }} />
                  ) : m.text}
                </div>
              </ChatMessageAnimation>
            ))}
            {typing && (
              <ChatMessageAnimation role="assistant">
                <div className="rounded-2xl bg-lavender px-3"><TypingIndicator /></div>
              </ChatMessageAnimation>
            )}
            <div ref={endRef} />
          </div>

          <div className="space-y-3 border-t border-outline-variant p-3">
            {!busy && <SuggestionChips key={step} items={chips} onPick={() => (step < SCRIPT.length ? play() : undefined)} />}
            <form onSubmit={(e) => e.preventDefault()} className="flex gap-2">
              <input disabled aria-label="Message (disabled in preview)" placeholder="Typing is disabled in the preview" className="min-w-0 flex-1 rounded-xl border border-outline-variant bg-surface px-3.5 py-2.5 text-sm placeholder:text-on-surface-variant/70" />
              <button disabled aria-label="Send" className="rounded-xl bg-primary-container/40 p-2.5 text-on-primary"><Send size={18} /></button>
            </form>
            <SmoothAccordion title="Chat controls">
              <VoiceWaveform />
            </SmoothAccordion>
          </div>
        </div>
      </div>
    </div>
  );
}
