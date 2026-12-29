import type { Ref } from "react";

import { Icon } from "./Icon";

const MAX_LENGTH = 500;

interface Props {
  ref: Ref<HTMLInputElement>;
  draft: string;
  waiting: boolean;
  sticky: boolean;
  onDraft: (draft: string) => void;
  onAsk: (question: string) => void;
}

export function Composer({ ref, draft, waiting, sticky, onDraft, onAsk }: Props) {
  const left = MAX_LENGTH - draft.length;
  return (
    <form
      autoComplete="off"
      onSubmit={(event) => {
        event.preventDefault();
        onAsk(draft);
      }}
      className={`rounded-lg border border-outline bg-card p-2 shadow-sm focus-within:border-primary focus-within:ring-2 focus-within:ring-primary sm:p-2.5 ${sticky ? "sticky bottom-2 z-10 sm:bottom-4" : "animate-rise [animation-delay:80ms]"}`}
    >
      <div className="flex items-center gap-2">
        <Icon
          name="search"
          className="ml-2 hidden size-5 shrink-0 text-on-surface-variant sm:block"
        />
        <input
          ref={ref}
          type="text"
          value={draft}
          onChange={(event) => onDraft(event.target.value)}
          maxLength={MAX_LENGTH}
          spellCheck={false}
          enterKeyHint="send"
          aria-label="Your question"
          aria-describedby="privacy"
          placeholder="Ask a factual question, e.g. exit load of HDFC Silver ETF FoF"
          // The box around it shows the focus. 16px on phones stops iOS from zooming in.
          className="w-full min-w-0 bg-transparent px-2 py-2.5 text-[16px] text-ellipsis outline-none placeholder:text-on-surface-variant sm:text-body-md"
        />
        <button
          type="submit"
          // Not "disabled", which would take the keyboard focus away.
          aria-disabled={waiting}
          className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-sm bg-primary px-5 py-2.5 text-body-md font-semibold text-on-primary transition hover:bg-on-secondary-container motion-safe:active:scale-97"
        >
          <span>{waiting ? "Checking…" : "Ask"}</span>
          {!waiting && <Icon name="arrow_forward" className="size-4.5" />}
        </button>
      </div>
      {left <= 100 && (
        <p
          data-part="count"
          className="px-2 pt-1 text-right text-label-md font-medium text-on-surface-variant tabular-nums"
        >
          {left} characters left
        </p>
      )}
    </form>
  );
}
