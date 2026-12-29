---
name: icm-architect
description: Design file-based, sequential agent workspaces with durable state and checkable handoffs. Use when asked to build or map an ICM workspace for repeatable work.
license: MIT
---

# ICM Architect

Use folders for routing and plain files for handoffs. Keep application code architecture under `architecture` and single-session task plans under `adt plan`. Prefer a saved prompt if the work has no durable inputs, checks, or outputs.

## Choose a shape

| Shape | Use for | Start with |
| --- | --- | --- |
| Pipeline | Repeated work with ordered handoffs | Numbered stage folders with one named output each |
| Record library or knowledge bundle | Items that accumulate independently | A shelf of consistent records with a reference to evidence per claim |
| Context or system map | Finding owners, consumers, and effects of change | A catalog linking records for actors, processes, and their inputs and outputs |

## Build

1. Read one representative run or record. Identify its input, final artifact, owner, and acceptance check. Separate stable references from files that change on every run.
2. Add only the folders this run needs. Put a short `AGENTS.md` at the root with routes to stages or shelves. Use numeric prefixes only where order matters. Keep canonical data in its own file; catalog entries link to it.
3. In each processing folder, write a `CONTEXT.md` with `Inputs`, `Process`, `Outputs`, and `Check` headings. Name exact relative paths, expected output formats, and a command or human decision that can fail. Put reusable inputs in a shared shelf and run artifacts in the applicable stage or record.
4. Drive one representative run. Write `check.md` beside the output with `pass` or `fail: <reason>` and the artifact checked. When the verdict fails or an input is missing, stop at that stage. Never create placeholder outputs to keep the pipeline moving.

## Map or restructure an existing workspace

1. Inventory catalogs, stage contracts, shared reference files, and run artifacts. Record stale candidates separately. Search tracked paths and links for consumers before suggesting any move; ask about external consumers when a path change could break them.
2. Present a migration map with current path, proposed path, role, consumers, and validation. Include case-insensitive collisions. Wait for explicit approval before moving, renaming, or deleting anything.
3. With approval, migrate one slice at a time. Verify file contents and update its confirmed consumers before proceeding. Keep unrelated files and user edits intact.

## Cold walk

Start again from `AGENTS.md` without relying on chat history. Reach the next applicable contract in at most two additional reads, resolve its input links, and report the current stage from on-disk artifacts and check results. Verify that a failed check actually stops the walk. If a reader needs a missing path or oral context, fix the smallest local contract or link.

Method adapted from [RinDig/icm-architect](https://github.com/RinDig/icm-architect) and the [ICM paper](https://arxiv.org/abs/2603.16021).
