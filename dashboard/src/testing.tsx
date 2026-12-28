import { act, render, waitFor } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { vi } from "vitest";
import type { Claim, ClaimRow, Customer, Handler, Policy, Run } from "./api";
import { routes } from "./routes";

export const row: ClaimRow = {
  claim_id: "CLM-1001",
  claim_type: "trip_delay",
  summary: "Flight home canceled",
  amount_claimed: 420,
  submitted_on: "2026-06-24",
  state: "waiting",
  decision: null,
  payout: null,
};

export const claim: Claim = {
  ...row,
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  incident_date: "2026-06-18",
  incident_location: "Rome, Italy",
  attempts: 0,
  story: "My flight home from Rome was canceled.",
  items: [
    { description: "Airport hotel", category: "accommodation", amount: 420 },
  ],
  documents: [
    {
      name: "Cancellation notice",
      type: "carrier_report",
      content: "Canceled.",
    },
  ],
  reason: null,
  policy_section: null,
  steps: [],
  payment: null,
};

export const policy: Policy = {
  policy_id: "POL-2001",
  plan: "premium",
  purchased_on: "2026-04-22",
  sold_through: "Meridian Air checkout",
  trip: {
    destination: "Rome, Italy",
    departs_on: "2026-06-10",
    returns_on: "2026-06-18",
    trip_cost: 3100,
  },
  travelers: ["Maya Patel"],
  plan_details: { name: "UnderCover Premium", deductible: 50 },
  add_on_details: [],
};

export const customer: Customer = {
  customer_id: "CUS-3001",
  name: "Maya Patel",
  customer_since: "2023-04-11",
  previous_claims: [
    {
      claim_id: "CLM-0412",
      filed_on: "2024-08-19",
      claim_type: "baggage_delay",
      summary: "Checked bag arrived late",
      outcome: "approved",
      amount_paid: 140,
    },
  ],
};

export const run: Run = {
  run_id: 1,
  cap: 5,
  state: "running",
  todos: [
    {
      claim_id: "CLM-1001",
      text: "Decide CLM-1001, trip delay",
      status: "done",
    },
    { claim_id: "CLM-1002", text: "Decide CLM-1002, baggage", status: "todo" },
  ],
  summary: null,
  started_at: "2026-12-01T10:00:00+00:00",
  finished_at: null,
};

export const handlers: Handler[] = [
  {
    handler_id: "HND-01",
    name: "Dana Whitfield",
    role: "Senior Claims Handler",
    can_approve_over_limit: true,
  },
];

/** Answers fetch from a map of "path" or "METHOD path" to a JSON body, or to a
 * [status, body] pair. Anything else is a 404. */
export function stubApi(responses: Record<string, unknown>) {
  const fetchMock = vi.fn((path: string, init?: RequestInit) => {
    const key = init?.method ? `${init.method} ${path}` : path;
    if (!(key in responses)) {
      return Promise.resolve(
        new Response(JSON.stringify({ detail: `${path} not found` }), {
          status: 404,
        }),
      );
    }
    const answer = responses[key];
    const [status, body] =
      Array.isArray(answer) && typeof answer[0] === "number"
        ? (answer as [number, unknown])
        : [200, answer];
    return Promise.resolve(new Response(JSON.stringify(body), { status }));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const sources: FakeEventSource[] = [];

/** Stands in for the browser's EventSource, so tests can send live events. */
export class FakeEventSource {
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  static readonly CLOSED = 2;
  readyState = 1;
  closed = false;
  private listeners = new Map<string, (event: MessageEvent<string>) => void>();

  constructor(readonly url: string) {
    sources.push(this);
  }

  addEventListener(
    type: string,
    listener: (event: MessageEvent<string>) => void,
  ) {
    this.listeners.set(type, listener);
  }

  close() {
    this.closed = true;
  }

  emit(type: string, data: unknown) {
    act(() => {
      this.listeners.get(type)?.(
        new MessageEvent(type, { data: JSON.stringify(data) }),
      );
    });
  }
}

export function renderAt(path: string) {
  // A source left from an earlier test must never stand in for this page's own.
  sources.length = 0;
  vi.stubGlobal("EventSource", FakeEventSource);
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  return { router, ...render(<RouterProvider router={router} />) };
}

export function live(): FakeEventSource {
  const source = sources.at(-1);
  if (!source) throw new Error("No EventSource was opened");
  return source;
}

/** Waits until the page has opened its EventSource, and returns it. */
export async function opened(): Promise<FakeEventSource> {
  return waitFor(() => live());
}
