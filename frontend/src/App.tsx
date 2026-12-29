import { useEffect, useRef, useState } from "react";

import { ask, getSchemes, type Reply, type Scheme } from "./api";
import { Composer } from "./components/Composer";
import { Examples } from "./components/Examples";
import { Footer } from "./components/Footer";
import { Glow } from "./components/Glow";
import { Header } from "./components/Header";
import { Thread, type Exchange } from "./components/Thread";
import { Welcome } from "./components/Welcome";

// After these the question stays in the box, so it can be corrected or sent again.
const KEEP_QUESTION: Reply["type"][] = ["clarify", "error"];

export function App() {
  const [schemes, setSchemes] = useState<Scheme[]>([]);
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [draft, setDraft] = useState("");
  const pending = useRef<AbortController | null>(null);
  const nextId = useRef(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    // Without them the page still works; it only lacks the NAV row and answer titles.
    getSchemes().then(setSchemes, () => {});
  }, []);

  const waiting = exchanges.at(-1)?.reply === null;

  async function send(text: string) {
    if (pending.current) return;
    const question = text.trim();
    const id = nextId.current++;
    if (!question) {
      const reply: Reply = { type: "clarify", text: "Please type a question first." };
      setExchanges((all) => [...all, { id, question: null, reply }]);
      input.current?.focus();
      return;
    }
    const controller = new AbortController();
    pending.current = controller;
    setDraft(question);
    setExchanges((all) => [...all, { id, question, reply: null }]);

    const reply = await ask(question, controller.signal);
    if (controller.signal.aborted) return;
    pending.current = null;
    // Take personal details off the screen too.
    const shown = reply.type === "privacy" ? null : question;
    setExchanges((all) => all.map((e) => (e.id === id ? { id, question: shown, reply } : e)));
    if (!KEEP_QUESTION.includes(reply.type)) {
      // Leave anything typed while waiting.
      setDraft((current) => (current === question ? "" : current));
    }
  }

  function reset() {
    pending.current?.abort();
    pending.current = null;
    setExchanges([]);
    setDraft("");
    input.current?.focus();
  }

  const started = exchanges.length > 0;
  return (
    <div className="flex min-h-dvh flex-col">
      {!started && <Glow />}
      <Header onReset={reset} />
      <main
        className={`mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 px-4 py-6 sm:px-6 sm:py-10 ${started ? "" : "justify-center"}`}
      >
        {!started && <Welcome />}
        <Thread exchanges={exchanges} schemes={schemes} />
        <Composer
          ref={input}
          draft={draft}
          waiting={waiting}
          sticky={started}
          onDraft={setDraft}
          onAsk={send}
        />
        {!started && <Examples waiting={waiting} onAsk={send} />}
        <Footer schemes={schemes} waiting={waiting} rising={!started} onAsk={send} />
      </main>
    </div>
  );
}
