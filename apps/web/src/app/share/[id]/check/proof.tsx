"use client";

/**
 * Part 4, "Anything that shows it?": lane D's C-FILE rows and drop area (components/ui/file.tsx), wired to A-API.files.
 * "Attach files" opens the drop area, whose "browse" opens the file picker (C-FILE.uploader/5); a file can also be
 * dropped or pasted. The link field takes one link or several with commas; links are kept as typed and never
 * fetched (BLD-E001), so a link row says only whether it is internal or external. Each file is checked for personal
 * details before anyone but the sharer can open it (L-HIDE.files); one failed file never blocks the others
 * (C-FILE.uploader/4). The help line is the configured one when GET /config carries uploads (BLD-E007).
 */
import {
  useId,
  useRef,
  useState,
  type ClipboardEvent,
  type Dispatch,
  type DragEvent,
  type SetStateAction,
} from "react";

import { Button } from "@/components/ui/button";
import { FieldMsg } from "@/components/ui/field";
import { DropArea, FileList, FileRow } from "@/components/ui/file";
import { useKeepCursor } from "@/lib/keep-cursor";

import { CHECK_COPY, PARTS } from "./copy";
import { rowView, splitLinks, type ProofItem } from "./model";

const C = CHECK_COPY.proof;

/** What adding links did: the ones that did not go in (kept in the box), and why. */
export interface LinkResult {
  left: string[];
  problem: "not_a_link" | "failed" | null;
}

/** The link box: what stands in it, whether that is on its way, and why it did not go in. Check it keeps it above its
 * phone and desk layouts, so a width change loses nothing typed (BLD-D047). */
export type LinkBox = { text: string; adding: boolean; problem: LinkResult["problem"] };
export const NO_LINK: LinkBox = { text: "", adding: false, problem: null };

export function ProofBody({
  items,
  limitMb,
  help,
  accept,
  onFiles,
  onLinks,
  onRetry,
  onHide,
  onRemove,
  showHelps,
  edit,
  canHide,
  link: kept,
}: {
  items: ProofItem[];
  limitMb: number;
  help: string;
  accept?: string;
  onFiles(files: File[]): void;
  /** Adds the links one by one and says which did not go in, and why. */
  onLinks(links: string[]): Promise<LinkResult>;
  onRetry(key: string): void;
  onHide(key: string): void;
  onRemove(key: string): void;
  showHelps: boolean;
  /**
   * The edit page's look (S-06B; Edit.md, PhoneEdit.md): the drop area always open above the link field, or on a
   * phone one button that opens the file picker, and the link field in the edit boards' words. Check it leaves it
   * out and keeps "Attach files".
   */
  edit?: {
    /** "Link to a report, dashboard or ticket" (read out, not shown: the field says it). */
    links: string;
    /** "Or paste a link to a report, dashboard or ticket"; on a phone "Or paste a link". */
    linkInput: string;
    /** "Add link"; on a phone "Add". */
    addLink: string;
    /** Phone: "Add a photo or file" with its line, in place of the drop area. */
    pick?: { label: string; line: string };
  };
  /** "Hide it for me" is offered only while `files.blackout` is on (DEC-107, BLD-C064); it starts off. */
  canHide: boolean;
  /** The link box, kept by the screen; without it it is kept here. */
  link?: [LinkBox, Dispatch<SetStateAction<LinkBox>>];
}) {
  const [open, setOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const own = useState<LinkBox>(NO_LINK);
  const [{ text, adding, problem }, setLink] = kept ?? own;
  const bad = problem === "not_a_link";
  const failed = problem === "failed";
  const input = useRef<HTMLInputElement>(null);
  const linkBox = useRef<HTMLInputElement>(null);
  useKeepCursor(linkBox, "link");
  const ids = useId();

  const addLinks = async () => {
    if (adding) return;
    const { links, typed, bad: wrong } = splitLinks(text);
    if (wrong) {
      setLink((l) => ({ ...l, problem: "not_a_link" }));
      return;
    }
    setLink((l) => ({ ...l, adding: true, problem: null }));
    const r = await onLinks(links);
    // What went in leaves the box; what did not stays, as typed, to try again.
    const stays = typed.filter((_, i) => r.left.includes(links[i]!)).join(", ");
    setLink({ text: stays, adding: false, problem: r.problem });
  };

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    const files = Array.from(e.dataTransfer?.files ?? []);
    if (files.length) onFiles(files);
  };

  const onPaste = (e: ClipboardEvent<HTMLInputElement>) => {
    const files = Array.from(e.clipboardData?.files ?? []);
    if (files.length) {
      e.preventDefault();
      onFiles(files);
    }
  };

  const browse = (
    <button type="button" className="tb blue" onClick={() => input.current?.click()}>
      {C.browse}
    </button>
  );
  // The edit page: a phone gets one button that opens the picker; a desk the drop area, always open.
  const picker = edit?.pick ? (
    <button type="button" className="ck-pick tile" onClick={() => input.current?.click()}>
      <span className="ck-pick-t">{edit.pick.label}</span>{" "}
      <span className="ck-pick-l meta">{edit.pick.line}</span>
    </button>
  ) : (
    <DropArea title={C.dropTitle} help={help} dragging={dragging} browse={browse} />
  );

  return (
    <div
      className={edit ? "ck-proof ck-proof-edit" : "ck-proof"}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
    >
      {edit ? picker : null}
      {edit ? (
        <span className="vh" id={`${ids}-l`}>
          {edit.links}
        </span>
      ) : (
        <p className="lbl" id={`${ids}-l`}>
          {C.links}
        </p>
      )}
      <span className="vh" id={`${ids}-p`}>
        {edit ? edit.linkInput : C.linkInput}
      </span>
      <div className="ck-linkrow">
        <input
          ref={linkBox}
          className="fld"
          type={edit ? "url" : "text"}
          inputMode="url"
          autoComplete="off"
          placeholder={edit ? edit.linkInput : C.linkInput}
          aria-labelledby={edit ? `${ids}-p` : `${ids}-l ${ids}-p`}
          aria-describedby={bad ? `${ids}-m` : edit ? `${ids}-l` : undefined}
          aria-invalid={bad ? true : undefined}
          value={text}
          onChange={(e) => {
            const typed = e.target.value;
            setLink((l) => ({ ...l, text: typed, problem: l.problem === "not_a_link" ? null : l.problem }));
          }}
          onPaste={onPaste}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void addLinks();
            }
          }}
        />
        {edit ? null : (
          <Button
            variant="line"
            size="sm"
            aria-expanded={open}
            aria-haspopup="dialog"
            aria-controls={open ? `${ids}-drop` : undefined}
            onClick={() => setOpen((v) => !v)}
          >
            {C.attach}
          </Button>
        )}
        <Button variant="line" size="sm" busy={adding} onClick={() => void addLinks()}>
          {edit ? edit.addLink : C.addLink}
        </Button>
      </div>
      {bad ? <FieldMsg id={`${ids}-m`}>{C.notALink}</FieldMsg> : null}
      {failed ? <FieldMsg>{CHECK_COPY.failed}</FieldMsg> : null}
      <input
        ref={input}
        type="file"
        multiple
        hidden
        accept={accept}
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []);
          e.target.value = "";
          if (files.length) onFiles(files);
        }}
      />
      {!edit && (open || dragging) ? (
        <div id={`${ids}-drop`}>
          <DropArea title={C.dropTitle} help={help} dragging={dragging} browse={browse} />
        </div>
      ) : null}
      {items.length ? (
        <FileList label={PARTS[3].label}>
          {items.map((p) => {
            const v = rowView(p, limitMb);
            return (
              <FileRow
                key={p.key}
                name={p.item?.name ?? p.name}
                kind={v.kind}
                size={v.size}
                status={v.status}
                statusText={v.statusText}
                message={v.message}
                waiting={v.waiting}
              >
                {v.actions.includes("view") && p.item?.view_url ? (
                  <a
                    className="tb blue"
                    href={p.item.view_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label={C.viewOf(p.item.name)}
                  >
                    {C.view}
                  </a>
                ) : null}
                {v.actions.includes("retry") ? (
                  <Button variant="text-blue" onClick={() => onRetry(p.key)}>
                    {CHECK_COPY.retry}
                  </Button>
                ) : null}
                {v.actions.includes("hide") && canHide ? (
                  <Button variant="text-blue" onClick={() => onHide(p.key)}>
                    {C.hideForMe}
                  </Button>
                ) : null}
                <Button
                  variant="text"
                  aria-label={C.removeOf(p.item?.name ?? p.name)}
                  onClick={() => onRemove(p.key)}
                >
                  {C.remove}
                </Button>
              </FileRow>
            );
          })}
        </FileList>
      ) : showHelps ? (
        <div className="ck-helps">
          <p className="lbl">{C.helpsTitle}</p>
          <ul>
            {C.helps.map((h) => (
              <li key={h}>{h}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}
