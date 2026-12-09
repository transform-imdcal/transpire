import media from "../submit-an-idea.media.json";
import type { Beat, Guide } from "../types";

/** Typing shown as a short flipbook of real screenshots. */
const typing = (prefix: string, frames: string[], focus: string, label: string): Beat[] =>
  frames.map((n, i) => ({ shot: `${prefix}-${n}`, focus, label, hold: i === frames.length - 1 ? 2600 : 380 }));

export const submitAnIdea: Guide = {
  slug: "submit-an-idea",
  title: "How to submit an idea",
  summary: "From a blank form to a submitted idea, in four steps.",
  audience: "idea_submitter",
  steps: 4,
  video: {
    sources: [{ file: "video-720.mp4", media: "(max-width: 48rem)" }, { file: "video-1080.mp4" }],
    poster: "poster.jpg",
  },
  media,
  chapters: [
    {
      id: "start", label: "Getting started", title: "Getting started", scene: "s00-intro",
      topics: [{
        id: "open-the-form", scene: "s01-open", title: "Open the form",
        points: [
          "Choose **Submit an idea** at the top of the menu.",
          "The form has four steps: type and category, idea details, impact, and review.",
          "The bar at the top shows where you are the whole way.",
        ],
        tip: "**How to submit** on the form replays a short guided tour.",
        alt: "Home, then the idea form with its four-step progress bar.",
        pane: [
          { shot: "home", focus: "sideSubmit", label: "Submit an idea" },
          { shot: "s1-empty", focus: "stepper", label: "Four short steps" },
          { shot: "s1-empty", focus: "howTo", label: "Replay the tour" },
        ],
      }],
    },
    {
      id: "step-1", label: "Step 1 · Type", title: "Type and category", step: 1, scene: "s03-type",
      topics: [
        {
          id: "kaizen-or-project", scene: "s03-type", title: "Kaizen or Project",
          points: [
            "**Kaizen:** a quick, local improvement your team can try within the current process.",
            "**Project:** bigger work that needs a plan, investment or several teams.",
            "For a Project, also pick a project category, such as Lean Six Sigma or Capex, and a subtype.",
          ],
          tip: "Choose by the shape of the work, not by how important it feels.",
          alt: "Step 1 of the form: Kaizen selected, then Project with its category menu open.",
          pane: [
            { shot: "s1-empty", focus: "typeSection", label: "Kaizen or Project?" },
            { shot: "s1-kaizen", focus: "kaizen", label: "Quick, local change" },
            { shot: "s1-project", focus: "project", label: "Plan, investment, teams" },
            { shot: "s1-projcat-open", focus: "projectCategoryMenu", label: "Project category" },
            { shot: "s1-subtype-open", focus: "projectSubtypeMenu", label: "Then a subtype" },
          ],
        },
        {
          id: "area-of-improvement", scene: "s04-area", title: "Area of improvement",
          points: [
            "Choose a **category**, then a **subcategory**.",
            "This unlocks guidance: a title structure, the typical problem, a direction for the business case and a suggested KPI.",
            "Empty fields in the next step are pre-filled with a starting point.",
          ],
          mistake: "Submitting the pre-filled text as it is. Replace it with your own facts.",
          alt: "Category and subcategory menus, then the guidance panel that appears.",
          pane: [
            { shot: "s1-cat-open", focus: "categoryMenu", label: "Pick a category" },
            { shot: "s1-sub-open", focus: "subcategoryMenu", label: "Then a subcategory" },
            { shot: "s1-guidance", focus: "guidance", label: "Guidance unlocks", hold: 3000 },
          ],
        },
      ],
    },
    {
      id: "step-2", label: "Step 2 · Details", title: "Idea details", step: 2, scene: "s05-title",
      topics: [
        {
          id: "title", scene: "s05-title", title: "Title",
          points: [
            "One line that names the process and the improvement.",
            "For example: *Reduce tooling wait time during weekly changeovers*.",
          ],
          alt: "The title field being typed.",
          pane: typing("s2-title", ["01", "03", "05", "07", "08"], "title", "Process + improvement"),
        },
        {
          id: "problem-and-improvement", scene: "s06-problem", title: "Problem and improvement",
          points: [
            "Describe the problem as it is today: **what, when, where, who, which and how**.",
            "Write it so someone outside your team could check it.",
            "Then explain the improvement: what should change, why it's worth it, and how success will show.",
          ],
          alt: "The problem statement, then the proposed improvement, being typed.",
          pane: [
            { shot: "s2-empty", focus: "fiveW", label: "Cover 5W + 1H" },
            ...typing("s2-problem", ["02", "04", "06", "08", "10"], "problem", "The problem today"),
            ...typing("s2-business", ["02", "05", "08", "10"], "business", "The improvement"),
          ],
        },
        {
          id: "before-and-after", scene: "s07-measure", title: "Before and after",
          points: [
            "Set a measurable **baseline** and **target**, each with a unit such as minutes, percent or kilograms.",
            "For example: 22 minutes average wait today, under 5 after.",
          ],
          alt: "Current value 22 minutes and target value 5 minutes being entered.",
          pane: [
            { shot: "s2-cur1", focus: "current", label: "Today: 22 min", hold: 1200 },
            { shot: "s2-cur2", focus: "current", label: "Today: 22 min" },
            { shot: "s2-tgt1", focus: "target", label: "Target: 5 min", hold: 1200 },
            { shot: "s2-tgt2", focus: "target", label: "Target: 5 min" },
          ],
        },
      ],
    },
    {
      id: "step-3", label: "Step 3 · Impact", title: "Impact", step: 3, scene: "s08-impact",
      topics: [
        {
          id: "sqdcp", scene: "s08-impact", title: "Areas it improves",
          points: ["Tick every area the idea improves: **Safety, Quality, Delivery, Cost and Productivity**.", "Pick at least one."],
          alt: "The five impact tiles, with Delivery, Cost and Productivity being ticked.",
          pane: [
            { shot: "s3-empty", focus: "impactSet", label: "Pick at least one" },
            { shot: "s3-impact-delivery", focus: "impactSet", label: "Delivery", hold: 1100 },
            { shot: "s3-impact-cost", focus: "impactSet", label: "Cost", hold: 1100 },
            { shot: "s3-impact-productivity", focus: "impactSet", label: "Productivity" },
          ],
        },
        {
          id: "financials", scene: "s09-finance", title: "Financial estimate",
          points: [
            "If you can, add the **annual saving**, **cost avoidance** and **investment**.",
            "TRANSPIRE converts them to US dollars and works out the payback for you.",
          ],
          tip: "Rough, honest numbers beat none. If they're unknown, leave them blank.",
          alt: "Annual saving, cost avoidance and investment being entered, then the payback result.",
          pane: [
            { shot: "s3-saving", focus: "saving", label: "Annual saving" },
            { shot: "s3-avoid", focus: "avoidance", label: "Cost avoidance" },
            { shot: "s3-invest", focus: "investment", label: "Investment" },
            { shot: "s3-invest", focus: "payback", label: "Payback, worked out", hold: 3000 },
          ],
        },
        {
          id: "evidence", scene: "s10-attach", title: "Evidence",
          points: ["Attach photos, calculations or reports.", "PDFs and images are supported."],
          alt: "The documents area, before and after a photo and a PDF are attached.",
          pane: [
            { shot: "s3-attach-before", focus: "attachments", label: "Drop files here" },
            { shot: "s3-attached", focus: "attachments", label: "Photo and PDF added", hold: 3000 },
          ],
        },
        {
          id: "save-draft", scene: "s11-save", title: "Save as you go",
          points: [
            "You don't have to finish in one go: **Save draft** at any time.",
            "The draft gets a reference number. Pick it up later from Home.",
          ],
          alt: "The draft saved confirmation, then the draft waiting on Home.",
          pane: [
            { shot: "s3-saved", focus: "toast", label: "Draft saved" },
            { shot: "home-draft", focus: "continuePanel", label: "Resume from Home", hold: 3000 },
          ],
        },
      ],
    },
    {
      id: "step-4", label: "Step 4 · Review", title: "Review and submit", step: 4, scene: "s12-review",
      topics: [
        {
          id: "review", scene: "s12-review", title: "Review",
          points: ["Everything you entered is laid out in one place.", "Spotted something? **Edit** jumps straight back to that step."],
          alt: "The review step, with an Edit button highlighted.",
          pane: [
            { shot: "s4-review", focus: "reviewType", label: "Check each part" },
            { shot: "s4-review", focus: "reviewDetails", label: "Your story" },
            { shot: "s4-review", focus: "edit1", label: "Edit jumps back" },
          ],
        },
        {
          id: "approval-route", scene: "s13-route", title: "Approval route",
          points: [
            "Before you submit, see the exact route: each stage, who approves it and the target time.",
            "Once every stage approves, you start the project charter.",
          ],
          alt: "The approval route panel listing each stage and its approver.",
          pane: [{ shot: "s4-review", focus: "route", label: "Who will approve it", hold: 3400 }],
        },
        {
          id: "submit", scene: "s14-submit", title: "Submit",
          points: [
            "When it reads well to someone outside your team, choose **Submit idea**.",
            "You get a confirmation and your approvers are notified straight away.",
          ],
          alt: "The Submit idea button at the end of the review step.",
          pane: [
            { shot: "s4-review", focus: "ready", label: "Ready to submit" },
            { shot: "s4-review", focus: "submit", label: "Submit idea", hold: 3000 },
          ],
        },
      ],
    },
    {
      id: "after", label: "After you submit", title: "After you submit", scene: "s15-after",
      topics: [{
        id: "track", scene: "s15-after", title: "Track it",
        points: [
          "Follow your idea from **Home** and your **Inbox**.",
          "If an approver needs more detail, it comes back to you as a correction. Update it and resubmit; the history is kept.",
          "Once approved, you complete a project charter and delivery begins.",
        ],
        alt: "Home with the idea listed, and the Inbox in the menu.",
        pane: [
          { shot: "home-draft", focus: "continuePanel", label: "Your ideas on Home" },
          { shot: "home-draft", focus: "inbox", label: "Updates in Inbox", hold: 3000 },
        ],
      }],
    },
  ],
};
