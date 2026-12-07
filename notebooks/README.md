# Notebook status after legacy agent removal

| Notebook | Status |
| --- | --- |
| `01-setup.ipynb` | Independent setup/SDK baseline; not the application entry point |
| `02-rag.ipynb` | Independent RAG baseline; not the quality-agent runtime |
| `03-defect-retrieval.ipynb` | Historical retrieval notebook; incompatible with current package exports |
| `04-reporting-agent.ipynb` | Historical agent notebook; imports a removed agent |
| `04-reporting-agent-en.ipynb` | English historical variant; imports the same removed agent |

Saved cells and outputs preserve past experiments. For the supported application
use `uv run --locked streamlit run app.py`, or
`uv run --locked python -m est_prog.capstone_reporting` for the current agent CLI.
These application commands make real model requests.

The [retirement inventory](../archive/legacy_reporting/retirement.md) documents
these compatibility limits, including differences in metrics and data semantics.
