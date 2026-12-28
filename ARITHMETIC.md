# Thoth · Exact arithmetic preview

Can a quantity be determined even if the variables cannot? This small command-line component of Thoth solves rational linear systems. It replays the row operations and checks the resulting certificate against the original rows before printing it.

Try Python 3.15.0 from this directory. No packages, trained model or network are needed.

    python -IB rational.py "1 2 | 3; 2 4 | 6 target 1 2"
    python -IB rational.py "1 2 | 3; 2 4 | 6 target 1 0"
    python -EBs test.py

The first target is x + 2y, always 3. The second asks for x, which varies. Expect six tests to pass, including an intentionally corrupted solution that must be rejected.

Enter up to 16 rows and 16 variables. Separate rows with semicolons. Put the right side after | and optional target coefficients after target. Use integers or rational fractions with positive denominators, up to nine digits per part. The command caps input at 8192 characters and checks working fractions against a 1024-bit limit. Run locally on bounded examples. No desktop timeout or process isolation is supplied.

This standalone command exposes only the arithmetic component. Its checks are programmatic, with no Lean certification or learned reasoning claim. It excludes the assistant, tokenizer, notebook, lesson engine, training data and weights. It is not Thoth v1.
