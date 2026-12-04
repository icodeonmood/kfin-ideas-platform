/**
 * Files on the review side that hold a customer detail (DEC-107): the scan found one, and until "Hide it for me" is
 * solid for the file's type the file still goes through, opened only by the sharer, the review desk and the Ones
 * Committee. Wherever such a file is listed it carries a visible label, and its "Open" control says so in its name,
 * so the mark is never colour or position alone (BLD-B238).
 */
export const CUSTOMER_DETAIL = "Has a customer detail";

/** The desk's green badge on every file it lists once both checks have passed, the virus scan and the personal-data
 * check (DEC-144 (1) and (3), BLD-B284; the worker's `checked`, desk/reads.py `_checked`). A file whose check did not
 * run gets no badge and no other words. Listed under BUILD_LOG "To confirm later" (DEC-137). */
export const CHECKED_FOR_DETAILS = "Checked for personal details";

/** DEC-144 (2), BLD-B286: the desk's grey row for a file still being checked, whatever it waits on. It never opens
 * (non-negotiables 4 and 8). Listed under BUILD_LOG "To confirm later" (DEC-137). */
export const BEING_CHECKED = "Being checked";

/** DEC-144 (2), BLD-B286: the desk's row for a file that failed its checks (infected, locked, too big or not
 * uploaded). It never opens. Listed under BUILD_LOG "To confirm later" (DEC-137). */
export const DIDNT_PASS = "Didn’t pass the checks";

/** A file's name for a screen reader: as it is, or with ", which has a customer detail". */
export function spokenFileName(name: string, customerDetail: boolean): string {
  return customerDetail ? `${name}, which has a customer detail` : name;
}

/** The accessible name of a file's "Open": "Open branch-call-log.pdf", or with ", which has a customer detail". */
export function openFileName(name: string, customerDetail: boolean): string {
  return `Open ${spokenFileName(name, customerDetail)}`;
}

/** What a file row knows about its file. The reviewer's page sends `customer_detail`; a row that also carries the
 * file's states (the old `state`, the new `file_state`) is judged on them too. */
export type DeskFile = {
  id?: string | null;
  customer_detail?: boolean;
  /** The worker's `file_check` (BLD-B286): "checking" and "failed" never open, whatever else the row says. */
  check?: "checking" | "checked" | "failed" | null;
  file_state?: string | null;
  state?: string | null;
};

/** The states lane C's route opens a stored copy in (`VIEWABLE` in services/worker/attachments/files.py): checked,
 * hidden_checked, and personal_data_found, which DEC-107 opens for the review desk and the Ones Committee. A link's
 * `ok` is not one: links are never fetched (non-negotiable 8). */
const VIEWABLE: ReadonlySet<string> = new Set(["checked", "hidden_checked", "personal_data_found"]);

/**
 * Whether the file has passed its checks. The new pipeline's `file_state` decides when there is one (a found file's
 * old `state` stays `quarantine`, so it is not read then); a file from before the cut-over has only the old `state`,
 * whose `clean` is checked. Nothing else opens (non-negotiable 8): lane C's route answers 403 for it, so no "Open" is
 * offered and the row shows with its label only (BLD-B243).
 */
function passedChecks(file: DeskFile): boolean {
  if (file.check === "checking" || file.check === "failed") return false;
  if (file.file_state != null) return VIEWABLE.has(file.file_state);
  return file.state == null || file.state === "clean";
}

/** Lane C's `GET /api/files/:id/view` (A-API.files, C-FILE.view): the checked copy, for the review desk and the Ones
 * Committee too when the file holds a customer detail (DEC-107). It decides and audits each opening itself. */
export function filesViewRoute(file: DeskFile): string | null {
  return file.id ? `/api/files/${encodeURIComponent(file.id)}/view` : null;
}

/** Where a file's "Open" goes on the review side, or null when the file has not passed its checks (no "Open" is
 * shown). A file holding a customer detail opens here, for the desk and the committee only (DEC-107; BLD-B251). */
export function fileHref(file: DeskFile): string | null {
  return passedChecks(file) ? filesViewRoute(file) : null;
}
