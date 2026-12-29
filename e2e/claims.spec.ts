import { expect, test, type APIRequestContext } from "@playwright/test";

import { take } from "./lease";

async function decide(
  request: APIRequestContext,
  claimId: string,
  decision: string,
  payout: number,
) {
  const lease = await take(request, claimId);
  const response = await request.post(`/api/claims/${claimId}/decision`, {
    headers: lease,
    data: {
      decision,
      payout,
      reason: "Decided in an end-to-end test.",
      policy_section: "10. How we work out your payment",
    },
  });
  expect(response.ok()).toBe(true);
  return lease;
}

test("the queue lists the claims and opens one", async ({ page }) => {
  await page.goto("/");
  const table = page.getByRole("table", { name: "Claims" });
  await expect(table.getByRole("row")).toHaveCount(26);
  await table.getByRole("link", { name: "CLM-1001" }).click();
  await expect(page).toHaveURL(/\/claims\/CLM-1001$/);
  await expect(page.getByText(/My flight home from Rome/)).toBeVisible();
  await expect(page.getByRole("status")).toHaveText("Live");
});

test("steps and decisions appear live, without a reload", async ({
  page,
  request,
}) => {
  await page.goto("/claims/CLM-1004");
  await expect(page.getByRole("status")).toHaveText("Live");
  await expect(page.getByText("No steps yet.")).toBeVisible();

  const lease = await take(request, "CLM-1004");
  await request.post("/api/claims/CLM-1004/steps", {
    headers: lease,
    data: { kind: "message", name: "agent", content: "Reading the wording." },
  });
  await expect(page.getByText("Reading the wording.")).toBeVisible();

  await request.post("/api/claims/CLM-1004/decision", {
    headers: lease,
    data: {
      decision: "decline",
      payout: 0,
      reason: "The bag arrived within the waiting period.",
      policy_section: "4. Baggage Delay",
    },
  });
  await expect(
    page.getByText("The bag arrived within the waiting period."),
  ).toBeVisible();

  await page.getByRole("link", { name: "Queue", exact: true }).click();
  const row = page.getByRole("row", { name: /CLM-1005/ });
  await expect(row.getByText("Waiting")).toBeVisible();
  await decide(request, "CLM-1005", "refer", 0);
  await expect(row.getByText("Decided")).toBeVisible();
  await expect(row.getByText("Referred")).toBeVisible();
});

test("a payout over $1,000 waits for a handler's sign-off", async ({
  page,
  request,
}) => {
  const lease = await decide(request, "CLM-1003", "approve", 1500);
  const refused = await request.post("/api/claims/CLM-1003/payment", {
    headers: lease,
    data: { amount: 1500 },
  });
  expect(refused.status()).toBe(403);

  await page.goto("/claims/CLM-1003");
  await expect(page.getByText("Waiting for sign-off")).toBeVisible();
  await page.getByRole("button", { name: "Sign off and pay" }).click();
  await expect(page.getByText(/signed off by Dana Whitfield/)).toBeVisible();
  await expect(page.getByText("Decided", { exact: true })).toBeVisible();
});

test("the instructions are read only", async ({ page }) => {
  await page.goto("/instructions");
  await expect(page.getByLabel("Running the queue")).toContainText(
    "You work UnderCover Travel Insurance's queue",
  );
  await expect(page.getByLabel("Working a claim")).toContainText(
    "You decide one travel insurance claim",
  );
  await expect(page.getByRole("textbox")).toHaveCount(0);
});
