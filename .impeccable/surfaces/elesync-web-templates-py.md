---
version: 1
slug: "elesync-web-templates-py"
primary_target: "elesync/_web_templates.py"
related_targets: ["elesync/static/dashboard-theme-cosmic.css"]
---

# Dashboard surface brief

Scope: the local EleSync dashboard (`elesync/_web_templates.py` markup, `elesync/static/*`). Mode: Operate. Audience: mainstream multi-assistant users (see PRODUCT.md). Home must make "what my AIs know" obvious first. Dark only. Avoid: cute, generic SaaS. Keep: elephant logo, demo video. Delivered as the default theme (`data-theme="cosmic"` key kept for stored-choice compatibility); Classic stays selectable.

## Direction contract

THESIS: Your memory is a collection you curate. The dashboard is a gallery after hours: projects are lit vitrines, every memory carries a museum object label (what it is, which assistant lent it, when). Refuses the category default of grey card grids with one accent and hero metrics.

OWN-WORLD: Oxblood-painted gallery wall (#2a0f15 rail, #140b0d room), vitrines one step lighter (#1c1114) lit from the top edge, paper-white label cards (#f4f1ee) set in dark ink (#18141a), one brass accession mark (#d6aa58) for primary action, selection and "under review"; muted steel-blue (#a9bbd8) for secondary info. Hairline rules at one device pixel, three ink values on labels. Geist for UI, Geist Mono tabular only for accession numbers and counts. Square-ish corners (2–4px), no pills, no glass, no glow.

STORY: The visitor sees what EleSync knows about them, grouped into projects, with who lent each piece; trusts that it is theirs and curated; then opens a project, inspects a memory, imports more, or connects an assistant.

FIRST VIEWPORT: Left oxblood rail with the elephant lockup and nav. Main: heading "What EleSync knows" with search and "New project" (brass). Below, a row of project vitrines, each with a paper-white label (name, memory count, lenders) and a proportional collection bar. Then two columns: Recent acquisitions as object labels (left), Lenders = connected assistants and Under review (right). Signature move: the paper-white object label, used for memories, projects and inspector header; new acquisitions keep a brass mark until opened.

FORM: The Gallery: Vitrines & Object Labels, candidate 5 of my ordered list (re-roll round 1), seed key 5f371d2c.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
