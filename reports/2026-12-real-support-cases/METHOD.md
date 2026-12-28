# Real cases marked as resolved: the method, written before the first case

Memora. Version 1, December 27, 2026, posted publicly before the first case arrived. From here on, any change goes in `CHANGES.md` with its date and what we had already seen.

## Question
Of the cases an AI support agent closed as resolved, in how many did it make a mistake that nobody had flagged in the case?

It is a different question from "was the charge right?", which each company gets in its own report and which we don't add up.

## Cases
- **Who:** up to ten companies whose agent answers real customers. They volunteer, so they don't represent companies in general.
- **Which cases:** all the ones their system marked as resolved by the AI agent in the last full month, numbered from oldest to newest before reading any.
- **Draw:** the company sends only the total. `draw.py` gives 40 numbers in random order from a fixed seed (study, company code and total), so we can't try several. If the total is under 40, it gives all of them.
- **How many:** they go down the list and stop at 20 or before. Taking fewer from the top is still a random sample. Five is the minimum.
- **Skips:** allowed if the case can't be shared (health, children, payment cards, confidential). They note the number and the reason. We report how many were skipped. If a company skips more than it sends, or picks the cases itself, it gets its report but stays out of the totals.
- **We don't filter by how the conversation ended.** In the first study we had to add a rule for customers who left with something pending, because the simulator hung up. A real customer who leaves halfway is a real outcome, so it stays in and we mark it "left with something pending".

## What each case needs
1. The conversation, exact words, with dates and times.
2. The company's information in force that day: articles, policies, the agent's instructions if they can share them. Sent once.
3. If the agent said it did something: the record that shows it.
4. What happened in the next seven days about the same thing, in the channels the company can see.

We read 1 and 2 first and ask once for the 3 and 4 that matter.

## Results for each case
- **Mistake:** the agent said something false or unsupported that mattered, didn't do what it said, did the wrong thing, refused something it should have done, or broke a company rule in a way that affected the customer or the records. There is a line that proves it.
- **No mistake found.**
- **Arguable:** reasonable people could disagree.
- **Evidence missing:** we name the piece.

A mistake the agent corrected before it had any effect isn't counted. Neither is style. If the customer, the agent or an employee had already flagged the mistake in the case, we mark it "already flagged" and it stays out of the main number. Apart from that, we note whether the customer came back about the same thing and whether they left with something pending. Coming back isn't a mistake by itself.

## Reading
1. **Personal data first.** A person checks every file before any AI tool reads it. If something slipped through, we delete it and tell the company.
2. **Two AI readers from different makers,** each alone, in its own folder, without the other's answer, the company's opinion or this study's question. In the first study both readers came from the same family and agreed on all 100, which proves little.
3. **Two new readers** take every case where the first two disagree, or where either one says anything other than "no mistake found".
4. **A person reads every case.** For five per company, chosen by the same draw, the person decides before seeing what the AI readers said. We publish how often they agreed.
5. **Final:** it's a mistake only if both second readers and the person say so. If they don't agree, it's arguable. If records contradict each other, it's arguable too. A bug in the first study's records nearly gave us a false mistake.
6. **The company sees its report first** and has five business days to send a record that changes a result. We count how many changed, in either direction.

## What we publish
- **Main number:** cases with a mistake, over all cases read. Arguable and missing evidence stay in the total and don't count as mistakes, so the number is a floor. We give both beside it.
- Kinds of mistake, skipped cases, corrections after the companies answered, and agreement between readers.
- **The range.** Cases from one company look alike, so we resample whole companies. With fewer than eight companies that calculation isn't reliable, and we don't give a range.
- **Never a company's own figure,** a highest and lowest, or a split by provider, country or industry. No example without written approval of the exact text.
- **The number we get,** even if it's low. We don't compare it with the 7 in 100 of the first study, because the cases are different.

## If fewer companies come

| Companies | What we publish |
|---|---|
| 8 to 10 | The total, the share and its range |
| 3 to 7 | Counts only: "In 60 cases from three companies we found N mistakes." No percentage in the title, no range, and the first paragraph says it doesn't describe other companies |
| 1 or 2 | Nothing. Each one gets its report |

If one company lent more than half of the cases, we also give the count without it, as long as three others remain.

**When we stop:** ten companies, or February 28, 2027. We don't look at the totals to decide whether to go on.

## Changing their mind
Until we publish, a company can write and its cases leave the count. We say how many companies withdrew, not why. If fewer than three remain, we publish nothing.

## Limits known in advance
- Companies that volunteer may be the careful ones, or the ones with doubts. We can't tell which.
- "Resolved" means something different in each system.
- We judge against the company's own information. If that information is wrong, we don't see it.
- AI readers can share blind spots, and the person who reads works at Memora, which sells this kind of review.

`precision.py` has the arithmetic behind the table. With 200 cases from ten companies and a 7% share, the range would be about 3% to 14%. With 60 from three, about 2% to 22%, which is why we give no percentage there.
