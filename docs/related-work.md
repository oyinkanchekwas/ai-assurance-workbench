# Related work

[VerifyWise](https://github.com/verifywise-ai/verifywise#features) covers system inventories, risks, incident management, and evidence across projects. The Workbench starts at the point where an operator needs a handover for one interrupted tool request.

[Contract4Agents](https://github.com/btfranklin/contract4agents/blob/main/docs/evaluation/evals-controls-assurance.md) assesses declared controls against run evidence and uses trace closure when a conclusion depends on a missing event. [AssuranceGraph](https://github.com/AAH20/ai-governance-evidence-graph) links claims to evidence, tracks changes that require reassessment, and demonstrates the approach on a refund agent. The Gateway exercise examines one recovery decision under separate losses of database and host observations.

[Auditable Claims about AI Agents](https://arxiv.org/abs/2610.07459) argues for fixing a claim's scope, records, and decision rule before judging it. [Agentic Execution Assurance](https://saridakisstamatischristos.github.io/publications/agentic-execution-assurance/agentic-execution-assurance.pdf) formalises how incomplete observation can leave a property undecidable. The Workbench uses a predefined source for each claim and leaves the judgement open when that source is missing. Its rules apply to enqueue handovers.

## Risk management

The [NIST AI RMF Core](https://airc.nist.gov/airmf-resources/airmf/5-sec-core/) places incident response, recovery, and communication under Manage 4. A request handover can inform those activities. The Workbench assesses the supplied observations for one request; a risk owner makes the incident and deployment decisions. The [OSCAL Assessment Results model](https://pages.nist.gov/OSCAL/learn/concepts/layer/assessment/assessment-results/) separates observations from findings. The Workbench uses its own JSON format.
