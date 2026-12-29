import { expect, test, type APIRequestContext } from "@playwright/test";

import { take } from "./lease";

function todo(claimId: string, status: string) {
  return { claim_id: claimId, text: `Decide ${claimId}`, status };
}

async function step(
  request: APIRequestContext,
  claimId: string,
  lease: Record<string, string>,
  data: { kind: string; name: string; content: string },
) {
  const response = await request.post(`/api/claims/${claimId}/steps`, {
    headers: lease,
    data,
  });
  expect(response.ok()).toBe(true);
}

test("the run's to-do list fills in and is ticked off live", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await expect(page.getByRole("status")).toHaveText("Live");

  const started = await request.post("/api/runs", { data: { cap: 2 } });
  const { run_id: runId } = (await started.json()) as { run_id: number };
  await expect(page.getByText("The agent is planning its work.")).toBeVisible();

  const todos = `/api/runs/${String(runId)}/todos`;
  await request.put(todos, {
    data: {
      items: [todo("CLM-1020", "in_progress"), todo("CLM-1021", "todo")],
    },
  });
  const list = page.getByRole("list", { name: "To-do list" });
  await expect(list.getByRole("listitem")).toHaveCount(2);
  await expect(page.getByLabel("Run progress", { exact: true })).toHaveText(
    "0 of 2 done",
  );

  await request.put(todos, {
    data: { items: [todo("CLM-1020", "done"), todo("CLM-1021", "done")] },
  });
  await expect(page.getByLabel("Run progress", { exact: true })).toHaveText(
    "2 of 2 done",
  );

  await request.post(`/api/runs/${String(runId)}/finish`, {
    data: { summary: "2 declined, $0.00 paid." },
  });
  await expect(page.getByLabel("Run summary")).toHaveText(
    "2 declined, $0.00 paid.",
  );
  await expect(page.getByText("Finished")).toBeVisible();
});

test("a claim shows the sections the agent read", async ({ page, request }) => {
  const lease = await take(request, "CLM-1012");
  const section = await request.get("/api/documents/manual/sections/7");
  await step(request, "CLM-1012", lease, {
    kind: "tool_result",
    name: "read_section",
    content: await section.text(),
  });
  await page.goto("/claims/CLM-1012");
  await expect(
    page.getByRole("list", { name: "Sections read" }).getByRole("listitem"),
  ).toHaveText(["Claims manual, 7. Interpretation notes"]);
});

test("a claim that fails twice is left for a handler", async ({
  page,
  request,
}) => {
  await page.goto("/claims/CLM-1014");
  await expect(page.getByRole("status")).toHaveText("Live");
  for (const error of ["The model timed out.", "The provider failed."]) {
    const lease = await take(request, "CLM-1014");
    const released = await request.post("/api/claims/CLM-1014/release", {
      headers: lease,
      data: { error },
    });
    expect(released.ok()).toBe(true);
  }
  await expect(
    page.getByText("Left for a handler", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("The provider failed.")).toBeVisible();

  await page.getByRole("link", { name: "Queue", exact: true }).click();
  const row = page.getByRole("row", { name: /CLM-1014/ });
  await expect(row.getByText("Left for a handler")).toBeVisible();
  await expect(page.getByLabel("Left for a handler count")).toHaveText("1");
});
