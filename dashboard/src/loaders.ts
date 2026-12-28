import type { ActionFunctionArgs, LoaderFunctionArgs } from "react-router";
import {
  getJson,
  getJsonOrNull,
  postJson,
  type Claim,
  type ClaimRow,
  type Customer,
  type Handler,
  type Policy,
  type Run,
} from "./api";
import { now } from "./live";

export interface ClaimData {
  loadedAt: number;
  claim: Claim;
  policy: Policy;
  customer: Customer;
  handlers: Handler[];
}

export interface QueueData {
  loadedAt: number;
  claims: ClaimRow[];
  run: Run | null;
}

export async function queueLoader(): Promise<QueueData> {
  const loadedAt = now();
  const [claims, run] = await Promise.all([
    getJson<ClaimRow[]>("/api/claims"),
    getJsonOrNull<Run>("/api/runs/current"),
  ]);
  return { loadedAt, claims, run };
}

export async function claimLoader({
  params,
}: LoaderFunctionArgs): Promise<ClaimData> {
  const loadedAt = now();
  const claim = await getJson<Claim>(`/api/claims/${params.claimId ?? ""}`);
  const [policy, customer, handlers] = await Promise.all([
    getJson<Policy>(`/api/policies/${claim.policy_id}`),
    getJson<Customer>(`/api/customers/${claim.customer_id}`),
    getJson<Handler[]>("/api/handlers"),
  ]);
  return { loadedAt, claim, policy, customer, handlers };
}

export interface Instructions {
  queue: string;
  claim: string;
}

export async function instructionsLoader(): Promise<Instructions> {
  return getJson<Instructions>("/api/instructions");
}

export async function signOffAction({
  params,
  request,
}: ActionFunctionArgs): Promise<{ error: string } | undefined> {
  const form = await request.formData();
  try {
    await postJson(`/api/claims/${params.claimId ?? ""}/sign-off`, {
      handler_id: form.get("handler_id"),
    });
  } catch (error) {
    return { error: (error as Error).message };
  }
  return undefined;
}
