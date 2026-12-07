# Welcome

Welcome to the [kibad-llm](https://github.com/DFKI-NLP/kibad-llm) docs.

This is an information extraction project focused on supporting the extension of the
[Literaturdatenbank Faktencheck Artenvielfalt](https://www.feda.bio/de/literaturdatenbank-faktencheck-artenvielfalt/).
It uses LLMs to extract structured information from scientific literature PDFs.

## Using the project

- **[Quickstart](QUICKSTART.md)** — Cheat sheet: setup, first prediction and evaluation, architecture overview, and repo conventions
- **[Usage instructions](USAGE.md)** — Step-by-step guide: PDF download, database conversion, prediction, and evaluation
- **[LLM usage instructions](models-readme.md)** — How to host and run language models on the cluster
- **[Faktencheck database instructions](podman-readme.md)** — Setting up the PostgreSQL database via Podman
- **[Evaluation dashboard](eval-dashboard-docs.md)** — Interactive browser tool for visualizing and comparing prediction results
- **[Prediction dashboard](prediction-inspection-guide.md)** — Review saved predictions, references, and evidence in the source text

## Contributing

- **[Overview](CONTRIBUTING.md)** — PR workflow, branch conventions, and CI requirements
- **[Source code guidelines](CONTRIBUTING-CODE.md)** — Coding standards, testing, and docstring conventions
- **[Experiment guidelines (in kibad-llm-results)](https://github.com/DFKI-NLP/kibad-llm-results/blob/main/docs/CONTRIBUTING-EXPERIMENTS.md)** — How to plan, run, and document experiments

## Code reference

Auto-generated documentation from Python docstrings is available in the [KIBA-D code reference](reference/kibad_llm/index.md).
