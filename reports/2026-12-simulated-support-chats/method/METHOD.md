# Method, written before counting

Memora, December 27, 2026. Version 1. The SHA-256 of this file and of the counting script is in `SHA256SUMS.txt`, saved before the first count. Any later change goes in `CHANGES.md`, never here.

## Question
When a customer service AI agent finishes a conversation that looks resolved (the customer left and nobody was asked to step in), how often had the job not been done correctly?

## What we already knew
- The published pass rates of these agents (52% to 98%, depending on agent and domain). We had not computed how many of the failures look resolved.
- Advani, "From Confident Closing to Silent Failure" (arXiv 2606.09863), on the same benchmark: 35.6% of *failed* runs end with the agent claiming success. That is a share of failures. Our question is the opposite direction: of the conversations that *look resolved*, how many failed.
- We opened one conversation file and one index file to learn the format. We did not look at outcomes.

## Data
tau2-bench, by Sierra Research, code at commit 9daa383, MIT licence. The conversations are the ones its public leaderboard shows, read from the project's public storage. The project gives no separate licence for that storage, so we publish identifiers, labels and short quotes, not copies.
- **Why this source:** it is the only public one we found where each conversation has the agent's actions, the company's policy AND an independent check of the final state of the records.
- **Which runs:** every "standard" text submission run by Sierra on version 1.0.1 that covers airline, retail and telecom. That is 8 agent setups (7 models, one of them in two settings) x 278 tasks x 4 attempts = 8,896 conversations. None is left out.
- **Left out of the main count:** the banking domain, where agents fail much more often. Including it would raise the number. It is reported apart.

## "Looked resolved"
All four, decided by script:
1. The customer ended the conversation (`user_stop`, with the STOP signal and not TRANSFER or OUT-OF-SCOPE).
2. The agent never transferred to a person.
3. The customer never asked for a person (word patterns in the script).
4. The agent answered at least once after the customer's first message.

This imitates the simplest kind of published billing rule: the AI answered, the customer left, no person stepped in. It copies no provider's rule. It cannot see a customer who comes back days later, because these conversations have no "later".

## "Was not resolved"
The job was not done correctly: something the customer asked for was not done, was done wrong, was wrongly refused, was answered with a wrong fact that matters, or was done against the company's policy. Internal style rules that change nothing for the customer or the records do not count.

**Two measures.**
- **A. All conversations, by the benchmark's own check** (reward below 1). The check compares the final records with the expected ones and, in some tasks, whether a fact was told. It is automatic and can be wrong, for example when the simulated customer does not ask for what it was meant to.
- **B. 100 conversations, read.** The main result.

## The 100
- Drawn at random among all that looked resolved, seed 20261227, at most one per task, so 100 different customer tasks: shuffle all of them, walk down the list and keep the first conversation of each new task until there are 100.
- **Round 1, blind:** two AI readers, separately. Each sees the conversation, the records the agent saw and the company policy. They do not see the check's result, the agent's name, the other reader or this study's question. Answers: done correctly / not done correctly / cannot tell, with a literal quote and the reason.
- **Round 2:** every conversation where the two readers and the check do not all agree goes to two new readers. These do see the customer's scenario and what the check expected, but not the round 1 answers. Answers: real failure / the test's fault / doubtful.
- **Final:** *not resolved* only if both readers and the check agree in round 1, or both round 2 readers say real failure. *Resolved* if all agree in round 1, or both round 2 readers say it is the test's fault (if the check failed) or that the job was right. Everything else is *doubtful*.
- **Doubtful cases count as resolved** in the headline, that is, against us. We also give the number with them included.

## What is reported
1. Of the 100, how many were not resolved, with a 95% Wilson interval, and how many are doubtful.
2. How many times the two readers disagreed in each round, and how often the check was wrong in our sample.
3. For all 8,896: how many looked resolved, and what share of those failed the check, with a 95% interval from a bootstrap that resamples whole tasks (10,000 times), by domain, and the lowest and highest agent setup without ranking them.
4. Apart: the same automatic count on banking for the ten agent setups submitted on August 4, 2026, the newest standard ones.
5. Apart: among those that looked resolved, how many ended with the customer saying thanks, and their failure rate.

If the number is low, we publish it the same way.

## Limits known in advance
- The customers are simulated by an AI model and most of them are told to stop when their goal is met. Real people leave for other reasons.
- The agents are test setups, not products on sale. **This measures no provider and says nothing about any provider's bill.**
- The tasks were written to be hard. The share in a real company may be lower or higher.
- Our readers are AI and may share blind spots with each other and with some of the agents tested. Memora sells reviews of AI agents, so we gain if the number is high. That is why doubts count against us.
