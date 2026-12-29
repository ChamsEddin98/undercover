import { expect, type APIRequestContext } from "@playwright/test";

/** Take a waiting claim, and return the header with its lease token. */
export async function take(
  request: APIRequestContext,
  claimId: string,
): Promise<Record<string, string>> {
  const started = await request.post(`/api/claims/${claimId}/start`);
  expect(started.ok()).toBe(true);
  const { lease_token: token } = (await started.json()) as {
    lease_token: number;
  };
  return { "Lease-Token": String(token) };
}
