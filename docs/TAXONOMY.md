# Failure taxonomy

Why did Claude exclude a record the review team included? fieldcheck sorts every **missed include** (a team include that a model excluded) into one **failure type** and one **criterion**. The codes are kept in a CSV file, so anyone can check them and disagree.

The case study's codes are in [`cases/systematic-review/failure_codes.csv`](../cases/systematic-review/failure_codes.csv). The comparison page (`fieldcheck compare ... --codes FILE`) counts them per model and shows real examples.

## Failure types

Try them in this order. The first one that fits is the code, so every miss gets exactly one.

| Code | Name | Use it when |
|---|---|---|
| `label_question` | Possible label error | Read against the criteria as written, the record plainly fails one, and nothing in the title or abstract suggests why the team kept it. The team may have known more (the full text, a related paper), or made a slip. |
| `missing_information` | Information missing from the abstract | The deciding fact isn't in the title or abstract, or there is no abstract. Claude excluded on the absence of evidence; the team kept the record to check the full text. |
| `misread` | Criterion misapplied | Claude got something wrong: it misread the record, applied a rule that isn't in the criteria, or applied the right rule to the wrong part of the record. |
| `strict_reading` | Stricter reading than the team | Claude's reading is defensible, but stricter than the team's. The record sits near the edge of a criterion (a related population, an indirect measure, a design at the margin, or the topic as one factor among several), and the team kept it when in doubt. |

The order matters. A record with no abstract is `missing_information` even if Claude also read a criterion strictly. A record that plainly fails a criterion is `label_question`, not `strict_reading`, because no reading of the criterion would keep it.

`label_question` is a judgement about the abstract, not a finding that the team was wrong. It flags records worth a second look.

## Criterion

Which part of the criteria the miss turned on:

| Code | Covers |
|---|---|
| `population` | Who or what was studied, and where: participants, conditions, species, setting |
| `intervention` | The intervention, exposure or topic the review is about |
| `outcome` | The outcome or measure |
| `design` | Study design or publication type: trial, case study, review, empirical or not |
| `other` | Language, several criteria at once, or none of the above |

When the review's topic is itself a measure (hair cortisol, narrative skills, a work outcome), code it `outcome`. This tie-break was added after the blind second pass (below) read one such record as `intervention`; the codes already followed it.

## The codes file

One row per missed include per model:

```csv
review,item_id,model,failure,criterion,coder,human_check,note
Filges_2018,W123,claude-haiku-5-5,strict_reading,intervention,claude,,Class size is one predictor among several
```

- `coder`: who proposed the code, `claude` or `person`.
- `human_check`: blank until a person has looked. `agree` if they agreed; `changed` if they corrected it (the row then holds their code).
- `note`: a short reason in the coder's own words. It must not quote the record, because abstracts belong to their publishers.

`fieldcheck compare` checks the file. Every miss in the runs must have a code, and every code must point at a miss. If either fails, the page says so.

## How the case study was coded

- **Claude proposed every code.** Claude Opus 5.5, in the session that built M4, read each missed record's title and abstract, the review's criteria and the model's stated reason. A record missed by several models was read once, then coded per model, because models can miss the same record for different reasons.
- **A person checks a sample.** A sample, drawn at random within each failure type, is listed for a person to check. The comparison page states how many codes were checked, and how many of those the person changed. **This has not been done yet.** It needs someone who screens for systematic reviews, so it is planned for M5, with the volunteer screeners (see [`OUTREACH.md`](OUTREACH.md)).
- **A blind second pass.** A separate Claude session that never saw the codes coded the same 15-record sample from these definitions ([`failure_codes_second_pass.csv`](../cases/systematic-review/failure_codes_second_pass.csv)). It chose the same failure type for 11 of 15 (Cohen's κ 0.60), the same criterion for 14, and both for 10. All four type disagreements are at the soft edges of the definitions. Three are between "possible label error" and "information missing": does an abstract that never mentions a narrative task fail the criterion, or just not show it? One is between "possible label error" and "stricter reading". This shows how consistently the definitions can be applied, not that the codes are right, because both passes are Claude. It doesn't replace a person's check. `fieldcheck compare --second-pass FILE` shows the agreement and each disagreement.
- **Limits of this coding.** The coder read each screening model's stated reason, which can pull a coder towards it. It coded the misses of Opus, the coding model, too. `label_question` is tried first, so a miss that could be either a label question or a strict reading counts as a label question. Only misses were coded: records Claude kept that the team excluded weren't checked for label errors, so the codes can't show whether label errors run mostly against Claude. A "possible label error" can also mean the team worked to a broader rule than the published criteria, which the criteria file follows. A person's check, blind to the screening model's reason, would address the first two; coding a sample of Claude's extra includes would address the third.
