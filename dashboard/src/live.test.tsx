import {
  act,
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Step } from "./api";
import {
  claim,
  customer,
  handlers,
  live,
  opened,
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

const step: Step = {
  step_id: 7,
  claim_id: "CLM-1001",
  kind: "message",
  name: "agent",
  content: "Reading the policy wording.",
  created_at: "2026-12-01T10:00:00+00:00",
};

/** How many times the queue page loaded its claims. */
function queueLoads(fetchMock: ReturnType<typeof stubApi>): number {
  return fetchMock.mock.calls.filter(([path]) => path === "/api/claims").length;
}

function claimApi(extra: Record<string, unknown> = {}) {
  return stubApi({
    "/api/claims/CLM-1001": { ...claim, state: "in_progress" },
    "/api/policies/POL-2001": policy,
    "/api/customers/CUS-3001": customer,
    "/api/handlers": handlers,
    ...extra,
  });
}

it("shows the connection is live once the stream opens", async () => {
  stubApi({ "/api/claims": [row] });
  renderAt("/");
  await screen.findByRole("table", { name: "Claims" });
  await opened();
  expect(screen.getByRole("status").textContent).toBe("Connecting");
  act(() => {
    live().onopen?.();
  });
  expect(screen.getByRole("status").textContent).toBe("Live");
  act(() => {
    live().onerror?.();
  });
  expect(screen.getByRole("status").textContent).toBe("Connecting");
});

it("updates a claim's state on the queue as it changes", async () => {
  stubApi({ "/api/claims": [row] });
  renderAt("/");
  const table = await screen.findByRole("table", { name: "Claims" });
  await opened();
  expect(within(table).getByText("Waiting")).toBeDefined();
  live().emit("claim_updated", { ...row, state: "in_progress" });
  expect(within(table).getByText("In progress")).toBeDefined();
  expect(screen.getByLabelText("In progress count").textContent).toBe("1");
});

it("reloads the queue when the stream asks for it", async () => {
  const fetchMock = stubApi({ "/api/claims": [row] });
  renderAt("/");
  await screen.findByRole("table", { name: "Claims" });
  (await opened()).emit("reload", {});
  await waitFor(() => {
    expect(queueLoads(fetchMock)).toBe(2);
  });
});

it("shows the agent's steps on the claim as they happen", async () => {
  claimApi();
  renderAt("/claims/CLM-1001");
  await screen.findByText("No steps yet.");
  await opened();
  live().emit("step_added", step);
  live().emit("step_added", step);
  live().emit("step_added", { ...step, step_id: 8, claim_id: "CLM-1002" });
  const steps = screen.getByRole("list", { name: "Agent steps" });
  expect(within(steps).getByText("Reading the policy wording.")).toBeDefined();
  expect(within(steps).getAllByRole("listitem")).toHaveLength(1);
});

it("reloads the claim when it changes", async () => {
  const fetchMock = claimApi();
  renderAt("/claims/CLM-1001");
  await screen.findByText("The agent is working on this claim.");
  await opened();
  live().emit("claim_updated", { ...row, claim_id: "CLM-1002" });
  live().emit("claim_updated", { ...row, state: "decided" });
  live().emit("reload", {});
  await waitFor(() => {
    const claimLoads = fetchMock.mock.calls.filter(
      ([path]) => path === "/api/claims/CLM-1001",
    );
    expect(claimLoads.length).toBeGreaterThanOrEqual(2);
  });
});

const awaiting = {
  ...claim,
  state: "awaiting_signoff",
  decision: "approve",
  payout: 1500,
  reason: "Covered.",
  policy_section: "7. Emergency Medical",
};

it("signs off a payout over the limit", async () => {
  const fetchMock = claimApi({
    "/api/claims/CLM-1001": awaiting,
    "POST /api/claims/CLM-1001/sign-off": { ...awaiting, state: "decided" },
  });
  renderAt("/claims/CLM-1001");
  fireEvent.click(
    await screen.findByRole("button", { name: "Sign off and pay" }),
  );
  await waitFor(() => {
    const post = fetchMock.mock.calls.find(
      ([, init]) => init?.method === "POST",
    );
    expect(post?.[1]?.body).toBe('{"handler_id":"HND-01"}');
  });
});

it("shows why a sign-off was refused", async () => {
  claimApi({
    "/api/claims/CLM-1001": awaiting,
    "POST /api/claims/CLM-1001/sign-off": [
      409,
      { detail: "CLM-1001 is not waiting for sign-off" },
    ],
  });
  renderAt("/claims/CLM-1001");
  fireEvent.click(
    await screen.findByRole("button", { name: "Sign off and pay" }),
  );
  expect(
    await screen.findByText("CLM-1001 is not waiting for sign-off"),
  ).toBeDefined();
});

it("opens a new connection and reloads when the stream goes quiet", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const fetchMock = stubApi({ "/api/claims": [row] });
  renderAt("/");
  await screen.findByRole("table", { name: "Claims" });
  const first = await opened();
  act(() => {
    vi.advanceTimersByTime(30_000);
  });
  first.emit("ping", {});
  act(() => {
    vi.advanceTimersByTime(30_000);
  });
  expect(live()).toBe(first);
  act(() => {
    vi.advanceTimersByTime(6_000);
  });
  expect(first.closed).toBe(true);
  expect(live()).not.toBe(first);
  act(() => {
    live().onopen?.();
  });
  await waitFor(() => {
    expect(queueLoads(fetchMock)).toBe(2);
  });
  vi.useRealTimers();
});

it("reconnects by itself when the browser gives up on the stream", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const fetchMock = stubApi({ "/api/claims": [row] });
  renderAt("/");
  await screen.findByRole("table", { name: "Claims" });
  const first = await opened();
  first.readyState = 2;
  act(() => {
    first.onerror?.();
  });
  expect(screen.getByRole("status").textContent).toBe("Connecting");
  act(() => {
    vi.advanceTimersByTime(2_000);
  });
  expect(live()).not.toBe(first);
  expect(queueLoads(fetchMock)).toBe(1);
  act(() => {
    live().onopen?.();
  });
  await waitFor(() => {
    expect(queueLoads(fetchMock)).toBe(2);
  });
  vi.useRealTimers();
});

it("updates the run's to-do list as the agent works", async () => {
  stubApi({ "/api/claims": [row] });
  renderAt("/");
  await screen.findByRole("table", { name: "Claims" });
  const source = await opened();
  source.emit("run_updated", { ...run, todos: [] });
  expect(screen.getByText("The agent is planning its work.")).toBeDefined();
  source.emit("run_updated", run);
  expect(screen.getByLabelText("Run progress").textContent).toBe("1 of 2 done");
  source.emit("run_updated", {
    ...run,
    todos: run.todos.map((todo) => ({ ...todo, status: "done" })),
  });
  expect(screen.getByLabelText("Run progress").textContent).toBe("2 of 2 done");
  // An update about an older run never replaces the newer one.
  source.emit("run_updated", { ...run, run_id: 0, todos: [] });
  expect(screen.getByLabelText("Run progress").textContent).toBe("2 of 2 done");
});
