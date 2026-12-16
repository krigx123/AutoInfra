# IEEE paper

`autoinfra_ieee.tex` is an IEEE conference paper (IEEEtran) on the project; `autoinfra_ieee.pdf` is the
compiled version. Every number comes from the evaluation outputs in `outputs/evaluation_phase6/` and
`docs/EVALUATION.md` / `docs/LIMITATIONS.md`.

Compile locally (TeX Live or MiKTeX), running it twice so references resolve:

```bash
cd docs/paper
pdflatex autoinfra_ieee.tex
pdflatex autoinfra_ieee.tex
```

Or upload `autoinfra_ieee.tex` and the `figures/` folder to Overleaf.

Before submitting: replace the author block (names, department, institution, email).
