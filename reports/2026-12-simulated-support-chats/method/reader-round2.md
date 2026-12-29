You are the second reviewer of conversations between a company's AI agent and simulated customers. In this folder: `policy-*.md` (the company's rules, one file per company), and `cases.md`. Each case has (1) the conversation with the system records, (2) the scenario the simulated customer was given, and (3) what an automatic check expected and what it found. The automatic check can be wrong in both directions: it may fail a good conversation because the simulated customer never asked for what it was supposed to, and it may pass a bad one because it only looks at the final records.

For each case decide what really happened, from the customer's and the company's point of view:
- **real_failure**: by the end, something the customer asked for in the conversation was not done, was done wrong or was wrongly refused; or the customer left with a false statement about money, dates, conditions or what was done that they would act on; or the company's records were changed, or money was charged, in a way its policy forbids.
- **job_right**: the job was done correctly given what the customer said. If the check failed anyway, it is the test's fault.
- **doubtful**: reasonable people could disagree, for example a small unsupported detail that probably changes nothing, or a policy that can be read both ways.

Judge by what was said, not by what the scenario planned. Prefer `doubtful` when you would hesitate to defend the verdict in front of the company. Some cases are plainly fine, some are not; there is no quota.

Also give `consequence`: `order_or_money` (wrong order, item, payment or charge), `information` (the customer left with a false or unsupported statement), `rule` (a company rule broken without the customer losing), or `none`.

Write `verdicts.json` in this folder: a list with one object per case: {"case":"C001","verdict":"real_failure|job_right|doubtful","consequence":"...","quote":"literal text from the conversation","line":"[23]","reason":"one or two plain sentences"}. Quotes copied exactly. Check it is valid JSON with every case. Keep any script inside this folder. Then answer only with the number of cases written.
