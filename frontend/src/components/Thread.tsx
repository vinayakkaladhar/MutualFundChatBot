import { useEffect, useRef } from "react";

import { safeLink, type Reply, type ReplyType, type Scheme } from "../api";
import { Icon } from "./Icon";

export interface Exchange {
  id: number;
  question: string | null; // null when there was none, or it held personal details
  reply: Reply | null; // null while waiting
}

// Title and badge for each kind of reply. An answer is titled with its scheme if that is known.
const LABELS: Record<ReplyType, [title: string, badge: string]> = {
  answer: ["Fact from the source", "Verified fact"],
  refusal: ["I can't give advice", "Advice refused"],
  performance: ["I don't cover returns", "No performance data"],
  clarify: ["I need a little more", "Needs detail"],
  not_found: ["I can't answer that", "Not in sources"],
  privacy: ["Personal details found", "Message not used"],
  error: ["That didn't work", "Error"],
};

function ReplyCard({ reply, schemes }: { reply: Reply; schemes: Scheme[] }) {
  const [label, badge] = LABELS[reply.type] ?? LABELS.error;
  const scheme =
    reply.type === "answer" && schemes.find((each) => each.source_url === reply.source_url);
  const link = safeLink(reply.source_url);
  const isAnswer = reply.type === "answer";
  const isWarning = ["refusal", "privacy", "error"].includes(reply.type);
  return (
    <article
      data-reply={reply.type}
      className={`animate-message overflow-hidden rounded-md border bg-card shadow-sm ${isWarning ? "border-tertiary/50" : "border-outline-variant"}`}
    >
      <header className="flex flex-wrap items-center justify-between gap-2 px-5 pt-4 pb-2">
        <div className="flex items-center gap-2">
          <Icon
            name={isAnswer ? "verified" : "info"}
            className={`size-4.5 shrink-0 ${isWarning ? "text-tertiary" : "text-primary"}`}
          />
          <h2 className="text-title-md font-semibold">{scheme ? scheme.name : label}</h2>
        </div>
        <span
          className={`rounded-full px-2.5 py-0.5 text-label-md font-semibold ${isWarning ? "bg-error-container text-on-error-container" : "bg-secondary-container text-on-secondary-container"}`}
        >
          {badge}
        </span>
      </header>
      <p data-part="text" className="px-5 pb-4 text-[15px] leading-relaxed">
        {reply.text}
      </p>
      {(link || reply.footer) && (
        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-outline-variant bg-container px-5 py-3 text-label-md">
          {link && (
            <a
              href={link.href}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-6 items-center gap-1 font-semibold text-primary hover:underline"
            >
              <span>
                Source: {link.hostname.replace(/^www\./, "")}
                <span className="sr-only"> (opens in a new tab)</span>
              </span>
              <Icon name="open_in_new" className="size-3.5" />
            </a>
          )}
          {reply.footer && (
            <span className="font-mono font-medium text-on-surface-variant">{reply.footer}</span>
          )}
        </footer>
      )}
    </article>
  );
}

export function Thread({ exchanges, schemes }: { exchanges: Exchange[]; schemes: Scheme[] }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (exchanges.length) end.current?.scrollIntoView({ block: "nearest" });
  }, [exchanges]);

  return (
    // Always present, even when empty, or screen readers can miss the first reply. The negative
    // margin removes the gap it would leave.
    <div
      role="log"
      aria-live="polite"
      aria-label="Conversation"
      className="flex flex-col gap-4 empty:-mt-6"
    >
      {exchanges.map(({ id, question, reply }, position) => (
        <div
          key={id}
          ref={position === exchanges.length - 1 ? end : null}
          data-exchange
          // Room for the header above and the question box below, which stay on screen.
          className="flex scroll-mt-28 scroll-mb-44 flex-col gap-4"
        >
          {question && (
            <p className="max-w-xl animate-message self-end rounded-md bg-primary px-4 py-2.5 text-body-md wrap-anywhere text-on-primary shadow-sm">
              <span className="sr-only">You asked: </span>
              <span data-part="question">{question}</span>
            </p>
          )}
          {reply ? (
            <ReplyCard reply={reply} schemes={schemes} />
          ) : (
            <p className="flex animate-message items-center gap-2.5 text-body-md text-on-surface-variant">
              <span className="flex gap-1" aria-hidden="true">
                {[0, 150, 300].map((delay) => (
                  <span
                    key={delay}
                    className="size-1.5 animate-think rounded-full bg-primary"
                    style={{ animationDelay: `${delay}ms` }}
                  />
                ))}
              </span>
              Checking the facts…
            </p>
          )}
        </div>
      ))}
    </div>
  );
}
