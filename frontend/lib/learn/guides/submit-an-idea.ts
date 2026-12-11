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
      id: "step-1", label: "Step 1 · Type", title: "Type and category", step: 1, scene: "b1",
      topics: [
        {
          id: "kaizen-or-project", scene: "s03-type", title: "Kaizen or Project",
          points: [
            "**Kaizen:** a quick, local improvement your team can try within the current process.",
            "**Project:** bigger work that needs a plan, investment or several teams.",
            "For a Project, also choose a project category: **Lean Six Sigma**, **Improvement Project** or **Capex Project**.",
          ],
          tip: "Choose by the shape of the work, not by how important it feels.",
          alt: "Step 1 of the form: Kaizen or Project, then the project category menu with its three options.",
          pane: [
            { shot: "s1-empty", focus: "typeSection", label: "Kaizen or Project?" },
            { shot: "s1-kaizen", focus: "kaizen", label: "Quick, local change" },
            { shot: "s1-project", focus: "project", label: "Plan, investment, teams" },
            { shot: "s1-projcat-open", focus: "projectCategoryMenu", label: "Three project categories", hold: 3000 },
          ],
        },
        {
          id: "categories", scene: "s04-cats", title: "The six categories",
          points: [
            "**Capacity:** more output from the same lines, through uptime, throughput and line balancing.",
            "**OPEX:** lower operating costs, such as maintenance, services, QC testing and service levels.",
            "**Material:** less raw and packing material, through better yield, recovery and less waste.",
            "**ESG / ENCON:** energy conservation, water, emissions and sustainability.",
            "**Productivity Excellence:** more output per person and per machine, through automation, quick changeovers, 5S and smarter sourcing.",
            "**Others:** anything that doesn't fit.",
          ],
          alt: "The category menu, scrolled from Capacity down to Others.",
          pane: [
            { shot: "s1-cat-top", focus: "categoryMenu", label: "Six categories", hold: 3000 },
            { shot: "s1-cat-bottom", focus: "categoryMenu", label: "Through to Others", hold: 3000 },
          ],
        },
        {
          id: "subcategory-and-guidance", scene: "s04-area", title: "Subcategory and guidance",
          points: [
            "Then pick a **subcategory**.",
            "This unlocks guidance: a title structure, the typical problem, a direction for your improvement actions and a suggested KPI.",
            "Empty fields in the next step are pre-filled with a starting point.",
          ],
          mistake: "Submitting the pre-filled text as it is. Treat it as a prompt and replace it with your own facts.",
          alt: "The subcategory menu, then the guidance panel that appears.",
          pane: [
            { shot: "s1-sub-open", focus: "subcategoryMenu", label: "Pick a subcategory" },
            { shot: "s1-guidance", focus: "guidance", label: "Guidance unlocks", hold: 3000 },
          ],
        },
      ],
    },
    {
      id: "step-2", label: "Step 2 · Details", title: "Idea details", step: 2, scene: "b2",
      topics: [
        {
          id: "title", scene: "s05-title", title: "Title",
          points: ["Give your idea a one-line title that names the process and the improvement."],
          alt: "The title field being typed.",
          pane: typing("s2-title", ["01", "03", "05", "07", "08"], "title", "Process + improvement"),
        },
        {
          id: "problem", scene: "s06-problem", title: "Problem statement (5W1H)",
          points: [
            "Describe the problem as it is today, using five W's and one H:",
            "**What** is happening · **When** it happens · **Where** · **Who** is affected · **Which** pattern or variant · **How** big the effect is.",
            "Write it so someone outside your team could verify it.",
          ],
          alt: "The 5W1H tip above the form, then the problem statement being typed.",
          pane: [
            { shot: "s2-empty", focus: "fiveW", label: "Cover 5W + 1H", hold: 3000 },
            ...typing("s2-problem", ["02", "04", "06", "08", "10"], "problem", "The problem today"),
          ],
        },
        {
          id: "improvement-actions", scene: "s06-actions", title: "Proposed improvement actions",
          points: ["List your **proposed improvement actions**: what should change, and why it is worth it."],
          alt: "The proposed improvement actions field being typed.",
          pane: typing("s2-business", ["02", "05", "08", "10"], "business", "What changes, and why"),
        },
        {
          id: "before-and-after", scene: "s07-measure", title: "Before and after",
          points: ["Set a measurable **baseline** and **target**, each with a unit, such as days, percent or kilograms."],
          alt: "The current state and target state being entered with their unit.",
          pane: [
            { shot: "s2-cur1", focus: "current", label: "Baseline", hold: 1200 },
            { shot: "s2-cur2", focus: "current", label: "Baseline + unit" },
            { shot: "s2-tgt1", focus: "target", label: "Target", hold: 1200 },
            { shot: "s2-tgt2", focus: "target", label: "Target, same unit" },
          ],
        },
      ],
    },
    {
      id: "step-3", label: "Step 3 · Impact", title: "Impact", step: 3, scene: "b3",
      topics: [
        {
          id: "sqdcp", scene: "s08-impact", title: "Areas it improves",
          points: [
            "Select every area your idea improves: **Safety** (including sustainability), **Quality**, **Delivery**, **Cost** and **People Productivity** (resources, standardization, capabilities and loss).",
            "Pick at least one.",
            "Then use **Comments** to say how your idea improves them.",
          ],
          tip: "Most ideas touch two or three areas.",
          alt: "The five impact tiles with Quality, Delivery and People Productivity ticked, then the comments box being typed.",
          pane: [
            { shot: "s3-empty", focus: "impactSet", label: "Pick at least one" },
            { shot: "s3-impact-quality", focus: "impactSet", label: "Quality", hold: 1100 },
            { shot: "s3-impact-delivery", focus: "impactSet", label: "Delivery", hold: 1100 },
            { shot: "s3-impact-productivity", focus: "impactSet", label: "People Productivity" },
            ...typing("s3-icomment", ["01", "03", "05"], "impactComment", "How it improves them"),
          ],
        },
        {
          id: "financials", scene: "s09-finance", title: "Financial estimate",
          points: [
            "If you can, add a financial estimate. **Annual saving** and **cost avoidance** are yearly benefits; **investment** is the total cost to put the idea in place.",
            "TRANSPIRE converts them to US dollars and works out the payback for you.",
            "Use **Comments** to explain how you arrived at the figures.",
          ],
          tip: "Rough, honest numbers beat none. If they're unknown, leave them blank.",
          alt: "Annual saving, cost avoidance and investment being entered, the payback result, then the comments box.",
          pane: [
            { shot: "s3-saving", focus: "saving", label: "Annual saving" },
            { shot: "s3-avoid", focus: "avoidance", label: "Cost avoidance" },
            { shot: "s3-invest", focus: "investment", label: "Investment" },
            { shot: "s3-invest", focus: "payback", label: "Payback, worked out" },
            ...typing("s3-fcomment", ["01", "03", "05"], "financialComment", "How you got the figures"),
          ],
        },
        {
          id: "evidence", scene: "s10-attach", title: "Evidence",
          points: ["Attach your evidence, such as photos, calculations or reports.", "PDFs and images are supported."],
          alt: "The supporting documents area, before and after a photo and a PDF are attached.",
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
            { shot: "home-draft2", focus: "draftRow", label: "Resume from Home", hold: 3000 },
          ],
        },
      ],
    },
    {
      id: "step-4", label: "Step 4 · Review", title: "Review and submit", step: 4, scene: "b4",
      topics: [
        {
          id: "review", scene: "s12-review", title: "Review",
          points: ["Everything you entered is laid out in one place.", "Spot something to fix? **Edit** jumps straight back to that step."],
          alt: "The review step, with an Edit button highlighted.",
          pane: [
            { shot: "s4-review", focus: "reviewType", label: "Check each part" },
            { shot: "s4-review", focus: "reviewDetails", label: "Your story" },
            { shot: "s4-review", focus: "reviewImpact", label: "Impact and comments" },
            { shot: "s4-review", focus: "edit1", label: "Edit jumps back" },
          ],
        },
        {
          id: "approval-route", scene: "s13-route", title: "Approval route",
          points: ["Before you submit, see the exact approval route: each stage, who approves it and the target time."],
          alt: "The approval route panel listing each stage and its approver.",
          pane: [{ shot: "s4-review", focus: "route", label: "Who will approve it", hold: 3400 }],
        },
        {
          id: "submit", scene: "s14-submit", title: "Submit",
          points: [
            "When it reads well to someone outside your team, choose **Submit idea**.",
            "You get a confirmation and your approvers are notified straight away.",
          ],
          alt: "The Ready to submit banner, then the Submit idea button.",
          pane: [
            { shot: "s4-review", focus: "ready", label: "Ready to submit" },
            { shot: "s4-review", focus: "submit", label: "Submit idea", hold: 3000 },
          ],
        },
      ],
    },
    {
      id: "after", label: "After you submit", title: "After you submit", scene: "b5",
      topics: [
        {
          id: "track", scene: "s15-track", title: "Track it",
          points: [
            "On **Home**, your idea shows with its current status.",
            "Your **Inbox** lists every update: when it moves forward, and when an approver needs something from you.",
          ],
          alt: "Home with the idea and its status, then the Inbox.",
          pane: [
            { shot: "t-home-view", focus: "ideaRow", label: "Your idea on Home" },
            { shot: "t-inbox-view", focus: "underApproval", label: "Under approval" },
            { shot: "t-inbox-view", focus: "ideaRow", label: "Where it is now", hold: 3000 },
          ],
        },
        {
          id: "correction", scene: "s15-correct", title: "Correct it",
          points: [
            "If an approver needs more detail, the idea comes back to you as a **correction**.",
            "The approver's note is shown at the top. Update the idea, then choose **Resubmit correction**.",
            "The full history is kept.",
          ],
          alt: "The correction in the Inbox, the approver's note on the idea, and the Resubmit correction button on the form.",
          pane: [
            { shot: "x-inbox", focus: "needsCorrection", label: "Needs correction" },
            { shot: "x-idea", focus: "banner", label: "What the approver asked" },
            { shot: "x-form", focus: "changesRequested", label: "Update the idea" },
            { shot: "x-form", focus: "resubmit", label: "Resubmit correction" },
            { shot: "x-form", focus: "history", label: "Full history", hold: 3000 },
          ],
        },
        {
          id: "after-approval", scene: "s15-after", title: "After approval",
          points: ["Once every stage approves, you complete a project charter, and delivery begins."],
          alt: "The idea page, showing approval, then the charter, then the project.",
          pane: [{ shot: "x-idea", focus: "journey", label: "Approval → Charter → Project", hold: 3400 }],
        },
      ],
    },
  ],
};
