# 灵枢 1.0 发布说明（审计分支候选）

产品版本是 1.0.0（`serverInfo.version`）；`spec/core.json` 里的契约版本仍是 0.2.0，两个数字各管各的事。

This file records what the audited branch changes, what was rehearsed, and what is
**not** covered. It is written for whoever installs or upgrades a store, not as
marketing text.

## Schema and status

- `status_schema` is now 3. The four-state fields are `integrity_state`
  (`empty` | `healthy` | `corrupt` | `indeterminate`) and `integrity_detail`.
- The legacy fields (`marker`, `manifest_valid`, `node_revisions`,
  `expected_nodes`, `expected_revisions`, `broken_count`, `broken_node_ids`,
  `orphan_revisions`, `store_wide`) keep their old meaning and are still emitted.
  A reader that only knows schema 2 keeps working; it simply ignores the new keys.
- `empty` now means exactly "valid marker, no manifest, no revision bodies".
  A corrupted manifest reports `corrupt` even when no revision bodies exist, and an
  enumeration that cannot finish reports `indeterminate` instead of `empty`.

## Failure vocabulary

- Lock contention returns `RESOURCE_EXHAUSTED` with `next_action: query_same_token`.
- An I/O failure that may have landed after the manifest replace returns
  `INTEGRITY_FAILURE` with the same next action: the commit state is genuinely
  unknown, so query the same token before retrying.
- `INVALID_INSTANT` covers `at` values outside `1970-01-01T00:00:00Z` .. `2030-01-01T00:00:00Z`.
- `memory_read` accepts a query of 1..4096 characters; anything else is `-32602`.
- One frame may nest at most 64 JSON containers; deeper input is refused before parsing.

## Store marker policy (compatibility break)

A `store.json` that is a symlink (dangling or not) is refused: writes answer
`STORE_NOT_INITIALISED` and status reports `indeterminate / marker_is_symlink`.
Migration options, in order of preference:

1. Replace the symlink with a regular file holding the same
   `{"format": 1, "tenant": "<tenant>"}` record.
2. Copy the whole store (following the link content) into a fresh directory and run
   `lingshu init` there, which writes a regular marker.
3. If the target must stay outside the store, sync by copying instead of linking.

The adapter never follows a marker link: "which store is this" must be answerable
from inside the store directory alone.

## Command line

- Errors from argument parsing now print one line of JSON (`error_code: INVALID_ARGUMENT`,
  exit code 2), so a script can always parse stdout as JSON.
- `next_action` never says `authenticate` in CLI output; pass `--as-principal` and
  `--clearance` instead. The payload carries a `hint` field saying so.
- `--readers` takes space-separated names; a comma inside a name is refused rather than
  read as a single reader.

## What was rehearsed (Linux container, non-root)

- Artifact created with `git archive` (643,299 bytes, 374 files): extracted into a
  clean directory, then `init` / `write` / `read` / `status` all behaved.
- A store written by the pre-audit code was read and extended by the new code
  (2 revisions, `healthy`), and the pre-audit code still read a store written by the
  new code (1 record, `status_schema` 2).
- Rolling back to a snapshot taken before the upgrade restored the same store
  (1 revision, `healthy`, body readable).

## What this release does NOT claim

- No power-loss durability: crash evidence comes from SIGKILL only.
- No independent human audit. An external model review of the submitted diff found a
  real defect in the four-state judgement (a corrupt manifest with zero revisions was
  reported as `empty`); that defect is fixed and covered by regression cases, but the
  reviewer has not yet confirmed the second fix.
- No cross-platform guarantee beyond the tested Linux container and the developer
  Windows host, and no npm publication.
