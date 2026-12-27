export type ReplyType =
  | "answer"
  | "refusal"
  | "performance"
  | "clarify"
  | "not_found"
  | "privacy"
  | "error";

export interface Reply {
  type: ReplyType;
  text: string;
  source_url?: string | null;
  footer?: string | null;
}

export interface Scheme {
  id: string;
  name: string;
  source_url: string;
  nav: string | null;
  nav_as_of: string | null;
}

// Longer than the server's own limit for the language model.
const TIMEOUT_MS = 30_000;
const FAILED: Reply = { type: "error", text: "Something went wrong. Please try again later." };
const NO_CONNECTION: Reply = {
  type: "error",
  text: "The assistant can't be reached. Your question is still in the box, so please try again.",
};

/** Always gives something to show. */
export async function ask(question: string, stop: AbortSignal): Promise<Reply> {
  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
      signal: AbortSignal.any([stop, AbortSignal.timeout(TIMEOUT_MS)]),
    });
    const reply = await response.json().catch(() => null);
    return typeof reply?.text === "string" ? { type: "error", ...reply } : FAILED;
  } catch {
    return NO_CONNECTION;
  }
}

export async function getSchemes(): Promise<Scheme[]> {
  const response = await fetch("/api/schemes");
  if (!response.ok) throw new Error(`status ${response.status}`);
  return response.json();
}

/** Only links to secure pages are shown. */
export function safeLink(address?: string | null): URL | null {
  const url = address ? URL.parse(address) : null;
  return url?.protocol === "https:" ? url : null;
}
