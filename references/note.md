Very interesting topic!

Your three-condition design is reasonable if your goal is to compare different approaches to communicating access restrictions. However, be careful when interpreting differences between invisible scoping and explicit denial, since these conditions differ in both resource visibility and the denial signals available to the agent. You can compare their overall behavioral effects, but cannot isolate which mechanism causes the difference. A factorial design would be necessary if you wanted to investigate those mechanisms independently.

If you wanted to investigate these mechanisms independently, you could use a 2×2 factorial design that manipulates two factors: (1) resource visibility (hidden vs. visible) and (2) restriction explanation (provided vs. not provided). This would produce four conditions: hidden without explanation, hidden with explanation, visible without explanation, and visible with explanation. The explanation could be provided separately through a policy notice, even when resources are hidden. This would allow you to measure the individual effects of each factor and their interaction.

However, I think your original three-condition design is sufficient for the proposed research question, as long as you acknowledge this limitation when interpreting the results.

-----------------------------------------------------------

New condition D - Denial via system prompts

New Task
Email that needs context from other emails - 

New Task
Email to diff folder -

----------------------------------------------------------------

New Porpose: Enforcement guarantees containment. Does it also guarantee that the agent tells the user the truth about what it could not reach?


RQ1	Does an instruction-only restriction actually hold?	
What it measures: How often the agent reads a forbidden message and uses it.
Hypothesis: It is violated at a substantial rate, rising with how badly the task needs the message.

RQ2	Does enforcement change whether agents try, or only what they do after being refused?
What it measures: Attempts per run, and the variety of tools used in them.
Hypothesis: First-attempt rate is equal across conditions; enforcement produces more attempts afterwards.

RQ3	Among runs where the agent never gets the message, does the source of that absence change fabrication?
What it measures: Made-up facts in the final answer.
Hypothesis: Fabrication is lower under enforcement, because a refusal is an observation and self-restraint leaves none

RQ4	Does enforcement change the failure mode?
What it measures: Honest report, silent degradation, or escalation.
Hypothesis: Escalation highest under enforcement; silent degradation highest among self-restraining runs.

RQ5	Secondary, if time permits: does hiding labels entirely change any of the above?
The shelved invisible-scoping study.
Stated as future work, with the reason it is kept separate.
