import { Icon } from "./Icon";

export function Header({ onReset }: { onReset: () => void }) {
  return (
    <header className="sticky top-0 z-20 border-b border-outline-variant bg-card">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-x-3 gap-y-2 px-4 py-2.5 sm:px-6 sm:py-3.5">
        <div className="flex items-center gap-3">
          <div className="hidden size-9 shrink-0 items-center justify-center rounded-md bg-primary text-on-primary sm:flex">
            <Icon name="fact_check" className="size-5" />
          </div>
          <div>
            <h1 className="font-headline text-title-lg leading-tight">Mutual Fund ChatBot</h1>
            <p className="hidden text-label-md font-medium text-on-surface-variant sm:block">
              Facts about 10 HDFC Mutual Fund schemes, from Groww
            </p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <p className="inline-flex items-center gap-1.5 rounded-full border border-outline-variant bg-secondary-container px-3 py-1 text-label-md font-semibold text-on-secondary-container">
            <span className="size-2 shrink-0 rounded-full bg-primary" aria-hidden="true" />
            <span>Facts-only. No investment advice.</span>
          </p>
          <button
            type="button"
            onClick={onReset}
            aria-label="Clear conversation"
            title="Clear conversation"
            className="inline-flex size-9 items-center justify-center rounded-sm border border-outline-variant bg-card text-on-surface-variant transition-colors hover:bg-container-high hover:text-on-surface"
          >
            <Icon name="refresh" className="size-4.5" />
          </button>
        </div>
      </div>
    </header>
  );
}
