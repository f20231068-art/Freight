# Design system

**Who:** a non-technical AP analyst, all day, clearing freight invoices.
**The one question:** what needs me next, and why? (UX doc)

## Tokens

Light only.

| Name | Hex | Use |
| --- | --- | --- |
| Paper | `#FFFFFF` | Working surfaces, the invoice page |
| Dock | `#F4F6F8` | App background |
| Rule | `#E2E7ED` | Dividers and borders |
| Ink | `#152234` | Text, primary buttons |
| Slate | `#566579` | Secondary text (5.9:1 on Paper) |
| Interstate | `#1F55C4` | Selection, links, focus, evidence highlight |

Status colours carry status and nothing else (U6), always with an icon and a word:

| Status | Text | Tint |
| --- | --- | --- |
| Approved | `#0F6B43` | `#E5F4EC` |
| Needs you | `#8F4B00` | `#FDF0DC` |
| Rejected, duplicate | `#B02E26` | `#FCEAE8` |
| Running, waiting | `#4C5C70` | `#ECF0F4` |

## Type

- **Overpass** for page titles, decision headlines and large amounts. It descends from US highway
  signage, which suits a freight product.
- **IBM Plex Sans** for everything else, with tabular figures in every money column.
- Scale: 12 / 13 / 14 (body) / 16 / 20 / 28. Sentence case everywhere.

## Layout

```
┌──────────┬──────────────────────────────────────────────┐
│ Work     │  search ........................  Upload  P  │
│  Inbox   ├──────────────────────────────────────────────┤
│  Review  │  Inbox                         views         │
│ Records  │  ▢ vendor      invoice   amount  status  why │
│ Insight  │  ▢ ...                                       │
└──────────┴──────────────────────────────────────────────┘

Invoice workspace
┌───────────┬────────────────────────┬────────────────────┐
│ Route     │ invoice page with      │ decision           │
│ ●─ Intake │ highlighted evidence   │ why, and actions   │
│ ●─ Read   │                        │ fields             │
│ ◉─ PO     │                        │ PO balance         │
└───────────┴────────────────────────┴────────────────────┘
```

Left aligned. Tables are tables, not cards. Radius shows hierarchy: 6px controls, 10px panels,
full for status pills. Shadows only on things that float (menus, toasts, dialogs).

## The one memorable thing

**The route.** The 14 pipeline stages are drawn as stops on a shipment route: stops fill as they
pass, the current one pulses, and a held invoice stops at a flagged stop with the line ahead dashed.
Everything around it stays quiet.

## Motion

- 150 ms for hover and press, 220 ms for panels and rows, ease-out.
- Motion answers an action or shows a change: a stage completing, a row selected, a decision
  replaced, evidence highlighted when its field is pointed at.
- One orchestrated moment: the route filling during a run. No entrance animation on every section.
- `prefers-reduced-motion` removes movement and keeps the state changes.

## Icons

Lucide, 16px in rows and 18px in navigation, 1.75 stroke. An icon never replaces a word on an action.

## Checked against generic defaults

| First instinct | Changed to | Why |
| --- | --- | --- |
| Indigo accent, Inter | Interstate blue, Overpass + Plex | Indigo and Inter say nothing about freight |
| KPI cards above the inbox | A one-line summary of what needs you | The analyst came to work a queue |
| Pipeline as numbered checklist | A route with stops | It is a sequence, and a familiar one in freight |
| Cards for each field group | Ruled sections in one panel | Identical cards hide hierarchy |

## Quality floor

4.5:1 text contrast, visible focus ring, full keyboard use, usable at 1280px and up for the
workspace, lists usable on narrow screens.

## Honesty in the UI

Until the API exists, screens run on sample data. The owner removed the banner saying so
(2026-12-07); drawn pages still carry a small "sample page" caption.
