import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  claim,
  customer,
  handlers,
  policy,
  renderAt,
  row,
  run,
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

it("shows both sets of instructions read only", async () => {
  stubApi({
    "/api/instructions": {
      queue: "Run the queue.",
      claim: "Decide the claim.",
    },
  });
  renderAt("/instructions");
  const queue = await screen.findByLabelText("Running the queue");
  expect(queue.textContent).toBe("Run the queue.");
  expect(screen.getByLabelText("Working a claim").textContent).toBe(
    "Decide the claim.",
  );
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("shows the instructions' Markdown as formatted text", async () => {
  stubApi({
    "/api/instructions": {
      queue: "",
      claim:
        "# UnderCover Agent\n\n## Deciding\n\n1. Read the **claim**.\n\n<b>raw</b>",
    },
  });
  renderAt("/instructions");
  expect(
    await screen.findByRole("heading", { name: "UnderCover Agent" }),
  ).toBeDefined();
  expect(screen.getByRole("heading", { name: "Deciding" })).toBeDefined();
  expect(screen.getByRole("listitem").textContent).toBe("Read the claim.");
  expect(screen.getByText("claim").tagName).toBe("STRONG");
  expect(document.querySelector("b")).toBeNull();
  expect(screen.queryByText(/#/)).toBeNull();
});

function stepOf(
  step_id: number,
  kind: "tool_call" | "tool_result" | "message" | "error",
  name: string,
  content: string,
) {
  return {
    step_id,
    claim_id: "CLM-1001",
    kind,
    name,
    content,
    created_at: "2026-12-01T10:00:00+00:00",
  };
}

it("shows each step folded, coloured by kind, with JSON as a tree", async () => {
  claimApi({
    state: "decided",
    steps: [
      stepOf(1, "tool_call", "get_policy", "{}"),
      stepOf(
        2,
        "tool_result",
        "get_policy",
        '{"plan":"premium","limits":{"baggage":500,"active":true,"note":null}}',
      ),
      stepOf(3, "message", "agent", "The bag came **late**."),
      stepOf(4, "tool_result", "pay_claim", "Refused (403): needs sign-off"),
    ],
  });
  renderAt("/claims/CLM-1001");
  const steps = await screen.findByRole("list", { name: "Agent steps" });
  const list = within(steps);

  expect(list.getByText("No arguments")).toBeDefined();
  expect(list.getByText("2 fields: plan, limits")).toBeDefined();
  expect(list.queryByText('"premium"')).toBeNull();

  fireEvent.click(list.getByRole("button", { name: /Result from Get policy/ }));
  expect(list.getByText('"premium"')).toBeDefined();
  expect(list.getByText("500")).toBeDefined();
  expect(list.getByText("true")).toBeDefined();
  expect(list.getByText("null")).toBeDefined();
  fireEvent.click(list.getByRole("button", { name: /limits/ }));
  expect(list.queryByText("500")).toBeNull();
  expect(list.getByText(/3 fields/)).toBeDefined();

  expect(list.getByText("late").tagName).toBe("STRONG");
  expect(list.getByText("Refused")).toBeDefined();
  expect(list.getByText("Refused (403): needs sign-off")).toBeDefined();
});

it("shows an error page for an unknown claim", async () => {
  stubApi({});
  renderAt("/claims/CLM-0000");
  expect(await screen.findByText("Page not available")).toBeDefined();
  expect(screen.getByText("/api/claims/CLM-0000 not found")).toBeDefined();
});

it("shows the run's to-do list and its progress on the queue", async () => {
  stubApi({ "/api/claims": [row], "/api/runs/current": run });
  renderAt("/");
  const todos = await screen.findByRole("list", { name: "To-do list" });
  const items = within(todos).getAllByRole("listitem");
  expect(items).toHaveLength(2);
  expect(within(items[0]).getByText("Done")).toBeDefined();
  expect(within(items[1]).getByText("To do")).toBeDefined();
  expect(within(items[1]).getByText("Decide CLM-1002, baggage")).toBeDefined();
  expect(screen.getByLabelText("Run progress").textContent).toBe("1 of 2 done");
  expect(screen.getByText("Running")).toBeDefined();
  expect(screen.getByText(/At most 5 claims/)).toBeDefined();
});

it("shows a finished run's summary as plain text", async () => {
  stubApi({
    "/api/claims": [row],
    "/api/runs/current": {
      ...run,
      state: "finished",
      summary: "**Two** decided.\n![x](https://example.com/x.png)",
    },
  });
  renderAt("/");
  const summary = await screen.findByLabelText("Run summary");
  expect(summary.textContent).toBe(
    "**Two** decided.\n![x](https://example.com/x.png)",
  );
  expect(document.querySelector("img")).toBeNull();
  expect(screen.getByText("The last run")).toBeDefined();
});

it("shows no run panel before the first run", async () => {
  stubApi({ "/api/claims": [row] });
  renderAt("/");
  await screen.findByRole("table", { name: "Claims" });
  expect(screen.queryByRole("list", { name: "To-do list" })).toBeNull();
});

it("shows a run that is still planning", async () => {
  stubApi({ "/api/claims": [row], "/api/runs/current": { ...run, todos: [] } });
  renderAt("/");
  expect(
    await screen.findByText("The agent is planning its work."),
  ).toBeDefined();
});

it("counts and shows a claim left for a handler", async () => {
  stubApi({ "/api/claims": [{ ...row, state: "needs_handler" }] });
  renderAt("/");
  const table = await screen.findByRole("table", { name: "Claims" });
  expect(within(table).getByText("Left for a handler")).toBeDefined();
  expect(screen.getByLabelText("Left for a handler count").textContent).toBe(
    "1",
  );
});

it("shows the sections the agent read and its failures", async () => {
  claimApi({
    state: "needs_handler",
    attempts: 2,
    steps: [
      stepOf(
        1,
        "tool_call",
        "read_section",
        '{"document":"manual","number":9}',
      ),
      stepOf(
        2,
        "tool_result",
        "read_section",
        '{"document":"manual","number":9,"title":"Repeat claims","text":"## 9."}',
      ),
      stepOf(
        3,
        "tool_result",
        "read_section",
        '{"document":"wording","number":3,"title":"Trip Delay","text":"## 3."}',
      ),
      stepOf(
        4,
        "tool_result",
        "read_section",
        '{"document":"manual","number":9,"title":"Repeat claims","text":"## 9."}',
      ),
      stepOf(5, "tool_result", "read_section", "Refused (404): no section 99"),
      stepOf(6, "error", "agent", "ConnectionError: The provider timed out."),
    ],
  });
  renderAt("/claims/CLM-1001");
  const sections = await screen.findByRole("list", { name: "Sections read" });
  expect(
    within(sections)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual([
    "Claims manual, 9. Repeat claims",
    "Policy wording, 3. Trip Delay",
  ]);
  expect(
    screen.getByText(
      "The agent failed twice on this claim, so it is left for a handler.",
    ),
  ).toBeDefined();
  const steps = within(screen.getByRole("list", { name: "Agent steps" }));
  expect(steps.getByText("The agent failed")).toBeDefined();
  expect(
    steps.getByText("ConnectionError: The provider timed out."),
  ).toBeDefined();
});
