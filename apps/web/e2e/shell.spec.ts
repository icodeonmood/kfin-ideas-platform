/**
 * The signed-in shell (C-SIDEBAR, C-PHONE-TABS; AT-B2-06, AT-B2-07). On desktop the sidebar shows "Share a problem",
 * Home, Wall and Inbox for everyone, plus Review desk for a reviewer and Ones Committee for the committee (S-R4, and the core committee until Monday); the
 * account menu holds the account links for the person's roles, the P shortcut and Sign out. On a phone the tab bar is
 * Home, My ideas, Share, Wall and Inbox for everyone. axe reports no serious or critical issues on the shell pages;
 * every item works by keyboard with a visible focus ring.
 * Needs `make seed` (personas) and the running stack.
 */
import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { Client } from "pg";

import {
  expectNoSeriousAxeIssues,
  navLabels,
  openAccountMenu,
  PERSONAS,
  PHONE_TABS,
  settleMotion,
  signIn,
} from "./helpers";

const BASE = ["Share a problem", "Home", "Find your crew", "Wall", "Inbox"];
const isPhone = (info: TestInfo) => info.project.name === "phone-360";

test.describe("C-SIDEBAR and C-PHONE-TABS: the shell by role (AT-B2-06)", () => {
  const cases: Array<[keyof typeof PERSONAS, string[]]> = [
    ["contributor", BASE],
    ["reviewer", [...BASE, "Review desk"]],
    ["core", [...BASE, "Ones Committee"]], // committee_window until the old roles go on Monday (BLD-B238)
    ["admin", BASE],
  ];
  for (const [persona, expected] of cases) {
    test(`C-SIDEBAR.anatomy: ${persona} sees the items for their roles`, async ({ page }, info) => {
      await signIn(page, PERSONAS[persona]);
      expect(await navLabels(page)).toEqual(isPhone(info) ? PHONE_TABS : expected);
    });
  }

  test("C-SIDEBAR.rules/1: the current page is marked, and Home only on its own path", async ({ page }) => {
    await signIn(page, PERSONAS.contributor);
    await page.goto("/wall");
    const nav = page.getByRole("navigation", { name: "Main" });
    await expect(nav.getByRole("link", { name: "Wall", exact: true })).toHaveAttribute(
      "aria-current",
      "page",
    );
    await expect(nav.getByRole("link", { name: "Home", exact: true })).not.toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  test("S-H6.rules/3: the account menu holds the role's links, the P shortcut and Sign out", async ({
    page,
  }) => {
    await signIn(page, PERSONAS.admin);
    await openAccountMenu(page);
    await expect(page.getByRole("link", { name: "Admin" })).toHaveAttribute("href", "/admin");
    await expect(page.getByRole("link", { name: "Delivery" })).toBeVisible();
    // BLD-D021: The Ember's row is for the people who write it (core_committee, admin); everyone else reads it on the Wall.
    await expect(
      page.locator(".acct-menu").getByRole("link", { name: "The Ember", exact: true }),
    ).toHaveAttribute("href", "/ember");
    const shortcut = page.getByRole("switch", { name: "The P shortcut" });
    await expect(shortcut).toHaveAttribute("aria-checked", "true");
    await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
    await expectNoSeriousAxeIssues(page);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: /^Your account, / })).toBeFocused();
    await expect(page.getByRole("button", { name: "Sign out" })).toHaveCount(0);
  });

  test("C-SIDEBAR.fold: the sidebar folds to icons, names each icon, and remembers", async ({
    page,
  }, info) => {
    test.skip(isPhone(info), "the sidebar is a desktop control");
    await signIn(page, PERSONAS.contributor);
    await page.getByRole("button", { name: "Fold the side bar" }).click();
    const open = page.getByRole("button", { name: "Open the side bar" });
    await expect(open).toHaveAttribute("aria-expanded", "false");
    // Folded, My ideas joins the icons and every item keeps its name for a screen reader.
    await expect(
      page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "My ideas" }),
    ).toBeVisible();
    await expectNoSeriousAxeIssues(page);
    await page.reload();
    await expect(open).toBeVisible();
    await open.click();
    await expect(page.getByRole("button", { name: "Fold the side bar" })).toBeVisible();
  });

  test("F-A11Y.shortcuts: P opens Share a problem, but not while typing", async ({ page }, info) => {
    test.skip(isPhone(info), "the P shortcut is for a keyboard at a desk");
    await signIn(page, PERSONAS.contributor);
    await page.goto("/wall");
    // The shortcut listens once the page has hydrated; press again until it has.
    await expect(async () => {
      await page.keyboard.press("p");
      await page.waitForURL((url) => url.pathname === "/share", { timeout: 1_000 });
    }).toPass({ timeout: 15_000 });
  });

  test("C-PHONE-TABS, F-SPACE.shell: a phone gives the page its full width whatever the saved fold", async ({
    page,
  }, info) => {
    test.skip(!isPhone(info), "the sidebar's width applies on a desk");
    await signIn(page, PERSONAS.contributor);
    await page.goto("/wall");
    const main = page.locator("main#main");
    // "auto" is the first visit (no choice yet); "folded" and "open" are a choice saved on a desk.
    for (const fold of ["auto", "folded", "open"]) {
      await page.evaluate((f) => document.documentElement.setAttribute("data-fold", f), fold);
      await expect
        .poll(async () => (await main.boundingBox())?.x ?? Infinity, {
          message: `main's left edge, fold ${fold}`,
        })
        .toBeLessThanOrEqual(24);
    }
  });

  test("C-PHONE-TABS.dock, BLD-D028: on a draft (S-04B), DEC-166: on a phone the dock is in main's slot, fixed to the screen's foot, and the page keeps room for its measured height", async ({
    page,
  }, info) => {
    test.skip(!isPhone(info), "the dock is fixed to the screen only on a phone");
    await signIn(page, PERSONAS.contributor);
    // DEC-166 (BLD-C283): the first telling (S-04) has no dock; a draft's Tell it (S-04B) keeps it. A draft made
    // through the API with synthetic words, then its page; the dock's Move to Review is a link once it is ready.
    const id = await ownDraft(page);
    await page.goto(`/share/${id}`);
    const dock = page.locator("main#main > .dock-root > .dock");
    await expect(dock).toHaveCount(1);
    await expect(dock.getByRole("link", { name: "Move to Review" })).toBeVisible({ timeout: 30_000 });
    const read = () =>
      page.evaluate(() => {
        const box = document.querySelector("main#main > .dock-root > .dock")!.getBoundingClientRect();
        const html = document.documentElement;
        return {
          bottom: box.bottom,
          height: box.height,
          screen: window.innerHeight,
          dockH: html.style.getPropertyValue("--dock-h"),
          flagged: html.hasAttribute("data-dock"),
          room: parseFloat(getComputedStyle(document.querySelector("main#main")!).paddingBottom),
        };
      });
    // The dock's own measure can follow a late font or layout by a frame: wait until --dock-h names its height
    await expect
      .poll(async () => {
        const now = await read();
        return now.dockH === `${Math.ceil(now.height)}px` && now.flagged;
      })
      .toBe(true);
    const at = await read();
    expect(Math.abs(at.bottom - at.screen), "the dock sits on the screen's foot").toBeLessThanOrEqual(1);
    expect(at.room, "main keeps the dock's height and 24px under the page").toBeGreaterThanOrEqual(
      Math.ceil(at.height) + 23,
    );
    // Still on the screen's foot once the page scrolls: nothing the page draws can hold it
    await page.mouse.wheel(0, 2_000);
    const scrolled = await read();
    expect(Math.abs(scrolled.bottom - scrolled.screen)).toBeLessThanOrEqual(1);
    await expectNoSeriousAxeIssues(page);

    // DEC-166: moving in the app from the draft to the first telling (Save and close, then the Share tab) leaves no
    // dock behind, and no empty room at the page's foot: <html> loses both data-dock and --dock-h.
    await page.getByRole("link", { name: "Save and close" }).click();
    await page.waitForURL((url) => url.pathname === "/" || url.pathname === "/home");
    await page.locator(".ptabs").getByRole("link", { name: "Share a problem" }).click();
    await page.waitForURL((url) => url.pathname === "/share");
    await expect(page.getByRole("textbox", { name: "Describe the problem" })).toBeVisible();
    await expect(page.locator(".dock")).toHaveCount(0);
    const html = await page.evaluate(() => ({
      flagged: document.documentElement.hasAttribute("data-dock"),
      dockH: document.documentElement.style.getPropertyValue("--dock-h"),
    }));
    expect(html).toEqual({ flagged: false, dockH: "" });
  });
});

/** A draft of the person's own, made through the API with synthetic words (as variants-check.spec.ts does). */
async function ownDraft(page: Page): Promise<string> {
  const made = await page.request.post("/api/drafts", {
    data: {
      channel: "web",
      via: "typed",
      text: "Synthetic: visitors wait at reception because no meeting room shows as free on the screen.",
    },
    headers: {
      "Idempotency-Key": `e2e-dock-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
    },
  });
  expect(made.status(), "make the person's draft").toBeLessThan(300);
  return ((await made.json()) as { draft: { id: string } }).draft.id;
}

async function tabTo(page: Page, target: ReturnType<Page["locator"]>) {
  await page.locator("body").press("Tab");
  for (
    let presses = 0;
    presses < 80 && !(await target.evaluate((el) => el === document.activeElement));
    presses++
  ) {
    await page.keyboard.press("Tab");
  }
  await expect(target).toBeFocused();
}

test("every shell item works by keyboard with a visible focus ring (AT-B2-07)", async ({ page }) => {
  test.setTimeout(90_000);
  await signIn(page, PERSONAS.reviewer);
  const items = page.getByRole("navigation", { name: "Main" }).locator(":is(.sb-new, .sb-i, .ptab):visible");
  const hrefs = await items.evaluateAll((els) => els.map((el) => el.getAttribute("href") ?? ""));
  expect(hrefs.length).toBeGreaterThanOrEqual(5);
  for (const href of hrefs) {
    await page.goto("/");
    const target = page
      .getByRole("navigation", { name: "Main" })
      .locator(`:is(.sb-new, .sb-i, .ptab)[href="${href}"]`);
    await tabTo(page, target);
    const ring = await target.evaluate((el) => {
      const s = getComputedStyle(el);
      return { style: s.outlineStyle, width: parseFloat(s.outlineWidth) };
    });
    expect(ring.style).not.toBe("none");
    expect(ring.width).toBeGreaterThanOrEqual(2);
    await page.keyboard.press("Enter");
    await page.waitForURL((url) => url.pathname === href);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    // A task screen on a phone swaps the tab bar for its dock; everywhere else the item is marked current.
    const after = page
      .getByRole("navigation", { name: "Main" })
      .locator(`:is(.sb-new, .sb-i, .ptab)[href="${href}"]:visible`);
    if (await after.count()) await expect(after).toHaveAttribute("aria-current", "page");
  }
});

test.describe("axe on the shell pages (AT-B2-07)", () => {
  const pages: Array<[keyof typeof PERSONAS, string[]]> = [
    ["contributor", ["/", "/share", "/my-ideas", "/wall", "/inbox"]],
    ["reviewer", ["/desk"]], // S-R1; S-R4 has its axe run in review-desk.spec.ts with the committee role
    ["core", ["/desk", "/committee"]],
    ["admin", ["/admin"]],
  ];
  for (const [persona, paths] of pages) {
    test(`${persona}: ${paths.join(" ")}`, async ({ page }) => {
      // Four pages with axe, and the contributor persona's My ideas grows with every dev run: about 20 s alone,
      // over 30 s when the whole suite runs in parallel.
      test.setTimeout(60_000);
      await signIn(page, PERSONAS[persona]);
      for (const path of paths) {
        await page.goto(path);
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await expectNoSeriousAxeIssues(page);
      }
    });
  }

  test("public pages: sign in and Landing (S-01, S-02)", async ({ page }) => {
    for (const path of ["/sign-in", "/"]) {
      await page.goto(path);
      await expectNoSeriousAxeIssues(page);
    }
  });
});

test("first sign-in shows the privacy notice, then the shell (AT-B2-01 in the browser)", async ({ page }) => {
  const id = `SYN-E${Date.now().toString(36).toUpperCase()}`;
  await page.goto("/sign-in");
  await page.getByRole("button", { name: "Use single sign-on" }).click();
  await page.locator('input[name="username"]').fill(id);
  await page.locator('textarea[name="claims"]').fill(
    JSON.stringify({
      employeeId: id,
      email: `${id.toLowerCase()}@kfintech.example`,
      name: "Synthetic Newcomer",
    }),
  );
  await page.locator('input[type="submit"]').click();
  await page.waitForURL(/\/privacy-notice/);
  await expect(
    page.getByRole("heading", { level: 1, name: /How 1% Club uses your information/ }),
  ).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" })).toHaveCount(0);
  await expectNoSeriousAxeIssues(page);
  await page.getByRole("button", { name: /I have read this/ }).click();
  await page.waitForURL((url) => url.pathname === "/home"); // Home is S-03 at /home (BLD-C143)
  expect(await navLabels(page)).toEqual(isPhone(test.info()) ? PHONE_TABS : BASE);
});

// S-R4, A9: the pack's committee persona (manoj in the journeys' seed). `make seed`, all CI loads, has no SYN-10004 at
// all, and the mock IdP sends no email without claims, so a bare sign-in was refused (no_email) and the page sent the
// test to sign in. The claims are the 1pc seed's own for Manoj (club_seed.py), so the same person signs in either
// way: the seed's row, found by employee ID, or one made on this first sign-in. The role is given for the test and
// taken back after it (grants are read on every request). The 1pc seed already gives SYN-10004 `committee` for
// J-COMMITTEE, so only a grant this test inserted is taken back: the insert returns its id, and `finally` deletes that
// one row, never the seed's. Desktop only: on a phone the role items live in the account menu.
test("S-R4, J-COMMITTEE/1: the committee role sees Ones Committee in the sidebar, and its page passes axe (C-SIDEBAR.anatomy)", async ({
  page,
}, info) => {
  test.skip(isPhone(info), "the sidebar is desktop's");
  const DATABASE_URL =
    process.env.E2E_DATABASE_URL || "postgres://ideas:ideas@localhost:5432/ideas?sslmode=disable";
  const run = async (sql: string, params: unknown[]): Promise<Array<{ id: string }>> => {
    const c = new Client({ connectionString: DATABASE_URL });
    await c.connect();
    try {
      return (await c.query<{ id: string }>(sql, params)).rows;
    } finally {
      await c.end();
    }
  };
  await signIn(page, "SYN-10004", {
    employeeId: "SYN-10004",
    email: "manoj.agarwal.1pc@kfintech.example",
    name: "Manoj Agarwal",
  });
  const meRes = await page.request.get("/api/me");
  expect(meRes.ok(), "SYN-10004 is signed in").toBe(true);
  const me = (await meRes.json()) as { email: string };
  const added = await run(
    "INSERT INTO role_grants (user_id, role) SELECT u.id, 'committee' FROM users u WHERE u.email = $1 AND NOT " +
      "EXISTS (SELECT 1 FROM role_grants g WHERE g.user_id = u.id AND g.role = 'committee' AND g.valid_to IS NULL) " +
      "RETURNING id::text AS id",
    [me.email],
  );
  try {
    await page.goto("/committee");
    await expect(page.getByRole("heading", { level: 1, name: "Ones Committee" })).toBeVisible();
    expect(await navLabels(page)).toEqual([...BASE, "Ones Committee"]);
    await expectNoSeriousAxeIssues(page);
  } finally {
    const mine = added[0];
    if (mine) await run("DELETE FROM role_grants WHERE id = $1::bigint", [mine.id]);
  }
});

test("people without the role are sent home from Review and Admin", async ({ page }) => {
  await signIn(page, PERSONAS.contributor);
  for (const path of ["/review", "/admin", "/committee"]) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/home$/);
  }
});

test("an admin can switch a feature off and on with a reason, and it is shown as text", async ({ page }) => {
  await signIn(page, PERSONAS.admin);
  await page.goto("/admin");
  const row = page.getByRole("row", { name: /matching\.show/ });
  await expect(row.getByText("On", { exact: true })).toBeVisible();

  await row.getByRole("button", { name: "Switch off: matching.show" }).click();
  await row.getByRole("button", { name: "Switch off", exact: true }).click();
  await expect(row.getByText(/at least 10 characters/)).toBeVisible(); // reason required, error tied to the field
  await row.getByLabel("Reason for this change").fill("e2e test: kill switch round trip");
  await row.getByRole("button", { name: "Switch off", exact: true }).click();
  await expect(row.getByText("Off", { exact: true })).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "matching.show is now off" })).toBeVisible();

  await row.getByRole("button", { name: "Switch on: matching.show" }).click();
  await row.getByLabel("Reason for this change").fill("e2e test: kill switch round trip done");
  await row.getByRole("button", { name: "Switch on", exact: true }).click();
  await expect(row.getByText("On", { exact: true })).toBeVisible();
});

test("sign out ends the session", async ({ page }) => {
  await signIn(page, PERSONAS.contributor);
  await openAccountMenu(page);
  await page.getByRole("button", { name: "Sign out" }).click();
  // S-01 Landing (BLD-A179). Signed in, "/" is Home, so wait for Landing's own heading, not the address.
  await expect(
    page.getByRole("heading", { level: 1, name: "Every fix starts with someone who noticed." }),
  ).toBeVisible();
  await page.goto("/my-ideas");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fmy-ideas/);
});

test("BLD-D041, C-PHONE-TABS.nav, S-H2: at 360 and 390 the phone bar on Find your crew shows its title and Back in full", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== "phone-360", "the compact bar is a phone's");
  await signIn(page, PERSONAS.contributor);
  // Lane F's 16px phone padding on /crew insets the bar; two fixed 110px sides showed "Find y…" up to about 391px
  for (const size of [
    { width: 360, height: 740 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(size);
    await page.goto("/crew");
    const bar = page.locator(".pnav");
    await expect(bar.locator(".pnav-t")).toHaveText("Find your crew");
    await expect(bar.locator(".pback span")).toHaveText("Home");
    await settleMotion(page);
    const m = await bar.evaluate((el) => {
      const title = el.querySelector<HTMLElement>(".pnav-t")!;
      const back = el.querySelector<HTMLElement>(".pback")!;
      const label = back.querySelector<HTMLElement>("span")!;
      const t = title.getBoundingClientRect();
      const b = el.getBoundingClientRect();
      return {
        title: {
          scroll: title.scrollWidth,
          client: title.clientWidth,
          left: t.left,
          centre: t.left + t.width / 2,
        },
        label: { scroll: label.scrollWidth, client: label.clientWidth },
        backRight: back.getBoundingClientRect().right,
        barCentre: b.left + b.width / 2,
      };
    });
    const at = `at ${size.width}`;
    expect(m.title.scroll, `${at}, the title is not cut`).toBeLessThanOrEqual(m.title.client);
    expect(m.label.scroll, `${at}, Back's label is not cut`).toBeLessThanOrEqual(m.label.client);
    expect(m.title.left - m.backRight, `${at}, Back and the title never touch`).toBeGreaterThanOrEqual(7.5);
    expect(Math.abs(m.title.centre - m.barCentre), `${at}, the title stays centred`).toBeLessThanOrEqual(1);
    await expectNoSeriousAxeIssues(page);
  }
});
