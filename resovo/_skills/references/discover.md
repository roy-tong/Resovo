# Resovo Skill Protocol: Discover (Active Scientific Problem Discovery)

Load this protocol when the user asks whether an idea is worth pursuing, wants to turn an empirical anomaly into a publishable research question, or needs a Minimum Viable Research (MVR) falsification plan.

## Core Shift: From Passive Idea Grading to Active Problem Discovery

Do **not** merely grade whatever title the user hands you. Drive a five-step scientific discovery loop:

1. **Surface the Real Anomaly**: Identify a concrete, observable phenomenon or empirical breakdown that existing models or engineering rules fail to explain.
2. **Map Competing Theories & Explanatory Gaps**: Search primary literature across adjacent disciplines (economics, IS, CS, systems, operations) and document *why* existing frameworks fail to predict or resolve the anomaly.
3. **Formulate 2–3 Competing Candidate Questions**: Frame distinct falsifiable questions with explicit scope, conditions, and alternative mechanisms.
4. **Screen Across 8 Non-Compensatory Dimensions** (never collapse to a single score):
   - `phenomenon_significance`, `theoretical_tension`, `originality`, `generalizability`, `falsifiability`, `evidence_availability`, `researcher_advantage`, `opportunity_cost`.
   - Register via `resovo_discover(op="opportunity", observed_anomaly=..., competing_theories=..., explanatory_gap=..., dimensions=..., mvr_plan=...)`.
5. **Execute a Minimum Viable Research (MVR) Falsification Test BEFORE Full Drafting**:
   - Design the cheapest decisive test (toy counterexample, analytical boundary check, or pilot data run) that can **kill** the weak framing early.
   - Execute via `resovo receipt run` and bind via `resovo discover mvr --opportunity-id <OPP> --evidence-id <RCPT> [--supports]`.
   - Present the MVR evidence to the human researcher for a formal Go/No-Go (`PROCEED / NARROW / MERGE / PAUSE / STOP`). `STOP` automatically archives the direction as `rejected_history` without blocking active papers.
