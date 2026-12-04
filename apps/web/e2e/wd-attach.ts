/** Throwaway (BLD-D046): the made-up answers of four specs, copied here so one spec can open all their screens. */
import { expect, type Page } from "@playwright/test";

export const IDEA = "IDEA-2026-001412";
export const TITLE = "Rejection SMS codes confuse investors";
export const PLUS = "Add files, a folder or a link";
export const LINK_LINE =
  "SharePoint, Teams and 1% Club links are marked internal. Anything else is marked external.";
export const FILE_ID = "ATT-2026-000901";
export const NAME = "branch-call-log.md";
export const WORDS = "The call log for week 47.";
export const KAVYA = {
  id: "6c1f6a0e-1b8e-4d0a-9a51-0d6f3e2a1b04",
  name: "Kavya Menon",
  first_name: "Kavya",
  initials: "KM",
};
export const DESK = { id: "", name: "The review desk", first_name: "The review desk", initials: "" };
export const CONFIG = {
  limit_mb: 25,
  types: ["pdf", "md", "png", "xlsx"],
  help_text: "PDF, Markdown, images or Excel or a whole folder, up to 25 MB each.",
};

/** The file as `POST /api/files` and `GET /api/files/:id` answer for its uploader (A-API.files). */
export function fileItem(state: "checking" | "checked") {
  return {
    id: FILE_ID,
    kind: "file",
    name: NAME,
    type: "text/markdown",
    size: 41,
    state,
    added_by: KAVYA,
    added_at: "2026-11-21T10:10:00+05:30",
    ...(state === "checked" ? { view_url: `/api/files/${FILE_ID}/view` } : {}),
  };
}

/** Kavya's message with her file, as the worker returns it (BLD-F095: View opens through /api/files/:id/view). */
export function sent() {
  return {
    type: "message",
    id: "6c1f6a0e-0000-4000-8000-000000000019",
    from: KAVYA,
    from_label: "You",
    you: true,
    text: WORDS,
    files: [{ ...fileItem("checked"), type: "MD" }],
    at: "2026-11-21T10:12:00+05:30",
    at_label: "Today, 10:12 am",
    mentions: [],
    mentions_you: false,
    removed: false,
  };
}

/** Kavya's own idea as she reads it again after sending: she may attach (BLD-F063). */
export function sharerView(entries: unknown[]) {
  return {
    idea: { id: IDEA, title: TITLE, status: "needs_you", meta: `${IDEA}, needs you` },
    audience: "you_and_desk",
    header: { whose: "Your idea", line: "Your idea, shared Monday 9 November" },
    participants: [
      { person: DESK, label: "The review desk", doing: "Reviewing it", you: false },
      { person: KAVYA, label: "You", doing: "Shared the idea", you: true },
    ],
    entries,
    composer: {
      placeholder: "Message the review desk",
      visibility: "Only you and the review desk see this conversation.",
      can_attach: true,
    },
  };
}

/** The screen's calls, answered here. Returns how many files were posted and the messages posted. The fields of each
 * upload are read in the page as it sends them (`fields`), since a request carrying a file may not hand its body to
 * the route. */
export async function answer(page: Page) {
  const uploads: number[] = [];
  const posted: unknown[] = [];
  await page.addInitScript(() => {
    const w = window as unknown as { __uploads: Record<string, string>[] };
    w.__uploads = [];
    const send = window.fetch.bind(window);
    window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const body = init?.body;
      if (/\/api\/files$/.test(url) && body instanceof FormData) {
        const out: Record<string, string> = {};
        body.forEach((v, k) => {
          out[k] = typeof v === "string" ? v : v.name;
        });
        w.__uploads.push(out);
      }
      return send(input, init);
    };
  });
  // Lane B's card reads its set; refused here, so the plain entry shows (BLD-F065)
  await page.route(`**/api/ideas/${IDEA}/question-set*`, (route) =>
    route.fulfill({ status: 404, json: { error: { code: "not_found", message: "" } } }),
  );
  await page.route("**/api/config/uploads", (route) => route.fulfill({ json: CONFIG }));
  await page.route("**/api/files", (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    uploads.push(1);
    return route.fulfill({ status: 201, json: fileItem("checking") });
  });
  // The check finishes: the screen asks again (C-FILE.row polling) and reads it checked
  await page.route(`**/api/files/${FILE_ID}`, (route) =>
    route.request().method() === "DELETE"
      ? route.fulfill({ status: 204 })
      : route.fulfill({ json: fileItem("checked") }),
  );
  await page.route(`**/api/ideas/${IDEA}/conversation/messages`, (route) => {
    posted.push(route.request().postDataJSON());
    return route.fulfill({ status: 201, json: { entry: sent(), hidden: 0 } });
  });
  await page.route(`**/api/ideas/${IDEA}/conversation`, (route) =>
    route.fulfill({ json: sharerView(posted.length ? [sent()] : []) }),
  );
  return { uploads, posted };
}

export async function openAsSharer(page: Page) {
  await page.goto("/kit/conversation?view=questions");
  await expect(page.getByRole("heading", { level: 1, name: TITLE })).toBeVisible();
}

/** The "+" opens the picker it names (aria-controls); the picker, as Home draws it, without the link line. */
export async function openPicker(page: Page) {
  const plus = page.getByRole("button", { name: PLUS });
  await expect(plus).toHaveAttribute("aria-expanded", "false");
  await plus.click();
  await expect(plus).toHaveAttribute("aria-expanded", "true");
  const id = await plus.getAttribute("aria-controls");
  expect(id, 'the "+" names the picker it opens').toBeTruthy();
  const picker = page.locator(`[id="${id ?? ""}"]`);
  await expect(picker.getByText(/^Drop files or a folder here, or/)).toBeVisible();
  for (const label of ["browse", "Choose a folder", "Add link"]) {
    await expect(picker.getByRole("button", { name: label, exact: true })).toBeVisible();
  }
  await expect(
    picker.getByRole("textbox", { name: "Or paste a link to a page, file or idea" }),
  ).toBeVisible();
  await expect(picker.getByText(LINK_LINE)).toHaveCount(0); // a link goes into the words here, never a row
  return picker;
}

