# Learning Center: concept (draft v1)

A place in TRANSPIRE where end users learn how the platform works. Each guide is a short video, followed by the same content as a text guide with animated screen panes for people who prefer reading.

The first guide is **How to submit an idea**, built from `promo-video/out/how-to-submit-idea.mp4` (3 min 52 s, 16 scenes).

---

## 1. Where it lives

| | |
|---|---|
| **Routes** | `/learn` is the hub, a list of guides. `/learn/[slug]` is one guide, for example `/learn/submit-an-idea`. |
| **Sidebar** | A new **Help** group at the bottom of the sidebar with **Learning Center** (`GraduationCap` icon). It is visible to every role, Viewers included. |
| **Other entry points** | (a) The **How to submit** button on the idea form becomes a small menu: *Replay tour* or *Watch the video*. (b) A Contributor with no ideas yet sees one row on Home: "New here? Watch how to submit an idea · 4 min". (c) The last step of the platform tour points to the Learning Center. |

There are no other links. Each path has one call to action.

## 2. Hub page: `/learn`

```
┌ Title bar ─────────────────────────────────────────────────────────┐
│ Home › Learning Center                                             │
│ Learning Center                                                    │
└────────────────────────────────────────────────────────────────────┘
 ┌──────────────┐ ┌──────────────┐ ┌──────────────┐
 │ ▶ poster     │ │ ▶ poster     │ │   (later)    │
 │ How to submit│ │ Approving an │ │ Writing a    │
 │ an idea      │ │ idea         │ │ charter      │
 │ 4 min · 4 st │ │ Coming soon  │ │              │
 │ ✓ Watched    │ │              │ │              │
 └──────────────┘ └──────────────┘ └──────────────┘
```

- The cards sit in a horizontal, full-width grid. Each shows a poster frame, a title, the duration and the number of steps, and **Watched** or **Resume 1:42** from the browser's saved progress.
- Guides can be filtered by role: Contributor guides, Approver guides (later) and Admin guides (later). A user only sees the guides relevant to their roles.
- While there is only one guide, `/learn` could redirect straight to it. I recommend building the hub anyway, since the Approver and Charter guides are the obvious next ones.

## 3. Guide page: `/learn/submit-an-idea`

```
┌ Title bar (sticky) ────────────────────────────────────────────────┐
│ Learning Center › How to submit an idea                            │
│ How to submit an idea        3 min 52 s · 4 steps   [Submit an idea]│
└────────────────────────────────────────────────────────────────────┘
┌────────────────────────────────────────────────────────────────────┐
│                                                                    │
│                       VIDEO  16:9  (full width,                    │
│                       max ≈ 1100 px, centred)                      │
│                                                                    │
└────────────────────────────────────────────────────────────────────┘
 Intro │ Step 1 Type & area │ Step 2 Details │ Step 3 Impact │ Step 4 Review │ After
 ━━━━━━━━━━━━━━━━━━●───────────────────────────────────────────────────   ← chapter strip

 Prefer reading? ↓                                  (a quiet anchor link, not a button)

── Read the guide ─────────────────────────────────────────────────────
 ① Step 1 · Type and area of improvement               ▶ Watch this part
 ┌────────────────────────────┐ ┌───────────────────────────────────┐
 │ Short, scannable text      │ │  Animated pane                    │
 │ • Kaizen = quick, local…   │ │  (real screen + red callout +     │
 │ • Project = plan, invest…  │ │   gentle zoom; plays in view)     │
 │ Tip: choose by the shape…  │ │                                   │
 └────────────────────────────┘ └───────────────────────────────────┘
 ② Step 2 · Tell the story …
```

### 3.1 Title bar
It uses the shared sticky title bar: breadcrumb, title, duration and step count shown as quiet metadata. The one action is **Submit an idea** (Contributors only). Viewers see no action.

### 3.2 Video
- A native `<video controls>` element. A custom player is not needed.
- `preload="metadata"` with a poster frame (one of the stills), so the 45 MB file is not loaded until the user presses play.
- **Captions** come from a WebVTT track generated from `scripts/howto-narration.json` and `vo-durations.json`. The video already has burned-in captions, so this track is mainly for screen readers and later translations. If you want to keep the burned-in captions, we skip this track.
- **Chapters** use a `<track kind="chapters">` plus the visible chapter strip under the player. Clicking a chapter seeks the video. While it plays, the current chapter is highlighted in the accent blue.
- **Resume:** the playback position is saved in `localStorage` per guide, and the page offers "Resume at 1:42".
- The video autoplays only if the user arrives with `?play=1`, for example from the idea form's *Watch the video* link.

### 3.3 Text guide ("Read the guide")
Six sections mirror the video's structure, so both formats teach the same thing:

| # | Section | Video scenes | Pane source (`public/howto/shots`) |
|---|---|---|---|
| 0 | Getting there | s01-open | `home.png` then `s1-empty.png` (stepper callout) |
| 1 | Step 1 · Type and area | s03-type, s04-area | `s1-kaizen`, `s1-project`, `s1-cat-open`, `s1-guidance` |
| 2 | Step 2 · Tell the story | s05-title, s06-problem, s07-measure | `s2-empty`, `s2-problem-01…10` (typing flipbook), `s2-cur*`, `s2-tgt*` |
| 3 | Step 3 · Show the value | s08-impact, s09-finance, s10-attach | SQDCP tiles, financials, payback |
| 4 | Step 4 · Review and submit | s11-save, s12-review, s13-route, s14-submit | review groups, approval route |
| 5 | After you submit | s15-after | three cards: track, corrections, charter |

Each section has:
- A **heading** with its step number, matching the form's stepper.
- **2–5 bullets** rewritten from the narration for reading, not copied as spoken prose. At most one **Tip** or **Common mistake** line.
- An **animated pane** (see 3.4).
- **▶ Watch this part**, which scrolls up and seeks the video to that chapter.

On desktop, each section's text and pane sit side by side (about 40/60). This is a layout inside the content, not a page-level side column, and it stacks on phones. *(See the open questions if you would rather stack it everywhere.)*

### 3.4 Animated panes
These are **not separate videos.** Each pane is the real screenshot inside the same browser frame the video uses, animated with CSS:

1. The pane fades in at full view.
2. It zooms gently (`transform: scale/translate`) to the element being explained, with the target taken from `shots.json` rects, which are already captured, for example `kaizen`, `category`, `continue`.
3. A red callout outline draws around the element, with a 3–5 word label.
4. Where there is a frame sequence (`s2-problem-01…10`), it plays as a flipbook to show typing.
5. It holds, then loops after a pause.

Rules:
- A pane plays only while it is in view (`IntersectionObserver`) and pauses when off screen.
- `prefers-reduced-motion` shows a static final frame with the callout. Each pane has a **replay** control.
- Each pane has alt text describing what it shows, for example "Idea form, step 1, with Kaizen selected".

**Why not cut short clips from the Remotion video?** Screenshots plus CSS stay sharp at any size, weigh a few hundred KB instead of MB, can be re-captured with `howto-capture.mjs` when the UI changes, and reuse the callout positions that already exist.

## 4. One source of truth

Each guide is a single typed content file, so the video chapters, captions and text guide cannot drift apart:

```ts
// frontend/lib/learn/guides/submit-an-idea.ts
export const guide: Guide = {
  slug: "submit-an-idea",
  title: "How to submit an idea",
  roles: ["contributor"],            // who sees it in the hub
  video: { src, poster, duration: 232, captions: "/learn/submit-an-idea.en.vtt" },
  sections: [
    {
      id: "step-1", step: 1, title: "Type and area of improvement",
      start: 30.3,                   // chapter start in the video (seconds)
      points: ["Kaizen: a quick, local improvement …", "Project: needs a plan, investment or several teams …"],
      tip: "Choose by the shape of the work, not how important it feels.",
      pane: { frames: ["s1-kaizen", "s1-project"], focus: "kaizen", label: "Pick Kaizen or Project" },
    },
    …
  ],
};
```

- **Chapter start times** come from the render, not from hand-typed values. A small script, `promo-video/scripts/export-howto-chapters.mjs`, reads the scene order and durations from the `HowToSubmitIdea` composition and writes `chapters.json` and `.vtt` next to the MP4. Re-rendering the video then updates the chapters too.
- The screenshots and `shots.json` are copied into `frontend/public/learn/submit-an-idea/` by the same script.

## 5. Video delivery

- The file is **45 MB** at CRF 18, which is too heavy for the shop floor and mobile data. Encode a web version: H.264 at 1080p with CRF about 23 (roughly 15 MB), plus a 720p version (roughly 8 MB), both with `-movflags +faststart` so playback starts before the download finishes.
- **Hosting:** serve the files from the existing S3 bucket under a `learning/` prefix, behind CloudFront or presigned GETs. Do not commit them to `frontend/public`, because Git and Docker images should not carry media. Local development can fall back to `public/`.
- It is not public: the guide page sits behind sign-in like the rest of the app. The guides contain no tenant data, so one copy serves every workspace.

## 6. Roles and access

| Role | Hub | Guide | "Submit an idea" action |
|---|---|---|---|
| Viewer | ✓ (non-Contributor guides) | ✓ | — |
| Contributor | ✓ | ✓ | ✓ |
| Workspace Admin / Owner | ✓ (all guides) | ✓ | ✓ |

## 7. Phasing

**Phase 1 (this feature)**
- The `/learn` hub, the `/learn/submit-an-idea` page and the sidebar entry.
- The video player with its chapter strip, captions track and resume.
- The text guide with six sections and animated panes.
- The web encode, S3 hosting and the chapters export script.
- Entry points from the idea form and from Home's empty state.

**Phase 2**
- Server-side "watched" or "read" tracking per user, so admins can see adoption. This would be a new `learning_progress` table, and the hub could show a team completion rate.
- More guides: *Approving an idea*, *Writing a project charter*, *Logging monthly benefits*.
- A Hindi voice-over and captions. The Sarvam pipeline already supports `--lang hi-IN`, and we would add a language picker on the player.
- Contextual help: a small "?" on complex pages, such as the charter, that deep-links to the right section of a guide.

**Not planned:** an admin CMS for uploading custom videos. Guides ship with the code until a workspace actually asks for its own.

## 8. Open questions

1. **Name and placement:** "Learning Center" in a new **Help** group at the bottom of the sidebar, or a plain **Learn** item inside the Workspace group?
2. **Text guide layout:** text and pane side by side on desktop (recommended), or stacked everywhere to follow the no-side-columns rule strictly?
3. **Captions:** keep the burned-in captions and skip the VTT track, or re-render the video without them and use toggleable VTT captions (which also makes Hindi easy)?
4. **Hub with one guide:** show the hub now, or redirect `/learn` to the single guide until a second one exists?
5. **Tracking:** is per-user "watched" tracking wanted in Phase 1, for example to check adoption at launch, or can it wait?
