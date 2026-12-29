import { Icon } from "./Icon";

const EXAMPLES = [
  {
    topic: "Expense & exit load",
    question: "What is the expense ratio and exit load of HDFC Mid Cap Fund?",
  },
  {
    topic: "SIP & benchmark",
    question: "What is the minimum SIP and benchmark for HDFC Small Cap Fund?",
  },
  { topic: "Riskometer", question: "What is the riskometer level of HDFC Multi Cap Fund?" },
];

interface Props {
  waiting: boolean;
  onAsk: (question: string) => void;
}

export function Examples({ waiting, onAsk }: Props) {
  return (
    <ul aria-label="Example questions" className="grid gap-3 md:grid-cols-3">
      {EXAMPLES.map(({ topic, question }, position) => (
        <li
          key={question}
          className="flex animate-rise"
          style={{ animationDelay: `${160 + position * 70}ms` }}
        >
          <button
            type="button"
            aria-disabled={waiting}
            onClick={() => onAsk(question)}
            className="group flex w-full flex-col gap-3 rounded-md border border-outline-variant bg-card p-4 text-left transition hover:border-primary hover:bg-container-low hover:shadow-md motion-safe:hover:-translate-y-0.5 motion-safe:active:translate-y-0"
          >
            <span className="flex w-full items-center justify-between gap-2">
              <span className="text-[11px] font-semibold tracking-wider text-primary uppercase">
                {topic}
              </span>
              <Icon
                name="north_east"
                className="size-4 shrink-0 text-on-surface-variant group-hover:text-primary"
              />
            </span>
            <span data-part="example" className="text-body-md leading-snug font-medium">
              {question}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
