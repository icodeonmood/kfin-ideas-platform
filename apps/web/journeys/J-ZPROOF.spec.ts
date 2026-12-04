import { expect, test } from "@playwright/test";

// THROWAWAY (BLD-A263), never merged: fails once (the journeys have no retries), to see whether journeys-report already
// holds the failed step's trace.
test("J-ZPROOF/1 S-01 · fails on purpose", async ({ page }) => {
  await page.goto("/");
  await page.setContent("<h1>BLD-A263 journeys proof</h1>");
  await expect(page.getByRole("heading")).toHaveText("never this");
});
