import { Icon } from "./Icon";

export function Welcome() {
  return (
    <section aria-label="Welcome" className="flex animate-rise flex-col items-center gap-2.5 text-center">
      <p className="inline-flex items-center gap-2 rounded-full border border-outline-variant bg-container px-3 py-1 text-label-md font-medium text-on-surface-variant">
        <Icon name="candlestick_chart" className="size-4 text-primary" />
        <span>HDFC Mutual Fund · Facts from Groww</span>
      </p>
      <h2 className="font-headline text-display-sm tracking-tight text-balance sm:text-display-lg">
        Welcome to the Mutual Fund ChatBot
      </h2>
      <p className="max-w-xl text-body-lg text-balance text-on-surface-variant">
        Ask about the NAV, expense ratio, exit load, minimum investment, riskometer, holdings or
        fund managers of ten HDFC schemes. Answers are at most 3 sentences, with a link to the source.
      </p>
    </section>
  );
}
