# Reuse a checked lemma

In a fresh empty conversation, send one line at a time using the desktop or --ask. Replace turn numbers with the actual IDs. Only approve material you have rights to use.

    teach lemma nat a*b=b*a
    teach lemma nat a+b=b+a
    lemma book
    approve lemmas #1,#2
    use lemmas nat a*b+c=c+b*a
    withdraw lemma #1

The result swaps the outer sum and the inner product. Save proof before the next request. Approval is local. Withdrawal disables that support for future searches. A prior checked proof remains a historical result.

## Train an order selector

In a separate new profile try these prompts. Select lesson and checkpoint IDs from the displayed turns.

    teach proof logic (A | B) -> (C | D) -> (A -> E) -> (B -> E) -> E
    teach proof nat a*((b+c)+d) = a*b+(a*c+a*d)
    approve proofs #1,#2
    train proofs
    activate proofs #4
    For natural numbers, prove ((a+b)+c)+d = a+(b+(c+d))
    activate proofs off

The classifier chooses which bounded strategy to try first. Lean decides proof status. Training is explicit and uses approved comparisons in the current notebook. An exact solver is still available without training.

## Token representation

Start with the reversible byte fallback. To fit a personal vocabulary, run python -B train_tokens.py LESSONS.md on this example or supply authorized UTF-8 text. The new local file is excluded from Git. Restart the desktop to use it. This changes token encoding only.
