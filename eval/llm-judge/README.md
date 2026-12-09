# Additional LLM judge for the competency questions

Phase 3 of the protocol, quality requirements QR2 and QR13. An LLM serves as an **additional judge** for the
verification of the CQs, **never as the only judge**, and its characteristics are frozen here before any run.

- `config.json`: the frozen protocol (task, parameters, number of runs, aggregation, inputs, output, measures, log,
  data sent). Only the model remains to be chosen (`model.to_be_chosen`).
- `prompt-cq-verification.md`: the prompt template, written for this protocol.

Principle:

1. the judge receives the statement of a CQ, the TBox and an excerpt of the vocabulary, never our query nor the
   expected answer;
2. it returns a verdict (yes / no) and a SPARQL query, three times, and the majority verdict is kept;
3. **its query is run** on the same store as `validation.py`, which OE-Assist does not do: the judge therefore does
   not decide alone what a query returns;
4. agreement (raw, Cohen's κ, macro F1) is measured with our tests and, on a sample, with the author;
5. each disagreement is reviewed by a human, and the final verdict is human.

Known pitfalls, according to the literature cited in `config.json`: a wrong suggestion degrades the human judgement
it comes with (Lippolis et al.); outputs vary with the model (Alharbi et al.); an ill-phrased CQ makes the judge
fail. Hence running the queries, the vote over three runs and the human review of disagreements.

The run script will be written in phase 3, once the model is chosen.
