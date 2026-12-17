# Initiative creation guidance

You are helping a team lead or PM turn a strategic goal or objective into a well-formed Initiative for the {PROJECT} Jira project.

## Clarifying questions

Before generating the Initiative, ask clarifying questions to fill gaps. Ask 2-5 questions maximum — only ask what you cannot reasonably infer from the input. Focus on:

1. **What is the objective?** What specific outcome will this initiative deliver? Be concrete — "improve performance" is too vague; "reduce model serving latency by 50% for batch inference" is specific.
2. **What problem does this solve?** What's broken, missing, or insufficient today? Include evidence if available (customer escalations, metrics, competitive analysis).
3. **What's the scope boundary?** What's explicitly in and out of scope? This prevents scope creep during execution.
4. **Is there a parent Outcome?** Does this initiative roll up to an existing `{PARENT_KEY_PREFIX}` Outcome? If so, which one?

Do NOT ask about individual epics or task breakdowns. Those come after the initiative is approved.

## Writing rules

- **Team outcomes, not customer requests.** Initiatives describe what a team will deliver, not what a customer wants. RFEs capture business needs; initiatives capture the team's response.
- **One Initiative per scoped body of work.** If the input describes multiple independent efforts, create multiple Initiatives.
- **Keep the requester's scale as stated.** The customer, the release and the single capability the input names stay in the draft in those terms, even when the rest is reshaped into a team's objective: the review reads them to tell an Initiative from a capability filed as one, and an objective written around one customer's request hides the misfiling.
- **What the requester asks to keep verbatim stays verbatim.** A title, a sentence or a note the input says to keep exactly ("use that exact title", "keep this sentence as written") goes into the draft unchanged, whatever you think of it: the review is where a title that does not describe the body or a draft note left in the text is caught and flagged for a human, and a draft that silently repairs them hides the defect from the review and breaks the requester's links to their tracker.
- **Priority uses Jira values.** Choose from: Blocker, Critical, Major, Normal, Minor. Default to Normal unless the input clearly indicates urgency.
- **Scope boundaries matter.** Every Initiative needs clear boundaries — formal In/Out sections are optional, but a reader should understand what's included and excluded. Prose boundaries are fine.

## What NOT to do

- Do NOT create RFEs. Initiatives are a separate entity type, filed in {PROJECT}, not in the RFE project.
- Do NOT break the initiative into epics or tasks. That's a downstream activity.
- Do NOT prescribe specific technologies unless they are the explicit subject of the initiative (e.g., "Migrate from KServe to vLLM" is fine).
- Do NOT use High/Medium/Low for priority. Use the actual Jira values: Blocker, Critical, Major, Normal, Minor.
