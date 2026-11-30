// @vitest-environment jsdom
/**
 * C-FILE.uploader, BLD-D031: lane D's one picker for the prompt box (lane C's box-files, `cpick`) and the conversation
 * box (lane F's ConvoPicker, `cv-pick`). The four controls in order with both file inputs `hidden` (S-08's focus carry,
 * BLD-F098), the focus on opening (or not), Escape, links taken at once or answered, a controlled link field, a dropped
 * folder read through its entries or the note to use "Choose a folder", and the look in the shared sheet only.
 * BLD-D040: the walk leaves out the system's own entries (".git/", ".DS_Store"), and the link field and its setter
 * come as a pair. Synthetic file names only.
 */
import { act, createElement as h } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  FilePicker,
  NO_LINK,
  PICKER_COPY,
  type LinkDraft,
  type LinksAnswer,
} from "@/components/ui/file-picker";

import { cssRules } from "./helpers/css-rules";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** S-08's list of controls (conversation.tsx `CONTROLS`), which its focus carry counts by index. */
const CONTROLS = "button:not([disabled]), input:not([hidden]):not([disabled])";

let host: HTMLElement;
let root: Root;
beforeEach(() => {
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

type Props = Parameters<typeof FilePicker>[0];
// The link field and its setter come as a pair (BLD-D040); a case passes both or neither
const base = (more: Partial<Props> = {}): Props =>
  ({
    id: "pick-1",
    className: "cpick",
    help: "PDF or images, up to 15 MB each.",
    onFiles: vi.fn(),
    onLinks: vi.fn(),
    onClose: vi.fn(),
    ...more,
  }) as Props;
const show = (p: Props) => act(() => root.render(h(FilePicker, p)));
const pick = () => host.querySelector<HTMLElement>(".fpick")!;
const field = () => host.querySelector<HTMLInputElement>("input[type=url]")!;
const named = (name: string) => [...host.querySelectorAll("button")].find((b) => b.textContent === name)!;
const flush = () => act(async () => await Promise.resolve());
function type(value: string) {
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  act(() => {
    set.call(field(), value);
    field().dispatchEvent(new Event("input", { bubbles: true }));
  });
}

describe("C-FILE.uploader, BLD-D031: one picker, as both boxes drew it", () => {
  it("the root keeps the screen's id and class; the controls are Choose a folder, browse, the link field and Add link, in that order, with both file inputs hidden", () => {
    show(base({ className: "cv-pick" }));
    expect(pick().id).toBe("pick-1");
    expect(pick().className).toBe("fpick cv-pick");
    const controls = [...pick().querySelectorAll<HTMLElement>(CONTROLS)].map(
      (c) => c.getAttribute("aria-label") ?? c.getAttribute("placeholder") ?? c.textContent,
    );
    expect(controls).toEqual([
      PICKER_COPY.folder,
      PICKER_COPY.browse,
      PICKER_COPY.linkInput,
      PICKER_COPY.addLink,
    ]);
    const inputs = [...pick().querySelectorAll<HTMLInputElement>("input[type=file]")];
    expect(inputs.map((i) => i.hidden)).toEqual([true, true]);
    expect(inputs.filter((i) => i.hasAttribute("webkitdirectory"))).toHaveLength(1);
    expect(pick().querySelector("input[type=file]:not([webkitdirectory])")).not.toBeNull();
    expect(pick().textContent).toContain(`PDF or images, up to 15 MB each. ${PICKER_COPY.folderLine}`);
  });

  it("WCAG 2.4.3: it opens with the focus on Choose a folder (Home); with autoFocus off the screen keeps it (S-08)", () => {
    show(base());
    expect(document.activeElement).toBe(host.querySelector(".fpick-folder"));
    act(() => root.render(null));
    (document.activeElement as HTMLElement | null)?.blur();
    show(base({ autoFocus: false }));
    expect(document.activeElement).not.toBe(host.querySelector(".fpick-folder"));
  });

  it("Escape anywhere inside closes it, and goes no further", () => {
    const p = base();
    show(p);
    const ev = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    const outer = vi.fn();
    document.addEventListener("keydown", outer);
    act(() => field().dispatchEvent(ev));
    document.removeEventListener("keydown", outer);
    expect(p.onClose).toHaveBeenCalledOnce();
    expect(ev.defaultPrevented).toBe(true);
    expect(outer).not.toHaveBeenCalled();
  });

  it("not a link: the board's line under the field, marked and described; a link taken at once clears the field", () => {
    const p = base({ linkHelp: PICKER_COPY.linkLine });
    show(p);
    type("not a link");
    act(() => named(PICKER_COPY.addLink).click());
    expect(p.onLinks).not.toHaveBeenCalled();
    expect(field().getAttribute("aria-invalid")).toBe("true");
    const said = (field().getAttribute("aria-describedby") ?? "").split(" ");
    expect(said).toHaveLength(2);
    expect(host.querySelector(`[id="${said[0]}"]`)!.textContent).toContain("doesn");
    expect(host.querySelector(`[id="${said[1]}"]`)!.textContent).toBe(PICKER_COPY.linkLine);
    type("intranet.kfintech.com/branch-notes");
    expect(field().hasAttribute("aria-invalid")).toBe(false);
    act(() => named(PICKER_COPY.addLink).click());
    expect(p.onLinks).toHaveBeenCalledWith(
      ["https://intranet.kfintech.com/branch-notes"],
      "intranet.kfintech.com/branch-notes",
    );
    expect(field().value).toBe("");
  });

  it("links answered later (Home): Add link is busy meanwhile; those left stay in the field, with the failed line", async () => {
    let answer: (v: LinksAnswer) => void = () => undefined;
    const p = base({ onLinks: vi.fn(() => new Promise<LinksAnswer>((ok) => (answer = ok))) });
    show(p);
    type("intranet.kfintech.com/a, intranet.kfintech.com/b");
    act(() => named(PICKER_COPY.addLink).click());
    expect(named(PICKER_COPY.addLink).getAttribute("aria-busy")).toBe("true");
    await act(async () => answer({ left: ["https://intranet.kfintech.com/b"], problem: "failed" }));
    expect(named(PICKER_COPY.addLink).hasAttribute("aria-busy")).toBe(false);
    expect(field().value).toBe("intranet.kfintech.com/b");
    expect(pick().querySelectorAll(".fmsg")).toHaveLength(1);
  });

  it("BLD-F102: a field the screen keeps shows its words and hands every change back", () => {
    const changes: LinkDraft[] = [];
    show(base({ link: { text: "teams.microsoft.com/x", bad: false }, onLinkDraft: (d) => changes.push(d) }));
    expect(field().value).toBe("teams.microsoft.com/x");
    type("teams.microsoft.com/xy");
    expect(changes.at(-1)).toEqual({ text: "teams.microsoft.com/xy", bad: false });
    act(() => named(PICKER_COPY.addLink).click());
    expect(changes.at(-1)).toEqual(NO_LINK);
  });

  it("BLD-D040, C-FILE.picker: the link field and its setter come as a pair; a field without its setter does not compile", () => {
    const need = { id: "pick-1", help: null, onFiles: vi.fn(), onLinks: vi.fn(), onClose: vi.fn() };
    // Both (S-08's ConvoPicker) and neither (the share box) compile; tsc fails the line below if `link` alone did
    expect(h(FilePicker, { ...need, link: NO_LINK, onLinkDraft: vi.fn() })).toBeTruthy();
    expect(h(FilePicker, need)).toBeTruthy();
    // @ts-expect-error: a field passed without its setter could never change
    expect(h(FilePicker, { ...need, link: NO_LINK })).toBeTruthy();
    // @ts-expect-error: a setter without the field it sets
    expect(h(FilePicker, { ...need, onLinkDraft: vi.fn() })).toBeTruthy();
  });
});

describe("C-FILE.uploader/2, BLD-C224, BLD-D031: a dropped folder", () => {
  type Entry = Record<string, unknown>;
  const pdf = (name: string) => new File(["%PDF"], name, { type: "application/pdf" });
  const fileEntry = (f: File): Entry => ({
    name: f.name,
    isFile: true,
    isDirectory: false,
    file: (ok: (f: File) => void) => ok(f),
  });
  const dirEntry = (children: Entry[], name = "notes"): Entry => ({
    name,
    isFile: false,
    isDirectory: true,
    createReader: () => {
      let read = false;
      return {
        readEntries: (ok: (es: Entry[]) => void) => {
          ok(read ? [] : children);
          read = true;
        },
      };
    },
  });
  const drop = async (items: unknown[]) => {
    await act(async () => {
      const ev = new Event("drop", { bubbles: true, cancelable: true });
      Object.defineProperty(ev, "dataTransfer", { value: { items, files: [] } });
      pick().dispatchEvent(ev);
    });
    for (let i = 0; i < 4; i++) await flush();
  };

  it("every file in it, nested folders too, goes to the screen's onFiles (which leaves out dot files)", async () => {
    const p = base({ className: "cv-pick", autoFocus: false });
    show(p);
    const folder = dirEntry([
      fileEntry(pdf("Week 47 call log.pdf")),
      dirEntry([fileEntry(pdf("Week 48 call log.pdf"))]),
    ]);
    await drop([
      { kind: "file", getAsFile: () => new File([], "Branch notes"), webkitGetAsEntry: () => folder },
    ]);
    expect(p.onFiles).toHaveBeenCalledOnce();
    expect((p.onFiles as ReturnType<typeof vi.fn>).mock.calls[0]![0].map((f: File) => f.name)).toEqual([
      "Week 47 call log.pdf",
      "Week 48 call log.pdf",
    ]);
  });

  it("with no directory entries a folder is an empty file with no type: never handed on; the picker says to use Choose a folder (its own line on S-08, the screen's on Home)", async () => {
    const p = base({ className: "cv-pick", autoFocus: false });
    show(p);
    await drop([
      { kind: "file", getAsFile: () => new File([], "Branch notes") },
      { kind: "file", getAsFile: () => pdf("Week 47 call log.pdf") },
    ]);
    expect((p.onFiles as ReturnType<typeof vi.fn>).mock.calls[0]![0].map((f: File) => f.name)).toEqual([
      "Week 47 call log.pdf",
    ]);
    expect(pick().textContent).toContain(PICKER_COPY.useFolder);
    const onNote = vi.fn();
    show(base({ note: null, onNote }));
    await drop([{ kind: "file", getAsFile: () => new File([], "Branch notes") }]);
    expect(onNote.mock.calls.map((c) => c[0])).toEqual([null, PICKER_COPY.useFolder]);
  });

  it('BLD-D040, C-FILE.uploader: the walk leaves out every file whose name or any folder on its path starts with ".": of .git/config, .DS_Store, notes/.hidden.md and notes/branch-calls.md only branch-calls.md is handed on', async () => {
    const p = base({ className: "cv-pick", autoFocus: false });
    show(p);
    // A dropped File carries no path: ".git/config" would reach the screen as a plain "config"
    const folder = dirEntry(
      [
        dirEntry([fileEntry(pdf("config"))], ".git"),
        fileEntry(pdf(".DS_Store")),
        dirEntry([fileEntry(pdf(".hidden.md")), fileEntry(pdf("branch-calls.md"))], "notes"),
      ],
      "Branch notes",
    );
    await drop([
      { kind: "file", getAsFile: () => new File([], "Branch notes"), webkitGetAsEntry: () => folder },
    ]);
    expect(p.onFiles).toHaveBeenCalledOnce();
    expect((p.onFiles as ReturnType<typeof vi.fn>).mock.calls[0]![0].map((f: File) => f.name)).toEqual([
      "branch-calls.md",
    ]);
    expect(pick().textContent).not.toContain(PICKER_COPY.onlyDotFiles);
  });

  it("BLD-D040, C-FILE.uploader: a dropped folder that holds only the system's files adds nothing and says so in the share box's words (a hidden folder itself too)", async () => {
    const onNote = vi.fn();
    const p = base({ note: null, onNote });
    show(p);
    const folder = dirEntry(
      [dirEntry([fileEntry(pdf("config"))], ".git"), fileEntry(pdf(".DS_Store"))],
      "Branch notes",
    );
    await drop([
      { kind: "file", getAsFile: () => new File([], "Branch notes"), webkitGetAsEntry: () => folder },
    ]);
    const hidden = dirEntry([fileEntry(pdf("settings.json"))], ".vscode");
    await drop([{ kind: "file", getAsFile: () => new File([], ".vscode"), webkitGetAsEntry: () => hidden }]);
    expect(p.onFiles).not.toHaveBeenCalled();
    expect(PICKER_COPY.onlyDotFiles).toBe(
      "Nothing was added. Files and folders whose names start with a dot are left out.",
    );
    expect(onNote.mock.calls.map((c) => c[0])).toEqual([
      null,
      PICKER_COPY.onlyDotFiles,
      null,
      PICKER_COPY.onlyDotFiles,
    ]);
  });
});

describe("C-FILE.uploader, BLD-D031: the look is the shared sheet's; each screen sets only its place", () => {
  const shared = cssRules("app/components.css");
  const decl = (selector: string, prop: string) =>
    shared.find((r) => r.at === "" && r.selectors.includes(selector) && r.decls.has(prop))?.decls.get(prop);

  it("the picker, the folder button over the drop area, and the link field with its icon, as both boxes drew them", () => {
    expect(decl(".fpick", "padding")).toBe("12px");
    expect(decl(".fpick", "box-shadow")).toBe("inset 0 0 0 1px var(--rule2)");
    expect(decl(".fpick-drop .fdrop", "padding-top")).toBe("64px");
    expect(decl(".fpick-folder", "width")).toBe("44px");
    expect(decl(".fpick-folder", "height")).toBe("44px");
    expect(decl(".fpick-folder:focus-visible", "outline")).toBe("2px solid var(--blue)");
    expect(decl(".fpick-link .fld", "padding-left")).toBe("38px");
    expect(decl(".fpick-h", "font-size")).toBe("12.5px");
  });

  it("BLD-D036, C-FILE.picker: below 300px the link field and Add link stack: the field takes the row, Add link goes under it full width and 44px tall, and the icon stays on the field's row", () => {
    // The picker's own width decides: its content box under 276px is a picker under 300px with its 12px padding
    expect(decl(".fpick", "container")).toBe("fpick / inline-size");
    const narrow = "@container fpick (max-width: 275px)";
    const at = (selector: string, prop: string) =>
      shared
        .find((r) => r.at === narrow && r.selectors.includes(selector) && r.decls.has(prop))
        ?.decls.get(prop);
    expect(275 + 2 * Number.parseFloat(decl(".fpick", "padding") ?? "")).toBe(299);
    // Home's phone box is 265px at 360 and 225px at 320 (CI); the picker inside its 12px margins, 241px and 201px, gave
    // the field 119px and 79px beside Add link. Both are under 300px, so the field takes the row: 217px and 177px
    for (const picker of [265 - 24, 225 - 24]) expect(picker - 24).toBeLessThanOrEqual(275);
    expect(at(".fpick-link", "display")).toBe("grid");
    expect(at(".fpick-link", "grid-template-columns")).toBe("minmax(0, 1fr)");
    expect(at(".fpick-link .fld", "grid-area")).toBe("1 / 1");
    expect(at(".fpick-link > .btn", "grid-area")).toBe("2 / 1");
    expect(at(".fpick-link > .btn", "width")).toBe("100%");
    // The icon in the field's own cell, centred on it, painted over it, where the field's 38px left padding leaves room
    expect(at(".fpick-li", "grid-area")).toBe("1 / 1");
    expect(at(".fpick-li", "position")).toBe("static");
    expect(at(".fpick-li", "align-self")).toBe("center");
    expect(at(".fpick-li", "z-index")).toBe("1");
    expect(at(".fpick-li", "margin-left")).toBe("14px");
    expect(at(".fpick-li", "transform")).toBe("none");
    // Add link is the small button, 44px tall (F-SPACE.targets: --ctl-sm)
    show(base());
    expect(named(PICKER_COPY.addLink).classList.contains("btn-sm")).toBe(true);
    expect(host.querySelector(".fpick-link > .btn")).toBe(named(PICKER_COPY.addLink));
    const sm = cssRules("app/offer.css").find((r) => r.at === "" && r.selectors.includes(".btn-sm"));
    expect(sm?.decls.get("min-height")).toBe("var(--ctl-sm)");
    const root = cssRules("app/foundation.css").find((r) => r.at === "" && r.decls.has("--ctl-sm"));
    expect(root?.decls.get("--ctl-sm")).toBe("44px");
  });

  it("compose.css and conversation.css keep the picker's place only", () => {
    const compose = cssRules("app/share/compose.css");
    const convo = cssRules("components/convo/conversation.css");
    const all = [...compose, ...convo].flatMap((r) => r.selectors);
    expect(all.filter((s) => /\.(cpick|cv-pick)-/.test(s))).toEqual([]);
    const own = (rules: typeof compose, sel: string) =>
      rules.filter((r) => r.selectors.includes(sel)).flatMap((r) => [...r.decls.keys()]);
    expect(own(compose, ".cz .cpick")).toEqual(["margin"]);
    expect(new Set(own(convo, ".cv-pick"))).toEqual(new Set(["grid-area", "margin"]));
  });
});
