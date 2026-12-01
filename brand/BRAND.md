# Wrenchlight brand

The source of truth for how Wrenchlight looks, moves and talks. Every surface follows it: the Mac menu bar app, the Android app, the shared screens, the website and the setup page. Values live in `tokens.json` (and `tokens.css` for the web). Change them there, not in individual files.

## The idea

A calm, precise instrument for one car. Think of a good workshop light: dark, warm, focused on the thing that matters. Wrenchlight never shouts. It shows what the car says, plainly, and makes it obvious that nothing is being changed.

## Logo

- **App icon** (`logo/app-icon.svg`): graphite rounded square, an ember ring, and a light "W" drawn as one zig-zag stroke, like a trace on a scope.
- **Mark** (`logo/mark.svg`): ring and W without the square. Use it next to the word "Wrenchlight" in headers. The W takes `currentColor`.
- **Menu bar glyph** (`logo/menubar-template.svg`): monochrome template image. macOS tints it, so it never carries colour. A small dot appears beside it only to show state (see below).
- Wordmark: "Wrench" in graphite and "light" in ember, SF Pro semibold, no space. Never stretch, outline, add shadows or recolour the ring.

## Colour

| Token | Light | Dark | Use |
|---|---|---|---|
| ember | #D9631E | #F07A33 | The only accent: primary actions, the logo ring, focus, live values |
| graphite | #1D1F22 | #ECEBE8 | Main text |
| slate | #62666D | #9A9EA5 | Secondary text, units, hints |
| paper | #F4F2EE | #15171A | Behind glass |
| panel | #FFFFFF | #1E2125 | Cards |
| line | #E2DED6 | #2E3238 | Hairlines |
| ok | #2F8F5B | #4CC283 | Connected, no faults |
| warn | #C48A12 | #E3AD3A | Stored faults, near a limit |
| fault | #C2412D | #EF6A55 | Active faults and errors only |

Dark is the default look on the Mac. One accent per screen: if everything is ember, nothing is.

## Glass

The Mac app uses real macOS materials (`NSVisualEffectView`): `sidebar` for the window sidebar, `popover` for the menu bar panel, `hudWindow` for transient overlays. Content (cards, tables, gauges) sits on solid panels on top of the glass so numbers stay crisp. On the web, the same layers use `--wl-glass` with `backdrop-filter`.

## Type

- UI: SF Pro (`system-ui`). Sizes 11, 13, 15, 17, 22.
- Data: SF Mono with tabular figures, so live values don't jiggle. Big gauge numbers at 34.
- Sentence case everywhere. No all-caps except fault codes (P0171, 2A82).

## Motion

| Name | Time | Curve | Use |
|---|---|---|---|
| quick | 120 ms | cubic-bezier(.2,.8,.2,1) | Hover, press, toggles |
| base | 220 ms | cubic-bezier(.2,.8,.2,1) | Tabs, panels, rows appearing |
| gentle | 360 ms | cubic-bezier(.16,1,.3,1) | Popover opening, gauges settling |
| spring | SwiftUI `.spring(response: 0.35, dampingFraction: 0.82)` | | Native panels and the status dot |

Rules: motion explains a change (something appeared, a value moved, a step finished). Live values ease to their new number instead of jumping. Lists stagger in 30 ms apart, at most 8 rows. The status dot pulses only while connecting or scanning. Respect Reduce Motion: everything becomes instant.

## Status in the menu bar

| State | Dot | Popover headline |
|---|---|---|
| Not connected | none | "Not connected" |
| Connecting / scanning | ember, pulsing | "Finding the adapter…" / "Scanning modules…" |
| Connected, no faults | ok | "Connected · no faults" |
| Faults stored | warn | "3 stored faults" |
| Active fault or error | fault | "1 active fault" |

## Voice

- Plain English first, the code second: "Cylinder 5 misfiring (P0305)".
- Say what to do next: "Turn the ignition on, then try again."
- Calm about safety. Wrenchlight is read-only; say so when it matters ("This only reads. Nothing on the car changes.").
- Short sentences. No exclamation marks, no jargon without a gloss.
