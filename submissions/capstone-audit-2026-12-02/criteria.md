# Capstone evaluation criteria — supplied rubric

Source: user-provided HTML attachment, inspected on 2026-12-02.
This is a text extraction, not an independently verified current course page.

All the criteria are optional - it's up to you to decide how you get to the passing score.

Up to 18 points, plus up to 17 bonus points.

## Problem description⁠

How well the problem the project solves is described.

Scoring:
- The problem is not described in README.md: 0 points
- The problem is described briefly or unclearly: 1 point
- README.md contains a well-described problem statement and it's clear what the project is solving: 2 points

## Knowledge base and retrieval⁠

How the project uses a knowledge base and retrieval methods.

Scoring:
- No knowledge base is used in the project: 0 points
- A knowledge base is used: 1 point
- A knowledge base is used, retrieval is properly evaluated, the best performing search approach is used, and everything is documented: 2 points

## Agents and LLM⁠

How the agent uses LLMs and tools.

Scoring:
- No LLM is used: 0 points
- LLM is used with no tools: 1 point
- LLM is used with one tool or with a pre-defined workflow like RAG, documented: 2 points
- LLM is used with multiple tools, the tools are documented: 3 points

## Code organization⁠

How well the code is organized. Some code can still be in Jupyter notebooks for the 2 points option.

Scoring:
- No clear code organization: 0 points
- All the code is only in Jupyter notebooks but README.md describes well which notebook contains what: 1 point
- The code is organized into a Python project with a clear and well-described structure in README or other docs: 2 points

## Testing⁠

The project's testing strategy.

Scoring:
- No tests: 0 points
- Unit tests only: 1 point
- Unit tests and judge tests (with or without a framework), clearly documented how to run them: 2 points

## Evaluation⁠

How the agent's performance is evaluated.

Scoring:
- No evaluation: 0 points
- LLM-based evaluation based on a ground truth dataset, README describes how to run evaluation: 2 points
- LLM-based evaluation based on a ground truth dataset plus evaluation used for tuning parameters like prompt, chunking, or model, with or without a framework, all documented: 3 points

## Evaluation bonus⁠

Bonus points (checklist):
- Hand-crafted ground truth dataset instead of an LLM-generated one, documented: 2 points
- Manual evaluation against the ground truth dataset: 2 points

## Monitoring⁠

The project's monitoring setup. Frameworks including OpenTelemetry backends can be used, or monitoring can be implemented without frameworks.

Scoring:
- No monitoring: 0 points
- Logs are collected: 1 point
- Logs are collected and displayed in a monitoring dashboard, the process is described in the README, it's clear how logs are processed and how to access the monitoring dashboard: 2 points

## Monitoring bonus⁠

Bonus points (checklist):
- User feedback is collected and documented: 1 point
- It's possible to automatically turn some logs into a ground truth dataset and run evaluations on them: 2 points

## Reproducibility⁠

How easy it is to reproduce the project.

Scoring:
- No instructions how to run the code, data is missing or not accessible: 0 points
- Instructions are incomplete, or instructions are complete but data is missing or not accessible: 1 point
- Instructions are clear and complete: README describes how to set up the project, install dependencies, run the main application, and the data is accessible: 2 points

## Best coding practices⁠

These are bonus points for following best coding practices.

Bonus points (checklist):
- Containerization: Docker and/or docker-compose are used for all the dependencies: 1 point
- docker-compose up starts the entire system with the main agent application and all the other dependencies: 2 points
- Makefile: there is a Makefile that makes running things easier: 1 point
- Dependency management and virtual environment: uv or a similar tool is used: 1 point
- CI/CD for running tests, evaluations, and/or deployment: 2 points

## Additional bonus points⁠

More bonus points for extra features.

Bonus points (checklist):
- There is UI for the agent, either terminal or web: 1 point
- The application is deployed to the cloud: 2 points

## Using the Project Scorer⁠

Use the project scorer we developed in module 5 to see if there are areas you need to improve. The scorer will help you identify what's missing and what you can work on.

## Final Notes⁠

Bonus points with 2 points are for things we didn't show in the course. You can discover and learn about them yourself.

Treat these as possible future improvements for your project. Don't feel too stressed if you don't have time to implement these things. You can come back to it later if you feel like it.

For some things you can easily score extra points by asking AI to implement them.

Ready to submit?Open Capstone Project Attempt 2, due Dec 7
