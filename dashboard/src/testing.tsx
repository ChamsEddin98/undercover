import { render } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { vi } from "vitest";
import type { Claim, ClaimRow, Customer, Handler, Policy } from "./api";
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

export const handlers: Handler[] = [
  {
    handler_id: "HND-01",
    name: "Dana Whitfield",
    role: "Senior Claims Handler",
    can_approve_over_limit: true,
  },
];

export function stubApi(responses: Record<string, unknown>) {
  const fetchMock = vi.fn((path: string) => {
    if (!(path in responses)) {
      return Promise.resolve(
        new Response(JSON.stringify({ detail: `${path} not found` }), {
          status: 404,
        }),
      );
    }
    return Promise.resolve(new Response(JSON.stringify(responses[path])));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  return { router, ...render(<RouterProvider router={router} />) };
}
