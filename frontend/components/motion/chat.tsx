"use client";

import { motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { spring, transition } from "@/lib/motion-tokens";

/* ChatMessageAnimation: role-aware entrance; never blocks input */
export function ChatMessageAnimation({
  role,
  children,
  className,
}: {
  role: "user" | "assistant";
  children: ReactNode;
  className?: string;
}) {
  return (
    <motion.div
      data-enter=""
      layout="position"
      initial={{ opacity: 0, y: 12, x: role === "user" ? 12 : -12 }}
      animate={{ opacity: 1, y: 0, x: 0, transition: spring.stitch }}
      className={cn("flex", role === "user" ? "justify-end" : "justify-start", className)}
    >
      {children}
    </motion.div>
  );
}

/* TypingIndicator: three dots, transform/opacity only */
export function TypingIndicator() {
  const reduce = useReducedMotion();
  return (
    <div role="status" aria-label="GiftBro is typing" className="flex items-center gap-1 px-1 py-2">
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="h-2 w-2 rounded-full bg-primary-container/70"
          animate={reduce ? { opacity: [0.4, 1, 0.4] } : { y: [0, -4, 0], opacity: [0.5, 1, 0.5] }}
          transition={{ duration: 0.9, repeat: Infinity, delay: i * 0.15, ease: "easeInOut" }}
        />
      ))}
    </div>
  );
}

/* StreamedText: reveals text progressively. Appends to existing DOM text
   so scrolling and interaction are never interrupted. */
export function StreamedText({
  text,
  active,
  onDone,
  cps = 55,
}: {
  text: string;
  active: boolean;
  onDone?: () => void;
  cps?: number;
}) {
  const reduce = useReducedMotion();
  const [n, setN] = useState(0);
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });

  useEffect(() => {
    if (!active) return;
    if (reduce) {
      done.current?.();
      return;
    }
    let i = 0;
    const id = setInterval(() => {
      i += Math.max(1, Math.round(cps / 20));
      setN(Math.min(i, text.length));
      if (i >= text.length) {
        clearInterval(id);
        done.current?.();
      }
    }, 50);
    return () => clearInterval(id);
  }, [active, text, cps, reduce]);

  return <span aria-live="off">{active && !reduce ? text.slice(0, n) : text}</span>;
}

/* SuggestionChips: staggered, keyboard accessible */
export function SuggestionChips({ items, onPick }: { items: string[]; onPick: (s: string) => void }) {
  return (
    <motion.ul
      className="flex flex-wrap gap-2"
      initial="hidden"
      animate="visible"
      variants={{ hidden: {}, visible: { transition: { staggerChildren: 0.05 } } }}
    >
      {items.map((s) => (
        <motion.li
          key={s}
          variants={{
            hidden: { opacity: 0, y: 8 },
            visible: { opacity: 1, y: 0, transition: transition.enter },
          }}
        >
          <motion.button
            onClick={() => onPick(s)}
            whileHover={{ y: -2 }}
            whileTap={{ scale: 0.96 }}
            className="rounded-full border border-outline-variant bg-surface-container-lowest px-3.5 py-1.5 text-sm text-on-surface transition-colors hover:border-primary-container hover:text-primary-container focus-visible:outline-2 focus-visible:outline-primary-container"
          >
            {s}
          </motion.button>
        </motion.li>
      ))}
    </motion.ul>
  );
}

/* VoiceWaveform: real microphone level meter. Started only by user action,
   audio is analysed locally and never recorded or sent anywhere. */
export function VoiceWaveform() {
  const [state, setState] = useState<"idle" | "live" | "denied" | "unsupported">("idle");
  const bars = useRef<(HTMLSpanElement | null)[]>([]);
  const stopRef = useRef<() => void>(() => {});
  const reduce = useReducedMotion();

  useEffect(() => () => stopRef.current(), []);

  async function start() {
    if (!navigator.mediaDevices?.getUserMedia) return setState("unsupported");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const ctx = new AudioContext();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 64;
      ctx.createMediaStreamSource(stream).connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);
      let raf = 0;
      const loop = () => {
        analyser.getByteFrequencyData(data);
        bars.current.forEach((el, i) => {
          if (!el) return;
          const v = data[i * 2] / 255;
          if (reduce) el.style.opacity = String(0.25 + v * 0.75);
          else el.style.transform = `scaleY(${0.15 + v * 0.85})`;
        });
        raf = requestAnimationFrame(loop);
      };
      loop();
      stopRef.current = () => {
        cancelAnimationFrame(raf);
        stream.getTracks().forEach((t) => t.stop());
        void ctx.close();
      };
      setState("live");
    } catch {
      setState("denied");
    }
  }

  function stop() {
    stopRef.current();
    stopRef.current = () => {};
    setState("idle");
  }

  return (
    <div className="flex items-center gap-3">
      <button
        onClick={state === "live" ? stop : start}
        className="rounded-xl border border-outline-variant bg-surface-container-lowest px-3 py-2 text-sm font-medium text-on-surface hover:border-primary-container focus-visible:outline-2 focus-visible:outline-primary-container"
      >
        {state === "live" ? "Stop microphone" : "Try mic visualiser"}
      </button>
      <div className="flex h-8 items-center gap-1" aria-hidden>
        {Array.from({ length: 12 }).map((_, i) => (
          <span
            key={i}
            ref={(el) => {
              bars.current[i] = el;
            }}
            className="h-8 w-1 origin-center rounded-full bg-primary-container/80 will-change-transform"
            style={{ transform: "scaleY(0.15)" }}
          />
        ))}
      </div>
      <span role="status" className="text-xs text-on-surface-variant">
        {state === "denied" && "Microphone permission was denied."}
        {state === "unsupported" && "Microphone is not supported in this browser."}
        {state === "live" && "Listening locally. Nothing is recorded or sent."}
      </span>
    </div>
  );
}
