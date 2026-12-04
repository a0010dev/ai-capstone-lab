# Notebook status after legacy agent removal

| Notebook | Status |
| --- | --- |
| `01-setup.ipynb` | Independent setup/SDK baseline; not the application entry point |
| `02-rag.ipynb` | Independent RAG baseline; not the quality-agent runtime |
| `03-defect-retrieval.ipynb` | Historical retrieval notebook; old package exports removed; adaptation pending |
| `04-reporting-agent.ipynb` | Historical agent notebook; imports deleted agent; adaptation pending |
| `04-reporting-agent-en.ipynb` | English historical variant; same adaptation pending |

Saved cells and outputs preserve past experiments. For the supported application
use `uv run --locked streamlit run app.py`, or
`uv run --locked python -m est_prog.capstone_reporting` for the current agent CLI.
These application commands make real model requests.

The [retirement inventory](../archive/legacy_reporting/retirement.md) lists the required
changes. Replacing an import alone does not migrate old metrics or data semantics.
