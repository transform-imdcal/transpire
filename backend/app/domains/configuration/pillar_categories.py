"""Starter categories for the Safety, Quality, Delivery and People pillars of SQDCP.

The URS catalogue (``urs_templates.py``) covers the Cost pillar. These follow the same
shape (a category with sub-categories carrying a title template, a typical problem, the
usual improvement actions, a KPI and the areas involved), so the submission form can offer
the same guidance whichever pillar a contributor picks.

Each category records its pillar in ``ConfigurationItem.guidance["pillar"]`` using the
impact keys ideas already store: safety, quality, delivery, cost, productivity (People).
"""

COST_PILLAR = "cost"
PILLARS: dict[str, str] = {
    "safety": "Safety",
    "quality": "Quality",
    "delivery": "Delivery",
    "cost": "Cost",
    "productivity": "People",
}


def _sub(name: str, title: str, problem: str, solution: str, kpi: str, area: str) -> dict:
    return {
        "name": name,
        "titleTemplate": title,
        "problem": problem,
        "solution": solution,
        "kpi": kpi,
        "area": area,
    }


PILLAR_CATEGORIES: list[dict[str, object]] = [
    # ---------------------------------------------------------------- Safety
    {
        "name": "Process Safety",
        "pillar": "safety",
        "subs": [
            _sub(
                "Hazard Elimination / HAZOP Action Closure",
                "Eliminate [Hazard] at [Process/Equipment] and close [X] open HAZOP actions",
                "Identified process hazards and overdue HAZOP recommendations leave a credible risk of fire, release or runaway reaction",
                "Engineer out the hazard where possible, add interlocks or relief, and close HAZOP actions with verified evidence",
                "Open HAZOP actions / Risk priority number / Process safety incidents",
                "Production / Process Engineering / EHS",
            ),
            _sub(
                "Runaway Reaction Prevention",
                "Prevent thermal runaway in [Reactor/Step] by [Control measure]",
                "Exothermic steps rely on manual control, with temperature excursions recorded during dosing or cooling failure",
                "Calorimetry study, dosing-rate interlock on temperature, independent high-temperature trip and emergency quench",
                "Temperature excursions per batch / Interlock availability %",
                "Reactor / Synthesis Area / Process Engineering",
            ),
            _sub(
                "Flammable Solvent Handling",
                "Reduce fire risk in [Area] during solvent transfer of [Solvent]",
                "Open or splash transfers, missing earthing and vapour release create ignition and exposure risk",
                "Closed-loop transfer, earthing and bonding checks, nitrogen blanketing and vapour recovery",
                "Solvent near-misses / Earthing compliance % / LEL alarms",
                "Solvent Storage / Production / EHS",
            ),
            _sub(
                "Pressure System Integrity",
                "Improve integrity of [Pressure system] to zero overdue inspections",
                "Overdue inspection of vessels, relief valves and pressure lines, with no tracking of safe operating limits",
                "Risk-based inspection plan, relief valve test schedule and a register of safe operating limits",
                "Overdue inspections / Relief valve test compliance %",
                "Maintenance / Utilities / EHS",
            ),
        ],
    },
    {
        "name": "Occupational Health & Safety",
        "pillar": "safety",
        "subs": [
            _sub(
                "Near-Miss and Unsafe Act Reduction",
                "Reduce unsafe acts in [Area] from [X] to [Y] per month",
                "Recurring unsafe acts and near-misses show controls are not followed or not practical on the floor",
                "Behaviour-based safety observations, root cause of the top unsafe acts, and redesign of the task or control",
                "Unsafe acts per month / Near-miss reporting rate / LTIFR",
                "All Departments / EHS",
            ),
            _sub(
                "Ergonomics / Manual Handling",
                "Eliminate manual lifting of [Load] at [Workstation]",
                "Operators lift, push or pull heavy loads causing strain, fatigue and musculoskeletal complaints",
                "Lifting aids, vacuum or drum handling equipment, workstation height redesign and job rotation",
                "Manual lifts per shift / Ergonomic risk score / First-aid cases",
                "Production / Warehouse / Dispatch",
            ),
            _sub(
                "Machine Guarding & LOTO",
                "Achieve 100% guarding and LOTO compliance on [Equipment]",
                "Exposed moving parts or incomplete isolation during maintenance put people at risk of injury",
                "Fixed guards with interlocks, equipment-specific LOTO procedures, isolation points labelled and audited",
                "LOTO audit score % / Guarding gaps / Injuries",
                "Maintenance / Production",
            ),
            _sub(
                "Chemical Exposure Control",
                "Reduce exposure to [Chemical] in [Area] below [OEL]",
                "Operators are exposed to dust, vapour or potent compounds during charging, sampling or cleaning",
                "Closed charging systems, local exhaust ventilation, containment for potent APIs and exposure monitoring",
                "Exposure level vs OEL / PPE dependence / Health surveillance findings",
                "Production / QC Laboratory / EHS",
            ),
            _sub(
                "PPE and Safe Access",
                "Improve safe access and PPE compliance at [Location]",
                "Work at height, slippery floors or missing PPE lead to slips, trips and falls",
                "Fixed platforms and ladders, anti-skid flooring, PPE stations at point of use and visual standards",
                "PPE compliance % / Slips, trips and falls",
                "All Departments / EHS",
            ),
        ],
    },
    {
        "name": "Environment & Emergency Preparedness",
        "pillar": "safety",
        "subs": [
            _sub(
                "Spill and Leak Prevention",
                "Prevent spills of [Material] at [Location]",
                "Leaks from pumps, flanges and drums contaminate floors and drains and need clean-up",
                "Secondary containment, leak detection, gasket standards and spill kits at point of use",
                "Spills per month / Leak points identified and closed",
                "Production / Tank Farm / Warehouse",
            ),
            _sub(
                "Emergency Response Readiness",
                "Cut emergency response time at [Site] from [X] min to [Y] min",
                "Drills show slow evacuation, unclear roles or equipment not ready for use",
                "Updated emergency plan, role cards, drill schedule with debriefs and equipment readiness checks",
                "Evacuation time (min) / Drill findings closed %",
                "EHS / Security / All Departments",
            ),
            _sub(
                "Fire Protection Reliability",
                "Improve availability of fire protection systems in [Area] to [X]%",
                "Hydrant, sprinkler or detection systems found impaired during inspection",
                "Impairment management, preventive maintenance of fire systems and weekly checks",
                "Fire system availability % / Impairments open",
                "EHS / Utilities / Maintenance",
            ),
        ],
    },
    # ---------------------------------------------------------------- Quality
    {
        "name": "Product Quality",
        "pillar": "quality",
        "subs": [
            _sub(
                "Right First Time (RFT) Improvement",
                "Improve RFT of [Product/Step] from [X]% to [Y]%",
                "Batches need rework, reprocessing or re-testing before release",
                "Identify the critical process parameters behind failures, tighten control and standardise the method",
                "RFT % / Rework batches / Reprocessing cost",
                "Production / QA / Process Engineering",
            ),
            _sub(
                "OOS / OOT Reduction",
                "Reduce OOS results for [Product/Test] from [X] to [Y] per quarter",
                "Out-of-specification and out-of-trend results trigger investigations and delay release",
                "Trend analysis, root cause of recurring failures, method robustness and process control improvements",
                "OOS per quarter / Investigation cycle time (days)",
                "QC Laboratory / QA / Production",
            ),
            _sub(
                "Impurity Profile Improvement",
                "Reduce [Impurity] in [Product] from [X]% to [Y]%",
                "Impurity levels close to the limit increase rejection risk and purification effort",
                "Study formation route, adjust reaction or work-up conditions and add an in-process control",
                "Impurity level % / Batches near limit",
                "R&D / Process Engineering / QC",
            ),
            _sub(
                "Batch Yield Consistency",
                "Reduce yield variation of [Product] to within ±[X]%",
                "Yield varies widely between batches, indicating an unstable process",
                "Statistical process control on key steps, standardised charging and end-point determination",
                "Yield standard deviation / Cpk",
                "Production / Process Engineering",
            ),
        ],
    },
    {
        "name": "Compliance & Documentation",
        "pillar": "quality",
        "subs": [
            _sub(
                "Deviation Reduction",
                "Reduce deviations in [Area] from [X] to [Y] per month",
                "Frequent deviations point to unclear procedures, human error or equipment issues",
                "Pareto of deviation causes, error-proofing, procedure simplification and targeted training",
                "Deviations per month / Repeat deviations %",
                "Production / QA / Engineering",
            ),
            _sub(
                "CAPA Effectiveness",
                "Improve CAPA effectiveness from [X]% to [Y]% with on-time closure",
                "CAPAs close late or the same problems recur after closure",
                "Better root cause analysis, measurable effectiveness checks and CAPA ownership reviews",
                "CAPA on-time closure % / Recurrence rate",
                "QA / All Departments",
            ),
            _sub(
                "Data Integrity / ALCOA+",
                "Close data integrity gaps in [System/Area]",
                "Paper or system records are incomplete, unattributable or editable without audit trail",
                "Audit trail review, access controls, electronic records and good documentation practice training",
                "Data integrity observations / Audit trail review compliance %",
                "QC Laboratory / QA / IT",
            ),
            _sub(
                "Audit Readiness",
                "Reduce audit observations in [Area] from [X] to [Y]",
                "Customer or regulatory audits raise repeat observations",
                "Self-inspection programme, observation tracker and readiness walk-throughs",
                "Audit observations / Repeat observations",
                "QA / All Departments",
            ),
        ],
    },
    {
        "name": "Customer Quality",
        "pillar": "quality",
        "subs": [
            _sub(
                "Customer Complaint Reduction",
                "Reduce customer complaints for [Product] from [X] to [Y] per year",
                "Complaints about quality, packing or documentation affect customer trust",
                "Complaint trend review, root cause with the customer, and corrective actions at source",
                "Complaints per year / Complaint closure time",
                "QA / Customer Service / Production",
            ),
            _sub(
                "Packing & Labelling Errors",
                "Eliminate labelling errors on [Product/Line]",
                "Wrong or unclear labels and packing defects reach dispatch or the customer",
                "Label reconciliation, barcode verification and line clearance checks",
                "Labelling errors / Packing defects per 1,000 units",
                "Packing Line / Dispatch / QA",
            ),
            _sub(
                "Supplier Quality",
                "Improve incoming material acceptance for [Material] from [X]% to [Y]%",
                "Incoming materials fail testing or vary in quality, disrupting production",
                "Supplier scorecards, joint improvement plans and specification alignment",
                "Incoming rejection % / Supplier quality score",
                "Procurement / QC / QA",
            ),
        ],
    },
    # ---------------------------------------------------------------- Delivery
    {
        "name": "Lead Time & Flow",
        "pillar": "delivery",
        "subs": [
            _sub(
                "Batch Cycle Time Reduction",
                "Reduce batch cycle time of [Product] from [X] hrs to [Y] hrs",
                "Long cycle times limit output and delay customer orders",
                "Map the batch, remove waiting and non-value-add steps, and run activities in parallel where safe",
                "Batch cycle time (hrs) / Batches per month",
                "Production / Process Engineering",
            ),
            _sub(
                "QC Release Lead Time",
                "Reduce QC release time from [X] days to [Y] days",
                "Material waits for testing and review before release, delaying dispatch",
                "Prioritised testing queue, parallel review, analyst load balancing and faster documentation review",
                "QC release time (days) / Samples pending",
                "QC Laboratory / QA",
            ),
            _sub(
                "Changeover & Cleaning Time",
                "Reduce equipment cleaning and changeover time from [X] hrs to [Y] hrs",
                "Long cleaning and changeover between products reduces available production time",
                "SMED analysis, validated faster cleaning methods and pre-staging of materials and tools",
                "Changeover time (hrs) / Cleaning cycles per month",
                "Production / QA / Maintenance",
            ),
            _sub(
                "Order-to-Dispatch Lead Time",
                "Reduce order-to-dispatch time from [X] days to [Y] days",
                "Orders take too long to move from confirmation to dispatch",
                "Value stream map of order flow, remove handoff delays and align planning with release",
                "Order-to-dispatch (days) / Orders delayed",
                "Planning / Dispatch / Customer Service",
            ),
        ],
    },
    {
        "name": "Schedule Adherence & OTIF",
        "pillar": "delivery",
        "subs": [
            _sub(
                "On-Time In-Full (OTIF) Improvement",
                "Improve OTIF for [Customer/Product] from [X]% to [Y]%",
                "Orders ship late or incomplete, affecting customer commitments",
                "Root cause of misses, buffer planning for critical items and a daily delivery review",
                "OTIF % / Late orders",
                "Planning / Production / Dispatch",
            ),
            _sub(
                "Production Plan Adherence",
                "Improve plan adherence of [Area] from [X]% to [Y]%",
                "Production frequently deviates from the plan due to shortages, breakdowns or priority changes",
                "Frozen planning window, material readiness checks and a daily tier meeting",
                "Plan adherence % / Schedule changes per week",
                "Planning / Production",
            ),
            _sub(
                "Material Availability",
                "Eliminate stock-outs of [Material] affecting production",
                "Production stops or is rescheduled because materials are not available",
                "Reorder points based on consumption, supplier lead-time tracking and safety stock for critical items",
                "Stock-outs per month / Production hours lost",
                "Procurement / Stores / Planning",
            ),
        ],
    },
    {
        "name": "Logistics & Dispatch",
        "pillar": "delivery",
        "subs": [
            _sub(
                "Dispatch Turnaround",
                "Reduce vehicle turnaround at [Dock] from [X] hrs to [Y] hrs",
                "Vehicles wait long for loading, documents or clearance",
                "Dock scheduling, pre-staging of goods and documentation ready before arrival",
                "Vehicle turnaround (hrs) / Detention charges",
                "Dispatch / Logistics / Security",
            ),
            _sub(
                "Warehouse Picking Accuracy",
                "Improve picking accuracy from [X]% to [Y]%",
                "Wrong or short picks cause re-work and delivery errors",
                "Location labelling, FEFO picking rules and scanning at pick",
                "Picking accuracy % / Mis-shipments",
                "Warehouse / Dispatch",
            ),
            _sub(
                "Export Documentation Delays",
                "Reduce export documentation errors and delays for [Market]",
                "Shipments are held due to incorrect or late documentation",
                "Document checklists, templates per market and early review with the forwarder",
                "Documentation errors / Shipments held",
                "Logistics / Customer Service / Finance",
            ),
        ],
    },
    # ---------------------------------------------------------------- People
    {
        "name": "Skills & Capability",
        "pillar": "productivity",
        "subs": [
            _sub(
                "Multi-skilling / Skill Matrix",
                "Increase multi-skilled operators in [Area] from [X] to [Y]",
                "Too few people can run critical operations, creating dependency and overtime",
                "Skill matrix, structured on-the-job training and certification for critical tasks",
                "Multi-skilled operators / Skill matrix coverage %",
                "Production / HR / Training",
            ),
            _sub(
                "Training Effectiveness",
                "Improve training effectiveness for [Topic] from [X]% to [Y]%",
                "Training is delivered but errors and deviations show it is not applied",
                "Practical training with assessment, refresher cycles and on-the-floor verification",
                "Post-training assessment score / Errors linked to training",
                "HR / Training / QA",
            ),
            _sub(
                "Standard Work & SOP Simplification",
                "Simplify SOPs for [Process] and standardise work across shifts",
                "Long or unclear SOPs lead to different methods across shifts and people",
                "Visual SOPs, one-point lessons and standard work for key tasks",
                "SOP-related errors / Shift-to-shift variation",
                "Production / QA",
            ),
        ],
    },
    {
        "name": "Engagement & Well-being",
        "pillar": "productivity",
        "subs": [
            _sub(
                "Employee Suggestion & Kaizen Participation",
                "Increase kaizen participation in [Department] from [X]% to [Y]%",
                "Few employees contribute improvement ideas, limiting continuous improvement",
                "Simple idea capture, quick feedback, recognition and team kaizen events",
                "Participation % / Ideas per employee",
                "All Departments / OE",
            ),
            _sub(
                "Attrition & Absenteeism",
                "Reduce absenteeism in [Area] from [X]% to [Y]%",
                "High absenteeism or attrition disrupts shift staffing and knowledge retention",
                "Root cause through stay interviews, shift pattern review and recognition practices",
                "Absenteeism % / Attrition %",
                "HR / Production",
            ),
            _sub(
                "Workplace Amenities & Well-being",
                "Improve [Amenity] for employees at [Location]",
                "Rest areas, canteen, transport or hygiene facilities affect comfort and morale",
                "Employee survey, prioritised improvements and regular facility audits",
                "Engagement score / Facility complaints",
                "Administration / HR",
            ),
        ],
    },
    {
        "name": "Workforce Productivity",
        "pillar": "productivity",
        "subs": [
            _sub(
                "Manpower Optimisation",
                "Optimise manpower in [Area] from [X] to [Y] people per shift",
                "Manpower is not matched to workload, causing idle time in some places and overload in others",
                "Workload study, rebalancing of roles and flexible deployment across areas",
                "Output per person / Overtime hours",
                "Production / Industrial Engineering / HR",
            ),
            _sub(
                "Overtime Reduction",
                "Reduce overtime in [Department] from [X] hrs to [Y] hrs per month",
                "Regular overtime raises cost and fatigue",
                "Identify overtime drivers, plan workload and cross-train to cover peaks",
                "Overtime hours per month / Overtime cost",
                "HR / Production / Maintenance",
            ),
            _sub(
                "Administrative Workload Reduction",
                "Reduce time spent on [Report/Task] from [X] hrs to [Y] hrs per week",
                "People spend significant time on manual reports, approvals and data entry",
                "Digitise forms, automate reports and remove approvals that add no value",
                "Hours saved per week / Manual reports eliminated",
                "Administration / IT / All Departments",
            ),
        ],
    },
]
