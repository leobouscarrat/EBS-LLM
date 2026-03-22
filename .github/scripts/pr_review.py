"""PR review script using GitHub Models API.

Fetches the PR diff via GitHub REST API, sends it to a model hosted on
GitHub Models (Azure inference endpoint), and posts the review as a
pull-request comment.

Required environment variables (all injected by the workflow):
    GITHUB_TOKEN  — standard Actions token, used for both GitHub API calls
                    and GitHub Models authentication.
    PR_NUMBER     — pull request number.
    REPO          — owner/repo (e.g. "leobouscarrat/EBS-LLM").
    BASE_SHA      — base commit SHA of the PR.
    HEAD_SHA      — head commit SHA of the PR.
"""

import os
import sys

import httpx
from openai import OpenAI

# ── Configuration ─────────────────────────────────────────────────────────────

GITHUB_TOKEN = os.environ["GITHUB_TOKEN"]
PR_NUMBER = os.environ["PR_NUMBER"]
REPO = os.environ["REPO"]
BASE_SHA = os.environ["BASE_SHA"]
HEAD_SHA = os.environ["HEAD_SHA"]

# GitHub Models endpoint — authenticated with the standard GITHUB_TOKEN.
# Model: gpt-4o-mini balances capability and free-tier rate limits.
# Fallback: "Phi-4" if rate limit is hit (lower tier, higher quota).
GITHUB_MODELS_ENDPOINT = "https://models.inference.ai.azure.com"
MODEL = "gpt-4o-mini"

# Maximum diff length sent to the model (~6 000 tokens budget).
MAX_DIFF_CHARS = 20_000

SYSTEM_PROMPT = """\
You are a code reviewer for the EBS-LLM project, an epidemiological \
event-based surveillance pipeline.

Review the pull request diff below. Focus on:
- Code correctness and potential bugs
- Adherence to project conventions: Google docstrings, ruff linting, uv for deps
- Pipeline consistency: LLM structured output via instructor+Pydantic, SQLite storage
- Security issues (no hardcoded secrets, no SQL injection)
- Anything that could break the Ollama/qwen2.5:3b integration

Be concise. Use markdown. Group feedback by file. Skip trivial style comments.
If the diff looks good, say so briefly."""


# ── Fetch diff ────────────────────────────────────────────────────────────────

def get_diff() -> str:
    """Fetch the PR diff from the GitHub REST API."""
    url = f"https://api.github.com/repos/{REPO}/compare/{BASE_SHA}...{HEAD_SHA}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3.diff",
    }
    response = httpx.get(url, headers=headers, timeout=30)
    response.raise_for_status()
    return response.text


# ── Call GitHub Models ─────────────────────────────────────────────────────────

def review_diff(diff: str) -> str:
    """Send the diff to GitHub Models and return the review text."""
    client = OpenAI(
        base_url=GITHUB_MODELS_ENDPOINT,
        api_key=GITHUB_TOKEN,
    )

    truncated = diff[:MAX_DIFF_CHARS]
    if len(diff) > MAX_DIFF_CHARS:
        truncated += f"\n\n[Diff truncated — showing first {MAX_DIFF_CHARS} chars]"

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"```diff\n{truncated}\n```"},
        ],
        temperature=0,
        max_tokens=1024,
    )
    return response.choices[0].message.content


# ── Post comment ──────────────────────────────────────────────────────────────

def post_comment(body: str) -> None:
    """Post the review as a PR comment via the GitHub REST API."""
    url = f"https://api.github.com/repos/{REPO}/issues/{PR_NUMBER}/comments"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    payload = {"body": f"### Automated PR Review (GitHub Models / {MODEL})\n\n{body}"}
    response = httpx.post(url, headers=headers, json=payload, timeout=30)
    response.raise_for_status()


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    print(f"Fetching diff for PR #{PR_NUMBER} ({BASE_SHA[:7]}...{HEAD_SHA[:7]})...")
    diff = get_diff()
    print(f"Diff size: {len(diff)} chars")

    if not diff.strip():
        print("Empty diff — nothing to review.")
        sys.exit(0)

    print(f"Sending to GitHub Models ({MODEL})...")
    review = review_diff(diff)
    print("Review generated.")

    post_comment(review)
    print("Comment posted.")


if __name__ == "__main__":
    main()
