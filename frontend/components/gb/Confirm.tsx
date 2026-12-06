"use client";

import { useEffect, useRef, useState } from "react";
import { GbButton } from "./Button";

/**
 * A two-step destructive button that never loses the keyboard. The first press asks; focus moves to the safe answer ("No"). Choosing "No"
 * (or pressing Escape) returns focus to the button that asked.
 */
export function ConfirmButton({ label, ariaLabel, question, yesLabel, onYes, testId }: {
  label: string;
  ariaLabel: string;
  question: string;
  yesLabel: string;
  onYes: () => void;
  testId: string;
}) {
  const [asking, setAsking] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const no = useRef<HTMLButtonElement>(null);
  const returning = useRef(false);
  useEffect(() => {
    if (asking) no.current?.focus();
    else if (returning.current) {
      returning.current = false;
      trigger.current?.focus();
    }
  }, [asking]);
  const cancel = () => {
    returning.current = true;
    setAsking(false);
  };
  if (!asking) {
    return <GbButton ref={trigger} size="sm" variant="quiet" onClick={() => setAsking(true)} aria-label={ariaLabel} data-testid={testId}>{label}</GbButton>;
  }
  return (
    <span role="group" aria-label={ariaLabel} className="flex items-center gap-2 text-[0.875rem]" onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); cancel(); } }}>
      {question}
      <GbButton size="sm" onClick={() => { setAsking(false); onYes(); }} aria-label={yesLabel} data-testid={`${testId}-yes`}>Yes</GbButton>
      <GbButton ref={no} size="sm" variant="quiet" onClick={cancel}>No</GbButton>
    </span>
  );
}
