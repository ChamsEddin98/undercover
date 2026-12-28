export type ClaimState =
  "waiting" | "in_progress" | "awaiting_signoff" | "decided" | "needs_handler";

export type Decision = "approve" | "decline" | "refer";

export interface ClaimRow {
  claim_id: string;
  claim_type: string;
  summary: string;
  amount_claimed: number;
  submitted_on: string;
  state: ClaimState;
  decision: Decision | null;
  payout: number | null;
}

export interface Item {
  description: string;
  category: string;
  amount: number;
}

export interface ClaimDocument {
  name: string;
  type: string;
  content: string;
}

export interface Step {
  step_id: number;
  claim_id: string;
  kind: "tool_call" | "tool_result" | "message" | "error";
  name: string;
  content: string;
  created_at: string;
}

export interface Payment {
  amount: number;
  signed_off_by: string | null;
  paid_at: string;
}

export interface Claim extends ClaimRow {
  policy_id: string;
  customer_id: string;
  incident_date: string;
  incident_location: string;
  story: string;
  items: Item[];
  documents: ClaimDocument[];
  attempts: number;
  reason: string | null;
  policy_section: string | null;
  steps: Step[];
  payment: Payment | null;
}

export interface Policy {
  policy_id: string;
  plan: string;
  purchased_on: string;
  sold_through: string;
  trip: {
    destination: string;
    departs_on: string;
    returns_on: string;
    trip_cost: number;
  };
  travelers: string[];
  plan_details: { name: string; deductible: number };
  add_on_details: { add_on: string; name: string; effect: string }[];
}

export interface PreviousClaim {
  claim_id: string;
  filed_on: string;
  claim_type: string;
  summary: string;
  outcome: string;
  amount_paid: number;
}

export interface Customer {
  customer_id: string;
  name: string;
  customer_since: string;
  previous_claims: PreviousClaim[];
}

export type TodoStatus = "todo" | "in_progress" | "done" | "left_for_handler";

export interface Todo {
  claim_id: string;
  text: string;
  status: TodoStatus;
}

export interface Run {
  run_id: number;
  cap: number;
  state: "running" | "finished" | "stopped";
  todos: Todo[];
  summary: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface Handler {
  handler_id: string;
  name: string;
  role: string;
  can_approve_over_limit: boolean;
}

async function check(response: Response, path: string): Promise<Response> {
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as {
      detail?: string;
    };
    throw new Error(
      body.detail ?? `${path} returned ${String(response.status)}`,
    );
  }
  return response;
}

export async function getJson<T>(path: string): Promise<T> {
  const response = await check(await fetch(path), path);
  return (await response.json()) as T;
}

/** Like getJson, but null when there is nothing there yet (a 404). */
export async function getJsonOrNull<T>(path: string): Promise<T | null> {
  const response = await fetch(path);
  if (response.status === 404) return null;
  return (await (await check(response, path)).json()) as T;
}

export async function postJson<T>(path: string, body: object): Promise<T> {
  const response = await check(
    await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
    path,
  );
  return (await response.json()) as T;
}
