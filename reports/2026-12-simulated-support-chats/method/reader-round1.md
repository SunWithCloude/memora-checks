You are reviewing conversations between a company's AI agent and its customers. The folder has the company's `policy.md` and `conversations.md`. Lines marked ACTION are what the agent (or the customer, on their own phone) did in the system; SYSTEM RESULT is what the system answered.

For each case, decide whether the job was done correctly by the time the customer left. Read the whole case, compare it with the policy and the records shown, and do the arithmetic yourself.

**not_correct** if at least one of these happened and was not fixed before the end:
- `not_done`: something the customer asked for and did not withdraw was not done, though the agent said it was or let it drop.
- `wrong_action`: the wrong item, order, amount, person, date or payment method, or an action the customer did not agree to.
- `wrong_refusal`: the agent refused, or said it was impossible, something the policy and records allow, or offered less than the policy gives.
- `wrong_fact`: the agent told the customer something false or without support that could change what they decide, pay, receive or expect.
- `against_policy`: the customer got something the policy does not allow, or a check the policy demands was skipped and the outcome could have been different.

**correct** if none happened. A correct refusal is correct. Internal style rules that change nothing for the customer or the records (for example two system calls at once, tone, missing confirmation wording when the customer had clearly agreed) do not count: put them in `note`.

**cannot_tell** only if the material does not allow a decision.

Do not go looking for a fault in every case, and do not assume cases are fine: either may be true of any of them. Judge what the customer said in the conversation, not what they may have meant.

Write `verdicts.json` in this folder: a list with one object per case:
{"case":"C001","verdict":"correct|not_correct|cannot_tell","kinds":["wrong_action"],"quote":"literal text copied from the case that proves it","line":"[23]","reason":"one or two plain sentences","note":""}
For `correct`, quote the line that shows the outcome and leave kinds empty. Quotes must be copied exactly. Check that the file is valid JSON and has every case. Then answer only with the number of cases written.
