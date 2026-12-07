import { useMutation, useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../api/client";
import { GLOSSARY, type TermKey } from "../explain/glossary";
import type { Live } from "../explain/live";
import { Chip } from "./ui";

/** Only one popover is open at a time: opening one closes the others. */
const OPEN_EVENT = "nexus-infotip-open";

/**
 * The (i) icon (Stage 11, T101). A button next to a label or heading; Enter, Space or a click opens a
 * small popover with the glossary entry and, when given, an explanation of the current value. The
 * popover lives in a portal with a fixed position, so opening it never moves the page. Esc or a click
 * outside closes it.
 */
export function InfoTip({ term, live, label }: { term: TermKey; live?: Live | null; label?: string }) {
  const t = GLOSSARY[term];
  const id = useId();
  const btn = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);

  const close = useCallback((refocus: boolean) => {
    setOpen(false);
    setPos(null);
    if (refocus) btn.current?.focus();
  }, []);

  const place = useCallback(() => {
    const b = btn.current?.getBoundingClientRect();
    if (!b) return;
    const w = Math.min(320, window.innerWidth - 16);
    const h = pop.current?.offsetHeight ?? 0;
    const left = Math.max(8, Math.min(b.left - 12, window.innerWidth - w - 8));
    const below = b.bottom + 6;
    const top = below + h > window.innerHeight - 8 && b.top - 6 - h > 8 ? b.top - 6 - h : below;
    setPos({ left, top });
  }, []);

  useLayoutEffect(() => {
    if (open) place();
  }, [open, place]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      const n = e.target as Node;
      if (!pop.current?.contains(n) && !btn.current?.contains(n)) close(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        close(true);
      }
    };
    const onOther = (e: Event) => {
      if ((e as CustomEvent).detail !== id) close(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    window.addEventListener(OPEN_EVENT, onOther);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    pop.current?.focus({ preventScroll: true });
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener(OPEN_EVENT, onOther);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, id, close, place]);

  const toggle = () => {
    if (open) return close(false);
    window.dispatchEvent(new CustomEvent(OPEN_EVENT, { detail: id }));
    setOpen(true);
  };

  return (
    <>
      <button
        ref={btn}
        type="button"
        className="info-btn"
        title={`Explain ${label ?? t.title}`} // accessible name via title, so getByLabel("Fault type") still finds only the field
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        data-testid={`info-${term}`}
        data-info={term}
        onClick={(e) => {
          e.stopPropagation(); // never toggles a <details> or selects a row it sits in
          e.preventDefault();
          toggle();
        }}
      />
      {open &&
        createPortal(
          <div
            ref={pop}
            id={id}
            role="dialog"
            aria-label={t.title}
            tabIndex={-1}
            className="info-pop"
            data-testid="info-pop"
            data-term={term}
            style={pos ? { left: pos.left, top: pos.top } : { left: -9999, top: 0, visibility: "hidden" }}
          >
            <div className="ip-title">{t.title}</div>
            <div data-testid="ip-def">{t.def}</div>
            <div className="ip-k">Why it matters here</div>
            <div>{t.why}</div>
            <div className="ip-k">In this project</div>
            <div>{t.here}</div>
            {live && <LiveBlock live={live} />}
          </div>,
          document.body,
        )}
    </>
  );
}

/** The current value in words, with the optional local-model rephrase (never default, never automatic). */
function LiveBlock({ live }: { live: Live }) {
  const llm = useQuery({ queryKey: ["llm"], queryFn: api.llm, staleTime: 10_000, retry: false });
  const canRephrase = llm.data?.selected === "ollama" && llm.data.available !== false;
  const re = useMutation({ mutationFn: (l: Live) => api.rephrase({ text: l.text, numbers: l.numbers }) });
  // A rephrase belongs to the exact template it was made from (T102). From the press on, the block shows
  // that frozen template (or its rephrase), never a rephrase next to newer numbers; a note says when the
  // live value has moved on since.
  const frozen = re.variables;
  const result = re.data;
  const used = result?.rephrased === true;
  const failed = re.isError || (result && !used);
  const shown = frozen ?? live;
  const stale = frozen != null && frozen.text !== live.text;
  return (
    <div className="ip-live" data-testid="ip-live">
      <div className="ip-k" style={{ marginTop: 0 }}>{frozen ? "When you pressed Rephrase" : "Right now"}</div>
      <div data-testid="ip-live-text">{used ? result!.text : shown.text}</div>
      {stale && (
        <div className="t2" data-testid="ip-stale" style={{ fontSize: 12 }}>
          The live value has changed since; close and reopen for the current figures.
        </div>
      )}
      <div className="ip-row">
        {used && <Chip tone="vio">local model</Chip>}
        {!used && <Chip tone="gray">template</Chip>}
        {canRephrase && !used && (
          <button type="button" className="btn2 sm" data-testid="ip-rephrase" disabled={re.isPending} onClick={() => re.mutate(live)}>
            {re.isPending ? "Rephrasing (up to 90 s)..." : "Rephrase with local model"}
          </button>
        )}
      </div>
      {failed && (
        <div className="note warn" role="status" data-testid="ip-fallback" style={{ marginTop: 6 }}>
          Local model text not used, showing template text. {re.isError ? (re.error as Error).message : result?.reason}
        </div>
      )}
    </div>
  );
}
