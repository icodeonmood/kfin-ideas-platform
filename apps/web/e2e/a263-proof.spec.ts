import { expect, test } from "@playwright/test";

// THROWAWAY (BLD-A263), never merged: the first try fails, the retry passes. The heading names the try, so the trace in
// the artifact shows which try it is.
test("BLD-A263 proof: the first try fails and the retry passes", async ({ page }, info) => {
  await page.goto("/");
  await page.setContent(`<h1>BLD-A263 proof, try ${info.retry}</h1>`);
  await expect(page.getByRole("heading")).toHaveText("BLD-A263 proof, try 1");
});
