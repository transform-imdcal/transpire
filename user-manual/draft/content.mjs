// Contributor manual: draft content. Figures name a captured screen and callouts by on-screen text.
// A callout match is "text" or "kind:text" (kind = heading|button|link|nav|tab|label|field|chip).

export const META = {
  title: "User Manual",
  edition: "For Contributors",
  sub: "Everything you need to share, submit and follow your improvement ideas",
  version: "Draft 0.1 · December 2026",
};

// Full contents. `draft: true` marks sections written in this draft.
export const CONTENTS = [
  ["1", "Getting started", [["1.1", "Sign in", 1], ["1.2", "Find your way around", 1], ["1.3", "Your Home page", 1]]],
  ["2", "Submitting an idea", [["2.1", "Before you start", 1], ["2.2", "Step 1: Impact & type", 1], ["2.3", "Step 2: Idea details", 1], ["2.4", "Step 3: Value", 1], ["2.5", "Step 4: Review & submit", 1], ["2.6", "Drafts: save, resume, delete", 1], ["2.7", "Help while you write", 1]]],
  ["3", "Following your idea", [["3.1", "The idea page", 1], ["3.2", "Where your idea is: statuses", 1], ["3.3", "How approval works", 1], ["3.4", "Review comments", 0], ["3.5", "When an idea is sent back", 0], ["3.6", "When an idea is rejected", 0], ["3.7", "Withdrawing an idea", 0], ["3.8", "Your Inbox", 1]]],
  ["4", "Endorsements and teams", [["4.1", "Ask colleagues to endorse", 0], ["4.2", "Answer an endorsement request", 0], ["4.3", "Join an idea’s team", 0]]],
  ["5", "The Idea Bank", [["5.1", "Search and filter", 0], ["5.2", "What you can see", 0]]],
  ["6", "Charters and projects", [["6.1", "Your charter", 0], ["6.2", "The project workspace", 0], ["6.3", "Milestones and actions", 0], ["6.4", "Benefits and LOS", 0]]],
  ["7", "Recognition", [["7.1", "The leaderboard", 1], ["7.2", "Your contribution", 0]]],
  ["8", "Your profile and settings", [["8.1", "Your profile", 0], ["8.2", "Settings and email notifications", 0], ["8.3", "Activity", 0], ["8.4", "Preview as colleague", 0]]],
  ["9", "Help", [["9.1", "Learning Center and tours", 0], ["9.2", "Questions people ask", 0], ["9.3", "Glossary", 0]]],
];

// Sections in this draft. Blocks: p (paragraph), fig, tip, note, steps (ordered list), table.
export const SECTIONS = [
  { id: "1.1", h: "Sign in", blocks: [
    { p: "Open TRANSPIRE from the link your organisation shared. Sign in with your work email and password, or press <b>Continue with Microsoft</b> if your organisation uses Microsoft sign-in." },
    { fig: "sign-in", cap: "The sign-in page", marks: [["label:Work email", "Your work email"], ["Forgot password?", "Reset your password by email"], ["Keep me signed in", "Stay signed in on your own device only"], ["button:Sign in", "Sign in"], ["Continue with Microsoft", "Microsoft sign-in, where your organisation has it"]] },
    { tip: "Use “Keep me signed in” only on a computer that is yours. On a shared computer, sign out when you finish." },
  ]},
  { id: "1.2", h: "Find your way around", blocks: [
    { p: "The menu on the left is the same on every page. On a phone it folds into the ☰ button at the top." },
    { fig: "home-usermenu", cap: "The menu and your account menu", crop: [0, 900], marks: [["Submit an idea", "Start a new idea from any page"], ["nav:Home", "Home: your ideas and what needs you"], ["nav:Idea Bank", "Idea Bank: ideas shared across the organisation"], ["nav:Charters", "Charters you are part of"], ["nav:Projects", "Projects you are part of"], ["nav:Leaderboard", "Leaderboard for the financial year"], ["nav:Inbox", "Inbox: requests and ideas in approval"], ["nav:Learning Center", "Learning Center: guides and videos"], ["Edit profile", "Your account menu: profile, activity, tour, sign out"]] },
    { p: "The sun and moon buttons at the top right switch between light and dark mode." },
  ]},
  { id: "1.3", h: "Your Home page", blocks: [
    { p: "Home shows what needs you next, then all your ideas with where each one is and what to do." },
    { fig: "home", cap: "Home", crop: [300, 1000], marks: [["heading:Continue where you left off", "Drafts to finish and ideas sent back to you"], ["Resume draft", "Pick up a draft where you left it"], ["button:Delete", "Delete a draft you no longer need"], ["heading:My ideas", "Every idea you have submitted"], ["Track approval", "The next step for each idea"]] },
    { fig: "home", cap: "Across the organisation", crop: [950, 1815], marks: [["heading:Across the organisation", "Ideas across the organisation this financial year"], ["field:All sites", "Filter by site"], ["field:FY 2026", "Choose the financial year (April to March)"], ["Full leaderboard", "Open the full leaderboard"]] },
  ]},

  { id: "2.1", h: "Before you start", blocks: [
    { p: "An idea takes about ten minutes. TRANSPIRE saves it as a draft, so you can stop and come back. Have these ready:" },
    { steps: ["What happens today, with a number if you have one: how often, how long, how many.", "What you would change, and the result you expect.", "A rough saving, cost avoided or investment, if you know them. Leave them blank if you don’t.", "Any photos, data or files that support it."] },
    { p: "Press <b>Submit an idea</b> in the menu or on Home. The form has four steps." },
  ]},
  { id: "2.2", h: "Step 1: Impact & type", blocks: [
    { p: "Say what the idea improves, where it happens, and whether it is a Kaizen or a Project. The categories you can pick depend on the pillars you choose." },
    { fig: "submit-step1", cap: "Step 1, Impact & type", marks: [["heading:Which SQDCP pillars", "Pick every pillar it improves: Safety, Quality, Delivery, Cost, People"], ["heading:Where does it happen?", "Site and department, filled from your HR record"], ["button:Kaizen", "Kaizen: a quick, local fix your team can try now"], ["button:Project", "Project: needs a plan, investment or several teams"], ["heading:Area of improvement", "Category, then subcategory"], ["button:Save draft", "Save draft keeps your work"], ["Continue to", "Go to step 2"]] },
    { tip: "Choose by the size of the change, not by how good the idea is. Small ideas are welcome." },
  ]},
  { id: "2.3", h: "Step 2: Idea details", blocks: [
    { p: "This is what approvers read first. Be specific and use numbers." },
    { fig: "submit-step2", cap: "Step 2, Idea details", marks: [["label:Idea title", "A short title that says the outcome"], ["label:Problem statement", "What happens today: what, when, where, who, how"], ["label:Proposed improvement actions", "What should change, and why it is worth it"], ["label:What are you measuring?", "The figure you will compare before and after"], ["label:Current state", "Today’s value and its unit"], ["label:Target state", "The value you aim for, in the same unit"]] },
    { tip: "“About 1 in 5 batches” is clearer than “often”. “45 minutes per batch” is clearer than “slow”." },
  ]},
  { id: "2.4", h: "Step 3: Value", blocks: [
    { p: "Estimate what the idea is worth and add any evidence. Amounts are yearly, in your currency. TRANSPIRE shows the payback for you." },
    { fig: "submit-step3", cap: "Step 3, Value", marks: [["label:Currency", "The currency of your figures"], ["label:Annual saving", "Yearly saving"], ["label:Annual cost avoidance", "Yearly cost avoided"], ["label:Investment required", "One-off investment, including recurring costs"], [[330, 530, 1185, 74], "Payback, worked out for you"], ["label:Comments", "How you arrived at the figures"], ["heading:Supporting documents", "Drop photos, calculations or reports here"]] },
    { note: "Who can see your figures depends on your workspace. In the Idea Bank, colleagues may see the idea without its financial estimates." },
  ]},
  { id: "2.5", h: "Step 4: Review & submit", blocks: [
    { p: "Check everything on one page. <b>Edit</b> on any section takes you back to that step. The approval route shows who will review the idea and their target time." },
    { fig: "submit-step4", cap: "Step 4, Review & submit", marks: [[[313, 213, 1223, 76], "Green means nothing required is missing"], ["button:Edit", "Edit any section"], ["heading:Who will approve it", "The approval route and target times"], [[491, 2128, 351, 34], "Your idea’s reference number"], ["button:Submit idea", "Send it for approval"]] },
    { p: "Press <b>Submit idea</b>. The idea gets its reference number and moves to <b>In approval</b>. You can follow it from Home or your Inbox." },
  ]},
  { id: "2.6", h: "Drafts: save, resume, delete", blocks: [
    { steps: ["Press <b>Save draft</b> at the bottom of any step. You can leave the page at any time.", "Your draft appears on Home under <b>Continue where you left off</b>.", "Press <b>Resume draft</b> to carry on from the step you saved.", "Press <b>Delete</b> to remove a draft you no longer need. Submitted ideas can’t be deleted."] },
    { fig: "home", cap: "A draft on Home", crop: [330, 470], marks: [["Resume draft", "Carry on from where you stopped"], ["button:Delete", "Remove the draft"]] },
  ]},
  { id: "2.7", h: "Help while you write", blocks: [
    { p: "Press <b>How to submit</b> at the top of the form to replay the tour or watch the video. The tour opens by itself the first time you use the form." },
    { fig: "submit-howto-menu", cap: "The How to submit menu", crop: [0, 420], marks: [["button:How to submit", "Open the help menu"], ["button:Replay the tour", "Walk through each part of the form again"], ["button:Watch the video", "Watch the five-minute video"]] },
  ]},

  { id: "3.1", h: "The idea page", blocks: [
    { p: "Open an idea from Home, your Inbox or the Idea Bank. The page shows everything about it, with the latest decisions at the bottom." },
    { fig: "idea-mine-approval", cap: "Your idea while it is in approval", crop: [0, 1300], marks: [["link:Approval", "Where the idea is in its life cycle"], ["Withdraw", "Withdraw the idea while it is in approval"], ["heading:Team", "The owner and team members"], ["heading:Endorsements", "Colleagues who back the idea"], ["Request endorsements", "Ask more colleagues to endorse it"], ["heading:Details", "Pillars, comments, category, site, department"]] },
    { fig: "idea-mine-approval", cap: "Approval route and review comments", crop: [1280, 2467], marks: [["heading:Approval route and decisions", "Each approval stage and its decision"], ["heading:Review comments", "Questions from approvers, and your replies"], ["button:Reply", "Reply to a comment"], ["Post comment", "Add a comment of your own"]] },
  ]},
  { id: "3.2", h: "Where your idea is: statuses", blocks: [
    { table: [["Status", "What it means", "What you do"],
      ["Draft", "Saved but not submitted. Only you can see it.", "Resume it from Home, or delete it."],
      ["In approval", "Approvers are reviewing it, stage by stage.", "Follow it. Reply to any review comments."],
      ["Needs correction", "An approver sent it back with a question.", "Press Edit and resubmit, change what was asked, and send it again."],
      ["Rejected", "Approval ended without going ahead.", "Press See why to read the reason."],
      ["Approved", "Every stage approved it.", "For a project, the charter comes next."],
      ["Charter", "The project charter is being written or reviewed.", "If you are on the team, help complete it."],
      ["In delivery", "The project is running.", "Track milestones and benefits."],
      ["Withdrawn", "You withdrew it.", "Nothing. It no longer counts."]] },
  ]},
  { id: "3.3", h: "How approval works", blocks: [
    { p: "When you submit, TRANSPIRE sends the idea through your workspace’s approval route. You don’t pick the approvers." },
    { steps: [
      "The route has several <b>stages</b>. Some run at the same time, others wait for the one before.",
      "<b>Your reporting manager</b> and <b>head of department</b> come from the HR directory, so the idea reaches the right people even when they change.",
      "Some stages go to a <b>group</b>, such as the OE team or Finance. Any one member of the group can decide.",
      "Each stage has a <b>target time</b>. Approvers get reminders when it is close.",
      "At each stage the approver can <b>approve</b>, <b>send it back</b> to you for correction, or <b>reject</b> it. Sending back and rejecting always come with a reason.",
    ] },
    { fig: "idea-mine-approval", cap: "The approval route on your idea", crop: [1440, 1820], marks: [["heading:Approval route and decisions", "Pending stages are with approvers now. Upcoming ones come next."]] },
    { note: "You may sometimes be an approver yourself, for example for someone you manage. Ideas waiting for you appear in your Inbox under <b>Assigned to you</b>." },
  ]},
  { id: "3.8", h: "Your Inbox", blocks: [
    { p: "The Inbox collects everything that needs you, and every idea of yours that is in approval." },
    { fig: "inbox", cap: "The Inbox", crop: [0, 600], marks: [["0 Assigned to you", "Ideas waiting for your decision as an approver"], ["Needs correction", "Ideas sent back to you"], ["heading:Endorsements asked of you", "Colleagues asking you to back their idea"], ["button:Endorse", "Endorse straight from the Inbox"], ["heading:Your ideas under approval", "Your ideas and the stage each one is at"]] },
  ]},
  { id: "7.1", h: "The leaderboard", blocks: [
    { p: "The leaderboard ranks people and sites by ideas implemented, then by ideas approved. It follows the financial year, April to March." },
    { fig: "leaderboard", cap: "The leaderboard", crop: [0, 640], marks: [["button:FY 2026", "Choose the financial year"], ["button:Q1", "Look at one quarter"], ["button:Kaizen", "Kaizen, projects or all ideas"], ["heading:People", "People ranking"], ["heading:Sites", "Site ranking"]] },
    { note: "Drafts, withdrawn and rejected ideas don’t count. An idea counts in the quarter it was submitted, for its owner and their site." },
  ]},
];
