import type { Scheme } from "../api";
import { shortDate, shortName } from "../format";
import { Icon } from "./Icon";

interface Props {
  schemes: Scheme[];
  waiting: boolean;
  onAsk: (question: string) => void;
}

export function Footer({ schemes, waiting, onAsk }: Props) {
  const dates = new Set(schemes.map((scheme) => scheme.nav_as_of));
  const [date] = dates;
  // One date is only shown if it is true of every scheme.
  const when = dates.size === 1 && date ? ` (${shortDate(date)})` : "";
  return (
    <footer className="flex flex-col items-center gap-3 pt-1 text-center text-label-md font-medium text-on-surface-variant">
      {schemes.length > 0 && (
        <div className="flex flex-wrap items-center justify-center gap-1.5">
          <h2 id="navs" className="mr-0.5">
            NAV{when}:
          </h2>
          <ul aria-labelledby="navs" className="contents">
            {schemes.map((scheme) => (
              <li key={scheme.id}>
                <button
                  type="button"
                  aria-disabled={waiting}
                  onClick={() => onAsk(`What is the NAV of ${scheme.name}?`)}
                  className="inline-flex min-h-6 items-center gap-1.5 rounded-full border border-outline-variant bg-card px-2.5 py-1 font-mono text-[11px] text-on-surface transition-colors hover:border-primary"
                >
                  <span>{shortName(scheme.name)}</span>
                  <span className="text-primary">{scheme.nav ?? "not stated"}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p id="privacy" className="flex items-start gap-1.5">
        <Icon name="lock" className="mt-px size-3.5 shrink-0" />
        <span>Do not enter PAN, Aadhaar, account numbers, OTPs, emails or phone numbers.</span>
      </p>
      <p className="max-w-lg text-balance">
        This assistant doesn't save your questions. Some may be sent to Groq, an AI service in the
        US, to work out what is being asked. Groq has its own rules on how long it keeps them.
      </p>
    </footer>
  );
}
