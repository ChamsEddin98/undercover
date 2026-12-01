import type { LoaderFunctionArgs } from "react-router";
import {
  getJson,
  type Claim,
  type ClaimRow,
  type Customer,
  type Handler,
  type Policy,
} from "./api";

export interface ClaimData {
  claim: Claim;
  policy: Policy;
  customer: Customer;
  handlers: Handler[];
}

export function queueLoader(): Promise<ClaimRow[]> {
  return getJson<ClaimRow[]>("/api/claims");
}

export async function claimLoader({
  params,
}: LoaderFunctionArgs): Promise<ClaimData> {
  const claim = await getJson<Claim>(`/api/claims/${params.claimId ?? ""}`);
  const [policy, customer, handlers] = await Promise.all([
    getJson<Policy>(`/api/policies/${claim.policy_id}`),
    getJson<Customer>(`/api/customers/${claim.customer_id}`),
    getJson<Handler[]>("/api/handlers"),
  ]);
  return { claim, policy, customer, handlers };
}

export async function instructionsLoader(): Promise<string> {
  return (await getJson<{ text: string }>("/api/instructions")).text;
}
