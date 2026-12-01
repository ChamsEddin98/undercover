import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  claim,
  customer,
  handlers,
  policy,
  renderAt,
  row,
  stubApi,
} from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function claimApi(overrides: Partial<typeof claim> = {}) {
  return stubApi({
    "/api/claims/CLM-1001": { ...claim, ...overrides },
    "/api/policies/POL-2001": policy,
    "/api/customers/CUS-3001": customer,
    "/api/handlers": handlers,
  });
}

it("shows the queue with each claim's state and the counts", async () => {
  stubApi({
    "/api/claims": [
      row,
      {
        ...row,
        claim_id: "CLM-1002",
        state: "decided",
        decision: "approve",
        payout: 1250,
      },
    ],
  });
  renderAt("/");
  const table = await screen.findByRole("table", { name: "Claims" });
  expect(within(table).getByRole("link", { name: "CLM-1001" })).toHaveProperty(
    "href",
    expect.stringContaining("/claims/CLM-1001") as string,
  );
  expect(within(table).getByText("Approved")).toBeDefined();
  expect(within(table).getByText("$1,250.00")).toBeDefined();
  expect(screen.getByLabelText("Waiting count").textContent).toBe("1");
  expect(screen.getByLabelText("Decided count").textContent).toBe("1");
});

it("shows a claim in full before the agent works it", async () => {
  claimApi();
  renderAt("/claims/CLM-1001");
  expect(
    await screen.findByText("My flight home from Rome was canceled."),
  ).toBeDefined();
  expect(screen.getByText("Airport hotel")).toBeDefined();
  expect(screen.getByText("Cancellation notice")).toBeDefined();
  expect(screen.getByText("UnderCover Premium")).toBeDefined();
  expect(screen.getByText(/Checked bag arrived late/)).toBeDefined();
  expect(
    screen.getByText("The agent hasn't worked this claim yet."),
  ).toBeDefined();
  expect(screen.getByText("No steps yet.")).toBeDefined();
});

it("shows the agent's decision, payment and steps", async () => {
  claimApi({
    state: "decided",
    decision: "approve",
    payout: 420,
    reason: "The delay is covered.",
    policy_section: "3. Trip Delay",
    payment: {
      amount: 420,
      signed_off_by: null,
      paid_at: "2026-12-01T10:00:00+00:00",
    },
    steps: [
      {
        step_id: 1,
        claim_id: "CLM-1001",
        kind: "tool_call",
        name: "get_claim",
        content: "{}",
        created_at: "2026-12-01T10:00:00+00:00",
      },
    ],
  });
  renderAt("/claims/CLM-1001");
  expect(await screen.findByText("The delay is covered.")).toBeDefined();
  expect(screen.getByText("Policy section: 3. Trip Delay")).toBeDefined();
  expect(screen.getByText(/Paid \$420.00/)).toBeDefined();
  const steps = screen.getByRole("list", { name: "Agent steps" });
  expect(within(steps).getByText(/Calls Get claim/)).toBeDefined();
});

it("shows that the agent is working", async () => {
  claimApi({ state: "in_progress" });
  renderAt("/claims/CLM-1001");
  expect(
    await screen.findByRole("progressbar", { name: "The agent is working" }),
  ).toBeDefined();
});

it("shows the instructions read only", async () => {
  stubApi({ "/api/instructions": { text: "You are the UnderCover Agent." } });
  renderAt("/instructions");
  const text = await screen.findByLabelText("Instructions");
  expect(text.textContent).toBe("You are the UnderCover Agent.");
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("shows an error page for an unknown claim", async () => {
  stubApi({});
  renderAt("/claims/CLM-0000");
  expect(await screen.findByText("Page not available")).toBeDefined();
  expect(screen.getByText("/api/claims/CLM-0000 not found")).toBeDefined();
});
