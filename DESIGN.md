---
name: EleSync
description: The Gallery, a dark museum-after-hours dashboard where your memory is a collection you curate.
colors:
  gallery-room: "#140b0d"
  oxblood-wall: "#2a0f15"
  oxblood-seam: "#43202a"
  case: "#1c1114"
  case-raised: "#24161a"
  case-high: "#2e1c21"
  hairline: "#3a252b"
  hairline-strong: "#4e343b"
  paper-white-label: "#f4f1ee"
  label-ink: "#18141a"
  label-mid: "#5e5559"
  label-rule: "#d9d2d3"
  accession-brass: "#d6aa58"
  brass-deep: "#b88c3c"
  brass-soft: "#e8c582"
  steel-blue: "#a9bbd8"
  reading-text: "#f4f1ee"
  reading-dim: "#cbc0c2"
  reading-faint: "#a39497"
  rail-text: "#dccdd0"
  rail-faint: "#bba8ac"
  status-go: "#86c39d"
  status-hold: "#f0a35a"
  status-fault: "#ff8f8f"
typography:
  page-title:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "32px"
    fontWeight: 600
    lineHeight: 1.1
    letterSpacing: "-0.025em"
  section-title:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "28px"
    fontWeight: 600
    lineHeight: 1.1
    letterSpacing: "-0.025em"
  label-title:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "22px"
    fontWeight: 650
    lineHeight: 1.15
    letterSpacing: "-0.02em"
  card-title:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "14px"
    fontWeight: 600
    lineHeight: 1.3
  body:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.55
  small:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "12px"
    fontWeight: 500
    lineHeight: 1.3
  count:
    fontFamily: "Geist Mono, ui-monospace, 'Cascadia Mono', Consolas, monospace"
    fontSize: "20px"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-0.03em"
rounded:
  label: "2px"
  control: "4px"
  case: "6px"
  dialog: "8px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "22px"
  xxl: "32px"
components:
  button:
    backgroundColor: "{colors.case-raised}"
    textColor: "{colors.reading-text}"
    rounded: "{rounded.control}"
    padding: "8px 16px"
    typography: "{typography.body}"
  button-hover:
    backgroundColor: "{colors.case-high}"
  button-primary:
    backgroundColor: "{colors.accession-brass}"
    textColor: "{colors.label-ink}"
    rounded: "{rounded.control}"
    padding: "8px 16px"
  button-primary-hover:
    backgroundColor: "{colors.brass-soft}"
  button-danger:
    backgroundColor: "{colors.gallery-room}"
    textColor: "{colors.status-fault}"
    rounded: "{rounded.control}"
    padding: "8px 16px"
  case:
    backgroundColor: "{colors.case}"
    rounded: "{rounded.case}"
    padding: "16px"
  object-label:
    backgroundColor: "{colors.paper-white-label}"
    textColor: "{colors.label-ink}"
    rounded: "{rounded.label}"
    padding: "9px 12px"
    typography: "{typography.card-title}"
  kind-tag:
    backgroundColor: "{colors.paper-white-label}"
    textColor: "{colors.label-ink}"
    rounded: "{rounded.label}"
    padding: "2px 7px"
    typography: "{typography.small}"
  input:
    backgroundColor: "{colors.gallery-room}"
    textColor: "{colors.reading-text}"
    rounded: "{rounded.control}"
    padding: "9px 12px"
  nav-item:
    textColor: "{colors.rail-text}"
    rounded: "{rounded.control}"
    padding: "9px 12px"
  nav-item-active:
    textColor: "{colors.reading-text}"
  tab-bar-mobile:
    backgroundColor: "{colors.oxblood-wall}"
    height: "65px"
---

# Design System: EleSync

The default look is **The Gallery** (`<html data-theme="cosmic">`, defined in `elesync/static/dashboard-theme-cosmic.css`; the attribute value stays `cosmic` so choices stored by older versions keep working). People who prefer it can still pick the violet **Classic** console from the sidebar; Classic lives in `dashboard.css` and `dashboard-command-center.css` and is not described further here.

## Overview

**Creative North Star: "The Gallery After Hours"**

EleSync keeps the things your assistants have learned about you, so the dashboard treats that memory as a collection you curate. The room is a museum gallery after closing: oxblood-painted walls, cases lit faintly from their top edge, and on everything that matters, a small paper-white object label saying what it is, who lent it and when. Projects are the vitrines. Memories are the objects. Assistants are the lenders.

The room stays quiet so the labels can speak. There is one brass mark for the action, the selection and the thing that needs you. Everything else is tonal oxblood and paper-white, ruled at one device pixel. The world lends type, palette, density and one signature move (the object label). Navigation, controls and layout stay the standard ones a dashboard user already knows.

Rejected on purpose: cute or cartoonish touches, and the generic SaaS dashboard (white or grey cards, a blue button, hero metrics).

**Key Characteristics:**
- Oxblood rail and near-black oxblood room; cases one tonal step up, lit from the top edge.
- The paper-white object label as the recurring signature: project names, recently saved memories, kinds of memory, the inspector header, the sign-in title.
- One brass accent with jobs: the primary action, the current tab, "New since your last visit", "under review".
- Geist for everything, Geist Mono with tabular figures only for counts.
- Square-ish corners (2px labels, 4px controls, 6px cases). Nothing is a pill.

## Colors

The strategy is restrained but committed at the shell: the rail is a coloured wall, not a grey sidebar.

### Primary
- **Accession Brass** (#d6aa58): the primary button (dark ink on brass), the active nav marker, focus rings, selection outlines, text links (as Brass Soft #e8c582), and the "New" mark on recently saved labels (as Brass Deep #b88c3c with dark ink).

### Secondary
- **Steel blue** (#a9bbd8): the quiet second voice for live or informational state: connected assistants, the collection bars, the drop-zone icon, the "AI Workspace" subtitle and conversation speaker names.

### Tertiary (status)
- **Go** (#86c39d), **Hold** (#f0a35a), **Fault** (#ff8f8f): status only. Fault is kept pink-red so it never reads as the oxblood walls or the brass accent.

### Neutral
- **Gallery Room** (#140b0d): page ground, inputs, the graph wall.
- **Oxblood Wall** (#2a0f15) with **Oxblood Seam** (#43202a): the rail and the phone tab bar.
- **Case** (#1c1114), **Case Raised** (#24161a), **Case High** (#2e1c21): panels, rows inside panels, hover.
- **Hairline** (#3a252b) and **Hairline Strong** (#4e343b): every border and rule.
- **Reading Text** (#f4f1ee), **Reading Dim** (#cbc0c2), **Reading Faint** (#a39497): text on dark. Faint still passes AA on Case.
- **Paper-white Label** (#f4f1ee) with **Label Ink** (#18141a), **Label Mid** (#5e5559), **Label Rule** (#d9d2d3): the object label's card and its three inks.

### Brand-source colours
Each assistant keeps its own small colour mark (ChatGPT, Claude, Gemini and the rest), shown as a 7px square or a lettered tile, never as a coloured border.

### Named Rules
**The One Mark Rule.** Brass appears only where something is the action, the current place, or needs you. If two brass things compete on one screen, one of them is wrong.

**The Three Inks Rule.** A label uses Label Ink, Label Mid and, at most, the brass mark. No other colours on paper-white.

## Typography

**Character:** One workhorse grotesk, set tight and in sentence case, reads like good museum signage: plain, confident, small where it should be.

### Hierarchy
- **Page title** (32px / 600 / -0.025em; 26px on phones): one per screen, e.g. "What EleSync knows about you".
- **Section title** (28px / 600): page intros on Memories, Projects and Companion.
- **Label title** (22px / 650): the name on the lead vitrine's label and the inspector header.
- **Card title** (14px / 600): panel headings, memory titles, project names on labels.
- **Body** (13px / 400 / 1.55): copy, capped at about 64ch.
- **Small** (12px / 500): meta, hints, tags.
- **Count** (Geist Mono 20px / 600, tabular): memory, note and review counts and the vitrine figures.

### Named Rules
**The No Eyebrow Rule.** No tracked capitals and no kicker above a heading. Strings the code sends in capitals ("ACTIVE PROJECT") are set in sentence case by the theme.

**The Mono For Numbers Rule.** Geist Mono is for counts and dates only, never for sentences or labels.

## Layout

Home leads with what EleSync knows: the page title and greeting, the vault health tags, then **Projects** (the active project's vitrine beside the other projects' vitrines), then the working grid: "What's happening" on the left, counts and "Who can use this project" on the right, imports and the memory graph below, knowledge at a glance across the foot. Content is capped at 1240px with 32px gutters. At 1180px and below the grid drops to two columns; at 700px and below everything stacks and the rail becomes a bottom tab bar.

Spacing steps are 4, 8, 12, 16, 22 and 32px. There is more space above a section heading than below it, and section headings sit on a hairline.

### Named Rules
**The Collection First Rule.** On Home, projects and what they hold come before activity, setup or stats.

**The Sideways Row Rule.** On phones, rows of chips, filters, tabs and toolbar buttons scroll sideways; they never wrap or squeeze. This applies in both themes.

## Elevation & Depth

Depth is tonal, not shadowed. Cases are one step lighter than the room and carry a faint top light (a 5.5% paper-white wash fading out by 46% of the height). Only things that physically hang get a shadow.

### Shadow Vocabulary
- **Label hang** (`0 1px 0 rgb(0 0 0 / .35)`, plus `0 6px 14px rgb(0 0 0 / .28)` on the lead label): object labels.
- **Label lift** (`0 8px 18px rgb(0 0 0 / .3)`): a recently saved label on hover, together with a 1px rise.
- **Overlay** (`0 1px 0 rgb(0 0 0 / .3), 0 12px 32px rgb(2 8 9 / .5)`): dialogs, the command menu, toasts and the sign-in card.

### Named Rules
**The No Glow Rule.** No glass, no backdrop blur, no coloured halos, no starfield. The graph hangs on a plain wall.

## Shapes

Labels and tags use a 2px radius, controls 4px, cases 6px and dialogs 8px. Status dots are 6px squares with 1px corners. Nothing is a pill.

## Components

### Buttons
- **Primary:** brass fill, Label Ink text, 600 weight; hover goes to Brass Soft.
- **Default:** Case Raised fill with a Hairline Strong border; hover moves one step up to Case High.
- **Danger:** transparent with a fault-coloured border, set apart from its neighbours by 18px.
- Press nudges down 1px. Disabled controls drop to 45% opacity. Focus is a 2px brass ring offset by 2px.

### Object Label (signature)
A paper-white card with dark ink: a small Label Mid line (what kind), a Label Ink title (what it is), and a Label Mid provenance line (who lent it, when). It is used on the lead project vitrine, the other project vitrines, recently saved memories, the project library, the inspector header and the sign-in title. A label saved since your last visit carries a brass "New" tag until it is opened.

### Vitrine (project case)
A case with its label hung at the foot and the memory count as the case's figure, top right, in Geist Mono. A 2px collection bar under the label is drawn to the exact share of the largest project's memory count (steel-blue on hairline). The lead vitrine holds the gilded elephant at rest, top right.

### Kind Tag
The memory's kind (Fact, Note, Preference, Conversation) as a small paper-white tag; source and topic tags are outlined hairline tags.

### Cards / Containers
Cases: Case fill with the top light, a 1px Hairline border and a 6px radius. Rows inside a case use Case Raised with a 4px radius.

### Inputs / Fields
Room-coloured fill, Hairline Strong border, 4px radius; the border turns brass on focus. Placeholders use Reading Faint.

### Navigation
The oxblood rail holds the elephant lockup (the gilded logo, blended onto the wall), then the nav. The current item gets a faint paper-white wash, Reading Text and a 2px brass inset on its left edge, with its icon in brass. On phones the rail lies along the bottom and the current tab carries a 22px brass bar.

### Motion
One authored moment: when Home opens, its labels hang in reading order with a short 8px drop over 520ms (expo-out), staggered 40ms. Transform only, so the labels are visible even if the animation never runs. Reduced motion turns it, and every transition, off.

## Do's and Don'ts

### Do:
- **Do** put a paper-white object label on anything the user curates: projects, saved memories, the inspector.
- **Do** keep brass to the action, the current place and "needs you".
- **Do** use Geist Mono with tabular figures for every count.
- **Do** keep rules at one device pixel and corners at 2, 4 or 6px.
- **Do** keep assistant colours as small marks.

### Don't:
- **Don't** add glass, glow, gradients beyond the case top light, or a starfield.
- **Don't** use tracked capitals, eyebrow labels or a serif.
- **Don't** use pills or coloured side borders on cards.
- **Don't** add cute illustration or mascot behaviour to the elephant; it stands still in its case.
- **Don't** turn Home into a hero-metric dashboard; the collection leads.
