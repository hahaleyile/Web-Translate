#!/usr/bin/env python3
"""Sync GitHub Issue status columns in a user-level GitHub Project v2 via GraphQL.

Uses only the Python standard library so GitHub Actions workflows can run it
without installing extra packages. Uses `addProjectV2ItemById` (idempotent) to
obtain the Project item ID in O(1) without paginating existing board items.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from typing import Any, Callable

LINKED_ISSUE_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)\b",
    re.IGNORECASE,
)

LABEL_TO_ISSUE_STATUS: dict[str, str] = {
    "needs-manual": "Manual Review",
    "in-review": "In Progress",
    "to-translate": "Todo",
    "published": "Done",
}

GRAPHQL_URL = "https://api.github.com/graphql"

QUERY_PROJECT_META = """
query($owner: String!, $projectNumber: Int!) {
  user(login: $owner) {
    projectV2(number: $projectNumber) {
      id
      title
      field(name: "Status") {
        ... on ProjectV2SingleSelectField {
          id
          options {
            id
            name
          }
        }
      }
    }
  }
}
"""

QUERY_ISSUE_NODE_ID = """
query($repoOwner: String!, $repoName: String!, $issueNumber: Int!) {
  repository(owner: $repoOwner, name: $repoName) {
    issue(number: $issueNumber) {
      id
      title
    }
  }
}
"""

MUTATION_ADD_ITEM = """
mutation($projectId: ID!, $contentId: ID!) {
  addProjectV2ItemById(input: {projectId: $projectId, contentId: $contentId}) {
    item {
      id
    }
  }
}
"""

MUTATION_UPDATE_STATUS = """
mutation($projectId: ID!, $itemId: ID!, $fieldId: ID!, $optionId: String!) {
  updateProjectV2ItemFieldValue(
    input: {
      projectId: $projectId
      itemId: $itemId
      fieldId: $fieldId
      value: {singleSelectOptionId: $optionId}
    }
  ) {
    projectV2Item {
      id
    }
  }
}
"""


def extract_linked_issue_numbers(text: str) -> list[int]:
    """Extract unique linked issue numbers from closing keywords (e.g. `Closes #12`)."""
    seen: set[int] = set()
    result: list[int] = []
    for match in LINKED_ISSUE_RE.finditer(text or ""):
        num = int(match.group(1))
        if num not in seen:
            seen.add(num)
            result.append(num)
    return result


def resolve_status_option(options: list[dict[str, str]], target_name: str) -> dict[str, str]:
    """Match a Project Status single-select option by name (exact case-insensitive, then unique substring)."""
    needle = (target_name or "").strip().lower()
    if not needle:
        raise ValueError("Target status name cannot be empty.")

    for opt in options:
        if (opt.get("name") or "").strip().lower() == needle:
            return opt

    partial = [opt for opt in options if needle in (opt.get("name") or "").strip().lower()]
    if len(partial) == 1:
        return partial[0]

    available = ", ".join(opt.get("name", "") for opt in options)
    raise ValueError(f"Status option {target_name!r} not found in Project. Available: [{available}]")


def default_graphql_request(
    token: str,
    query: str,
    variables: dict[str, Any],
    *,
    endpoint: str = GRAPHQL_URL,
    timeout: int = 20,
) -> dict[str, Any]:
    """Execute a GitHub GraphQL request and return the parsed `data` dictionary."""
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "Web-Translate-Project-Sync",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {detail}") from exc

    if body.get("errors"):
        messages = "; ".join(str(err.get("message", err)) for err in body["errors"])
        raise RuntimeError(f"GitHub GraphQL error: {messages}")
    return body.get("data") or {}


def sync_issues_to_status(
    *,
    token: str,
    project_owner: str,
    project_number: int,
    repository: str,
    issue_numbers: list[int],
    target_status: str,
    graphql_fn: Callable[[str, str, dict[str, Any]], dict[str, Any]] = default_graphql_request,
) -> dict[str, Any]:
    """Move one or more repository issues to `target_status` in the specified user Project v2."""
    if "/" not in repository:
        raise ValueError(f"Expected repository in 'owner/name' format, got: {repository!r}")
    repo_owner, repo_name = repository.split("/", 1)

    unique_issues = list(dict.fromkeys(int(n) for n in issue_numbers if int(n) > 0))
    if not unique_issues:
        return {"updated": [], "status": target_status, "skipped": True, "reason": "no_issues"}

    meta_data = graphql_fn(
        token,
        QUERY_PROJECT_META,
        {"owner": project_owner, "projectNumber": int(project_number)},
    )
    project = ((meta_data.get("user") or {}).get("projectV2")) or None
    if not project:
        raise RuntimeError(
            f"Project #{project_number} for user '{project_owner}' not found or token lacks `project` scope."
        )

    status_field = project.get("field") or {}
    field_id = status_field.get("id")
    options = status_field.get("options") or []
    if not field_id or not options:
        raise RuntimeError(f"Status single-select field not found on Project #{project_number}.")

    chosen_opt = resolve_status_option(options, target_status)
    project_id = project["id"]
    updated: list[dict[str, Any]] = []

    for issue_num in unique_issues:
        issue_data = graphql_fn(
            token,
            QUERY_ISSUE_NODE_ID,
            {"repoOwner": repo_owner, "repoName": repo_name, "issueNumber": issue_num},
        )
        issue_node = ((issue_data.get("repository") or {}).get("issue")) or None
        if not issue_node or not issue_node.get("id"):
            raise RuntimeError(f"Issue #{issue_num} not found in {repository}.")

        add_data = graphql_fn(
            token,
            MUTATION_ADD_ITEM,
            {"projectId": project_id, "contentId": issue_node["id"]},
        )
        item_id = (((add_data.get("addProjectV2ItemById") or {}).get("item")) or {}).get("id")
        if not item_id:
            raise RuntimeError(f"Failed to add/locate Issue #{issue_num} in Project #{project_number}.")

        graphql_fn(
            token,
            MUTATION_UPDATE_STATUS,
            {
                "projectId": project_id,
                "itemId": item_id,
                "fieldId": field_id,
                "optionId": chosen_opt["id"],
            },
        )
        updated.append(
            {
                "issue_number": issue_num,
                "item_id": item_id,
                "status": chosen_opt["name"],
            }
        )

    return {
        "project_number": project_number,
        "project_title": project.get("title", ""),
        "status": chosen_opt["name"],
        "updated": updated,
        "skipped": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sync GitHub Issue card status in a user GitHub Project v2."
    )
    parser.add_argument("--project-owner", default="hahaleyile", help="GitHub username owning the Project")
    parser.add_argument("--project-number", type=int, default=3, help="GitHub Project v2 number (default: 3)")
    parser.add_argument(
        "--repository",
        default=os.environ.get("GITHUB_REPOSITORY", "hahaleyile/Web-Translate"),
        help="Repository in owner/repo format",
    )
    parser.add_argument("--status", help="Target Project Status column name (e.g. 'Manual Review')")
    parser.add_argument("--label", help="Map an Issue label (needs-manual/in-review/to-translate/published) to status")
    parser.add_argument("--issue", type=int, action="append", default=[], help="Issue number (repeatable)")
    parser.add_argument("--pr-body-env", help="Env var name containing PR body to extract `Closes #N` issues from")
    parser.add_argument("--token-env", default="PROJECT_TOKEN", help="Env var holding PAT with `project` scope")
    parser.add_argument(
        "--optional",
        action="store_true",
        help="Exit 0 cleanly with a notice if token env var is unset or empty",
    )
    args = parser.parse_args(argv)

    target_status = args.status
    if not target_status and args.label:
        target_status = LABEL_TO_ISSUE_STATUS.get(args.label.strip().lower())
    if not target_status:
        print(
            json.dumps({"skipped": True, "reason": "unmapped_label", "label": args.label}, ensure_ascii=False)
        )
        return 0

    issue_numbers = list(args.issue)
    if args.pr_body_env:
        body = os.environ.get(args.pr_body_env, "")
        issue_numbers.extend(extract_linked_issue_numbers(body))

    if not issue_numbers:
        print(json.dumps({"skipped": True, "reason": "no_linked_issues"}, ensure_ascii=False))
        return 0

    token = (os.environ.get(args.token_env) or "").strip()
    if not token:
        msg = f"Environment variable `{args.token_env}` is not configured; skipping Project #{args.project_number} board sync."
        if args.optional:
            print(msg, file=sys.stderr)
            print(json.dumps({"skipped": True, "reason": "missing_token"}, ensure_ascii=False))
            return 0
        print(f"Error: {msg}", file=sys.stderr)
        return 1

    result = sync_issues_to_status(
        token=token,
        project_owner=args.project_owner,
        project_number=args.project_number,
        repository=args.repository,
        issue_numbers=issue_numbers,
        target_status=target_status,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
