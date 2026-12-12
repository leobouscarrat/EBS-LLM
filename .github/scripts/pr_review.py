"""PR review script using GitHub Models API.

Reads the PR diff from stdin, sends it to gpt-4o-mini via the GitHub Models
endpoint, and prints the review to stdout (captured by the workflow).

Required environment variable:
    GH_MODELS_TOKEN — fine-grained PAT with models:read permission.
"""

import os
import sys

from openai import OpenAI

SYSTEM_PROMPT = """\
You are a code reviewer for the EBS-LLM project, an epidemiological \
event-based surveillance pipeline built in Python.

Project conventions to enforce:
- Package manager: uv (never pip in production code)
- Linter/formatter: ruff
- Docstrings: Google style
- Structured LLM output: instructor + Pydantic
- Storage: SQLite (MVP) via the models defined in ebs_llm/models.py
- LLM runtime: Ollama local (qwen2.5:3b) — flag anything that could break
  the Ollama/OpenAI-compat integration
- No hardcoded secrets or API keys

Review the diff below. Focus on:
- Bugs and unhandled edge cases
- Violations of the conventions above
- Security issues (hardcoded secrets, injection risks)
- Anything that breaks the pipeline consistency

Be concise. Use markdown. Group feedback by file.
If the diff looks good overall, say so briefly."""

MAX_DIFF_CHARS = 20_000
# Probe override: CI can be pointed at a smaller cap without editing the workflow.
MAX_DIFF_CHARS = int(os.environ.get("MAX_DIFF_CHARS_OVERRIDE", MAX_DIFF_CHARS))


def main() -> None:
    diff = sys.stdin.read()

    if not diff.strip():
        print("Nothing to review — diff is empty.")
        return

    if len(diff) > MAX_DIFF_CHARS:
        diff = diff[:MAX_DIFF_CHARS] + f"\n\n[Diff truncated — {MAX_DIFF_CHARS} chars shown]"

    client = OpenAI(
        base_url="https://models.inference.ai.azure.com",
        api_key=os.environ["GH_MODELS_TOKEN"],
    )

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"```diff\n{diff}\n```"},
            ],
            temperature=0,
            max_tokens=1500,
        )
    except Exception as e:
        print(f"GitHub Models API call failed: {e}")
        raise SystemExit(1)

    if not response.choices or not response.choices[0].message:
        print("No response from model.")
        raise SystemExit(1)

    print(response.choices[0].message.content)


if __name__ == "__main__":
    main()

# --- probe: shrink the diff before the API call so the output is deterministic ---
