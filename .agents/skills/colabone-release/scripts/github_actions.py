#!/usr/bin/env python3
"""Inspect ColabOne GitHub Actions release runs, retry failed jobs, and verify GitHub Releases."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request


_SEMVER_CORE = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
_SEMVER_PRERELEASE = (
    r"(?:-(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*)?"
)
COLABONE_RELEASE_TAG_RE = re.compile(rf"^v({_SEMVER_CORE}{_SEMVER_PRERELEASE})$")
COLABONE_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
COLABONE_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
COLABONE_ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
COLABONE_WORKFLOW_CHOICES = ("release.yml", "ci.yml")
COLABONE_EVENT_CHOICES = ("push", "workflow_dispatch")
COLABONE_PREFLIGHT_JOBS = (
    ("ubuntu-latest", "verify (ubuntu-latest)"),
    ("e2e-ubuntu-1/3", "e2e (ubuntu-latest, 1/3)"),
    ("e2e-ubuntu-2/3", "e2e (ubuntu-latest, 2/3)"),
    ("e2e-ubuntu-3/3", "e2e (ubuntu-latest, 3/3)"),
    ("windows-latest", "check (windows-latest)"),
    ("macos-latest", "check (macos-latest)"),
)
COLABONE_PREFLIGHT_PLATFORMS = tuple(key for key, _ in COLABONE_PREFLIGHT_JOBS)
COLABONE_ACTIVE_RUN_STATUSES = frozenset(
    {"queued", "in_progress", "waiting", "requested", "pending"}
)


class ColabOneActionsError(Exception):
    def __init__(self, code: str, **details):
        super().__init__(code)
        self.details = {"code": code, **details}


def colabone_expected_release_assets(tag: str) -> list[str]:
    match = COLABONE_RELEASE_TAG_RE.fullmatch(tag)
    if match is None:
        raise ColabOneActionsError("invalid_release_tag", tag=tag)
    version = match.group(1)
    return [
        f"ColabOne-{version}-windows-x64-setup.exe",
        f"ColabOne-{version}-macos-arm64.dmg",
        f"colabone-{version}-windows-amd64.tar.gz",
        f"colabone-{version}-darwin-arm64.tar.gz",
        "update-windows-amd64.json",
        "update-darwin-arm64.json",
        "SHA256SUMS.txt",
    ]


def colabone_run_command(
    root: Path, args: list[str], *, input_text: str | None = None, env=None
) -> str:
    try:
        result = subprocess.run(
            args,
            cwd=root,
            input=input_text,
            stdin=None if input_text is not None else subprocess.DEVNULL,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
    except FileNotFoundError:
        return ""
    if result.returncode:
        return ""
    return result.stdout.strip()


def colabone_parse_repository(remote: str) -> tuple[str, str]:
    if remote.startswith("git@"):
        match = re.fullmatch(r"git@([^:]+):(.+)", remote)
        if not match:
            raise ColabOneActionsError("invalid_remote")
        host, path = match.groups()
    else:
        parsed = urllib.parse.urlsplit(remote)
        if parsed.scheme not in {"https", "ssh"}:
            raise ColabOneActionsError("unsupported_remote")
        host, path = parsed.hostname, parsed.path
    if host != "github.com":
        raise ColabOneActionsError("unsupported_github_host", host=host)
    path = path.strip("/").removesuffix(".git")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", path):
        raise ColabOneActionsError("invalid_repository")
    return host, path


def colabone_resolve_credential(root: Path, remote: str, host: str) -> str:
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    token = colabone_run_command(root, ["gh", "auth", "token", "--hostname", host])
    if token:
        return token
    if remote.startswith("https://"):
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
        result = colabone_run_command(
            root,
            ["git", "credential", "fill"],
            input_text=f"url={remote}\n\n",
            env=env,
        )
        fields = dict(
            line.split("=", 1) for line in result.splitlines() if "=" in line
        )
        if fields.get("password"):
            return fields["password"]
    raise ColabOneActionsError("credential_unavailable", host=host)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _HTTPSOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ColabOneActionsError("invalid_log_redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class ColabOneActionsClient:
    def __init__(self, repo: str, token: str):
        self.base = f"https://api.github.com/repos/{repo}/"
        self.token = token
        self.opener = urllib.request.build_opener(_NoRedirectHandler)
        self.download_opener = urllib.request.build_opener(_HTTPSOnlyRedirectHandler)

    def request(
        self,
        path: str,
        *,
        method: str = "GET",
        json_body: dict | None = None,
    ):
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ColabOne-release",
        }
        payload = None
        if json_body is not None:
            payload = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.base + path,
            data=payload,
            method=method,
            headers=headers,
        )
        try:
            try:
                response = self.opener.open(request, timeout=30)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                status, headers, raw = response.status, response.headers, response.read()
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            http.client.HTTPException,
        ) as error:
            raise ColabOneActionsError(
                "transport_error", method=method, endpoint=path, reason=str(error)
            ) from error
        if not 200 <= status < 300 and not (status == 302 and method == "GET"):
            raise ColabOneActionsError(
                "http_error",
                status=status,
                method=method,
                endpoint=path,
                response=raw.decode("utf-8", errors="replace"),
                headers=dict(headers),
            )
        return status, headers, raw

    def json(self, path: str) -> dict:
        status, _, raw = self.request(path)
        if status != 200:
            raise ColabOneActionsError("unexpected_status", status=status, endpoint=path)
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeError) as error:
            raise ColabOneActionsError(
                "invalid_json_response",
                endpoint=path,
                response=raw.decode("utf-8", errors="replace"),
            ) from error
        if not isinstance(data, dict):
            raise ColabOneActionsError(
                "invalid_json_response", endpoint=path, response=data
            )
        return data

    def pages(self, path: str, key: str, **filters) -> list[dict]:
        items: list[dict] = []
        page = 1
        while True:
            query = urllib.parse.urlencode({**filters, "per_page": 100, "page": page})
            data = self.json(f"{path}?{query}")
            batch = data.get(key)
            if not isinstance(batch, list) or any(
                not isinstance(item, dict) for item in batch
            ):
                raise ColabOneActionsError(
                    "invalid_page_response", endpoint=path, response=data
                )
            items.extend(batch)
            if len(batch) < 100:
                return items
            page += 1

    def download(self, path: str, output: Path) -> dict:
        # Exclusive creation keeps pre-existing logs intact, including on failure.
        destination = output.open("xb")
        written = 0
        try:
            with destination:
                status, headers, raw = self.request(path)
                if status == 302:
                    url = headers.get("Location", "")
                    parsed = urllib.parse.urlsplit(url)
                    if (
                        parsed.scheme != "https"
                        or not parsed.hostname
                        or parsed.username
                        or parsed.password
                    ):
                        raise ColabOneActionsError("invalid_log_redirect")
                    # Signed storage URLs must be fetched without GitHub credentials
                    # and without allowing redirects to downgrade off HTTPS.
                    with self.download_opener.open(url, timeout=30) as response:
                        while chunk := response.read(256 * 1024):
                            written += destination.write(chunk)
                        expected = response.headers.get("Content-Length")
                        if expected is not None and written != int(expected):
                            raise ColabOneActionsError(
                                "incomplete_log_download",
                                expected=int(expected),
                                actual=written,
                            )
                elif status == 200:
                    written = destination.write(raw)
                else:
                    raise ColabOneActionsError("unexpected_status", status=status)
        except BaseException:
            output.unlink(missing_ok=True)
            raise
        return {"output": str(output.resolve()), "bytes": written}


def colabone_read_run(
    client: ColabOneActionsClient, run_id: int, attempt: int | None = None
) -> dict:
    path = f"actions/runs/{run_id}"
    if attempt is not None:
        path += f"/attempts/{attempt}"
    run = client.json(path)
    if (
        run.get("id") != run_id
        or type(run.get("run_attempt")) is not int
        or run["run_attempt"] < 1
        or (attempt is not None and run["run_attempt"] != attempt)
        or any(
            not isinstance(run.get(key), str)
            for key in ("path", "event", "head_sha", "status")
        )
        or not isinstance(run.get("head_branch"), (str, type(None)))
        or not isinstance(run.get("conclusion"), (str, type(None)))
    ):
        raise ColabOneActionsError("invalid_run_response", endpoint=path, response=run)
    return run


def colabone_validate_branch_name(branch: str) -> str:
    if (
        not branch
        or not COLABONE_BRANCH_RE.fullmatch(branch)
        or branch.startswith(("-", "/"))
        or branch.endswith("/")
        or ".." in branch
        or "//" in branch
    ):
        raise ColabOneActionsError("invalid_branch_name", branch=branch)
    return branch


def colabone_run_matches(
    run: dict,
    workflow: str,
    tag: str,
    sha: str,
    event: str = "push",
) -> bool:
    return (
        isinstance(run.get("path"), str)
        and run["path"].split("@")[0] == f".github/workflows/{workflow}"
        and run.get("event") == event
        and run.get("head_branch") == tag
        and run.get("head_sha") == sha
    )


def colabone_list_runs(
    client: ColabOneActionsClient,
    *,
    workflow: str,
    ref_name: str,
    sha: str,
    event: str = "push",
    created_after: str | None = None,
) -> list[dict]:
    runs = client.pages(
        f"actions/workflows/{workflow}/runs",
        "workflow_runs",
        head_sha=sha,
        branch=ref_name,
        event=event,
    )
    matched = [
        run
        for run in runs
        if colabone_run_matches(run, workflow, ref_name, sha, event=event)
        and (
            created_after is None
            or (
                isinstance(run.get("created_at"), str)
                and run["created_at"] >= created_after
            )
        )
    ]
    matched.sort(
        key=lambda item: (str(item.get("created_at") or ""), int(item.get("id") or 0)),
        reverse=True,
    )
    return matched


def _colabone_extract_preflight_platforms(jobs: list[dict]) -> dict[str, str]:
    platforms: dict[str, str] = {}
    for platform, expected_suffix in COLABONE_PREFLIGHT_JOBS:
        matched_job = next(
            (
                job
                for job in jobs
                if isinstance(job.get("name"), str)
                and (
                    job["name"] == expected_suffix
                    or job["name"].endswith(f"/ {expected_suffix}")
                )
            ),
            None,
        )
        if matched_job is None:
            platforms[platform] = "missing"
        elif matched_job.get("status") == "completed":
            platforms[platform] = str(matched_job.get("conclusion") or "unknown")
        else:
            platforms[platform] = str(matched_job.get("status") or "pending")
    return platforms


def colabone_preflight_status(
    client: ColabOneActionsClient,
    *,
    workflow: str = "ci.yml",
    branch: str = "main",
    sha: str,
    created_after: str | None = None,
) -> dict:
    colabone_validate_branch_name(branch)
    runs = colabone_list_runs(
        client,
        workflow=workflow,
        ref_name=branch,
        sha=sha,
        event="workflow_dispatch",
        created_after=created_after,
    )
    if not runs:
        return {
            "ready": False,
            "state": "missing",
            "workflow": workflow,
            "branch": branch,
            "sha": sha,
            "run": None,
            "platforms": {platform: "missing" for platform in COLABONE_PREFLIGHT_PLATFORMS},
            "jobs": [],
        }
    latest = colabone_show_run(client, int(runs[0]["id"]))
    platforms = _colabone_extract_preflight_platforms(latest.get("jobs", []))
    all_platforms_green = all(
        platforms.get(platform) == "success"
        for platform in COLABONE_PREFLIGHT_PLATFORMS
    )
    ready = (
        latest.get("status") == "completed"
        and latest.get("conclusion") == "success"
        and all_platforms_green
    )
    if ready:
        state = "ready"
    elif latest.get("status") in COLABONE_ACTIVE_RUN_STATUSES:
        state = "in_progress"
    else:
        state = "failed"
    return {
        "ready": ready,
        "state": state,
        "workflow": workflow,
        "branch": branch,
        "sha": sha,
        "run": colabone_summarize_run(latest),
        "platforms": platforms,
        "jobs": latest.get("jobs", []),
    }


def colabone_dispatch_ci(
    client: ColabOneActionsClient,
    *,
    workflow: str = "ci.yml",
    ref: str = "main",
    sha: str,
    force: bool = False,
) -> dict:
    colabone_validate_branch_name(ref)
    if not force:
        existing = colabone_preflight_status(
            client, workflow=workflow, branch=ref, sha=sha
        )
        if existing["ready"]:
            return {
                "dispatched": False,
                "already_passed": True,
                "already_running": False,
                "workflow": workflow,
                "ref": ref,
                "sha": sha,
                "run": existing["run"],
                "platforms": existing["platforms"],
            }
        if existing["state"] == "in_progress":
            return {
                "dispatched": False,
                "already_passed": False,
                "already_running": True,
                "workflow": workflow,
                "ref": ref,
                "sha": sha,
                "run": existing["run"],
                "platforms": existing["platforms"],
            }
    dispatched_at = (
        datetime.now(timezone.utc) - timedelta(seconds=5)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    status, _, raw = client.request(
        f"actions/workflows/{workflow}/dispatches",
        method="POST",
        json_body={"ref": ref, "inputs": {"ref": sha}},
    )
    if status != 204:
        raise ColabOneActionsError(
            "unexpected_status",
            status=status,
            endpoint=f"actions/workflows/{workflow}/dispatches",
            response=raw.decode("utf-8", errors="replace"),
        )
    return {
        "dispatched": True,
        "already_passed": False,
        "already_running": False,
        "workflow": workflow,
        "ref": ref,
        "sha": sha,
        "dispatched_at": dispatched_at,
    }


def colabone_summarize_run(run: dict) -> dict:
    return {
        key: run.get(key)
        for key in (
            "id",
            "run_attempt",
            "path",
            "event",
            "head_branch",
            "head_sha",
            "status",
            "conclusion",
            "html_url",
            "created_at",
            "updated_at",
        )
    }


def colabone_show_run(
    client: ColabOneActionsClient, run_id: int, attempt: int | None = None
) -> dict:
    run = colabone_read_run(client, run_id, attempt)
    result = colabone_summarize_run(run)
    # Attempt-scoped jobs prevent mixing old successes with current failures.
    jobs = client.pages(
        f"actions/runs/{run_id}/attempts/{run['run_attempt']}/jobs", "jobs"
    )
    result["jobs"] = [
        {
            **{
                key: job.get(key)
                for key in (
                    "id",
                    "name",
                    "status",
                    "conclusion",
                    "html_url",
                    "run_attempt",
                )
            },
            "steps": job.get("steps", []),
            "active_steps": [
                step
                for step in job.get("steps", [])
                if isinstance(step, dict) and step.get("status") == "in_progress"
            ],
        }
        for job in jobs
    ]
    return result


def colabone_rerun_failed(
    client: ColabOneActionsClient,
    run_id: int,
    workflow: str,
    tag: str,
    sha: str,
    attempt: int,
    *,
    event: str = "push",
) -> dict:
    path = f"actions/runs/{run_id}"
    before = colabone_read_run(client, run_id)
    if not colabone_run_matches(before, workflow, tag, sha, event=event):
        raise ColabOneActionsError(
            "run_identity_mismatch", run=colabone_summarize_run(before)
        )
    if before["run_attempt"] != attempt:
        raise ColabOneActionsError(
            "run_attempt_changed", run=colabone_summarize_run(before)
        )
    if before["status"] != "completed" or before["conclusion"] not in {
        "failure",
        "timed_out",
    }:
        raise ColabOneActionsError("run_not_failed", run=colabone_summarize_run(before))
    try:
        status, _, raw = client.request(f"{path}/rerun-failed-jobs", method="POST")
        if status != 201:
            raise ColabOneActionsError(
                "unexpected_status",
                status=status,
                response=raw.decode("utf-8", errors="replace"),
            )
    except ColabOneActionsError as error:
        uncertain = error.details["code"] in {"transport_error", "unexpected_status"}
        uncertain = uncertain or (
            error.details["code"] == "http_error"
            and (error.details["status"] == 408 or error.details["status"] >= 500)
        )
        if not uncertain:
            raise
        try:
            current = colabone_read_run(client, run_id)
        except ColabOneActionsError as query_error:
            raise ColabOneActionsError(
                "rerun_outcome_unknown",
                request_error=error.details,
                query_error=query_error.details,
            ) from error
        if current["run_attempt"] > attempt and colabone_run_matches(
            current, workflow, tag, sha, event=event
        ):
            return {
                "accepted": True,
                "observed_after_request_error": True,
                "run": colabone_summarize_run(current),
            }
        raise ColabOneActionsError(
            "rerun_outcome_unknown",
            request_error=error.details,
            run=colabone_summarize_run(current),
        ) from error
    return {"accepted": True, "previous_attempt": attempt, "run_id": run_id}


def _colabone_find_release_including_drafts(
    client: ColabOneActionsClient, tag: str
) -> dict | None:
    page = 1
    while True:
        query = urllib.parse.urlencode({"per_page": 100, "page": page})
        status, _, raw = client.request(f"releases?{query}")
        if status != 200:
            raise ColabOneActionsError(
                "unexpected_status", status=status, endpoint="releases"
            )
        try:
            batch = json.loads(raw)
        except (ValueError, UnicodeError) as error:
            raise ColabOneActionsError(
                "invalid_json_response",
                endpoint="releases",
                response=raw.decode("utf-8", errors="replace"),
            ) from error
        if not isinstance(batch, list) or any(
            not isinstance(item, dict) for item in batch
        ):
            raise ColabOneActionsError(
                "invalid_page_response", endpoint="releases", response=batch
            )
        for item in batch:
            if item.get("tag_name") == tag:
                return item
        if len(batch) < 100:
            return None
        page += 1


def colabone_inspect_release(client: ColabOneActionsClient, tag: str) -> dict:
    expected_assets = colabone_expected_release_assets(tag)
    endpoint = f"releases/tags/{urllib.parse.quote(tag, safe='')}"
    try:
        release = client.json(endpoint)
    except ColabOneActionsError as error:
        if (
            error.details.get("code") == "http_error"
            and error.details.get("status") == 404
        ):
            # GitHub's /releases/tags/{tag} returns 404 for draft releases;
            # fall back to listing releases so draft releases are surfaced accurately.
            draft_match = _colabone_find_release_including_drafts(client, tag)
            if draft_match is None:
                raise
            release = draft_match
        else:
            raise
    assets_raw = release.get("assets")
    if (
        release.get("tag_name") != tag
        or not isinstance(assets_raw, list)
        or any(not isinstance(asset, dict) for asset in assets_raw)
    ):
        raise ColabOneActionsError(
            "invalid_release_response", endpoint=endpoint, response=release
        )

    assets = [
        {
            key: asset.get(key)
            for key in ("id", "name", "size", "state", "browser_download_url")
        }
        for asset in assets_raw
    ]
    by_name = {
        asset["name"]: asset for asset in assets if isinstance(asset.get("name"), str)
    }
    missing_assets = [name for name in expected_assets if name not in by_name]
    incomplete_assets = [
        name
        for name in expected_assets
        if name in by_name
        and (
            by_name[name].get("state") != "uploaded"
            or not isinstance(by_name[name].get("size"), int)
            or by_name[name]["size"] <= 0
        )
    ]
    return {
        **{
            key: release.get(key)
            for key in (
                "id",
                "tag_name",
                "target_commitish",
                "name",
                "body",
                "draft",
                "prerelease",
                "html_url",
                "published_at",
            )
        },
        "assets": assets,
        "expected_assets": expected_assets,
        "missing_assets": missing_assets,
        "incomplete_assets": incomplete_assets,
        "assets_complete": (
            not release.get("draft")
            and not missing_assets
            and not incomplete_assets
        ),
    }


def _positive(value: str) -> int:
    result = int(value)
    if result < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return result


def build_parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument(
        "--repo-root", type=Path, default=Path(__file__).resolve().parents[4]
    )
    commands = result.add_subparsers(dest="operation", required=True)
    for operation in (
        "list",
        "show",
        "logs",
        "rerun-failed",
        "release",
        "dispatch",
        "preflight-status",
    ):
        sub = commands.add_parser(operation)
        if operation in {"list", "rerun-failed"}:
            sub.add_argument(
                "--workflow",
                default="release.yml",
                choices=COLABONE_WORKFLOW_CHOICES,
            )
            ref_group = sub.add_mutually_exclusive_group(required=True)
            ref_group.add_argument("--tag")
            ref_group.add_argument("--branch")
            sub.add_argument("--sha", required=True)
            sub.add_argument("--event", choices=COLABONE_EVENT_CHOICES, default=None)
        if operation == "list":
            sub.add_argument("--created-after", default=None)
        if operation in {"show", "rerun-failed"}:
            sub.add_argument("--run-id", required=True, type=_positive)
            sub.add_argument(
                "--attempt", type=_positive, required=operation == "rerun-failed"
            )
        if operation == "logs":
            group = sub.add_mutually_exclusive_group(required=True)
            group.add_argument("--run-id", type=_positive)
            group.add_argument("--job-id", type=_positive)
            sub.add_argument("--attempt", type=_positive)
            sub.add_argument("--output", type=Path, required=True)
        if operation == "release":
            sub.add_argument("--tag", required=True)
        if operation == "dispatch":
            sub.add_argument("--workflow", default="ci.yml", choices=("ci.yml",))
            sub.add_argument("--ref", default="main")
            sub.add_argument("--sha", required=True)
            sub.add_argument("--force", action="store_true")
        if operation == "preflight-status":
            sub.add_argument("--workflow", default="ci.yml", choices=("ci.yml",))
            sub.add_argument("--branch", default="main")
            sub.add_argument("--sha", required=True)
            sub.add_argument("--created-after", default=None)
            sub.add_argument("--require-green", action="store_true")
    return result


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser()
    args = arguments.parse_args(argv)
    if args.operation == "logs" and bool(args.run_id) != bool(args.attempt):
        arguments.error("run logs require --attempt; job logs do not accept --attempt")
    if args.operation in {"list", "rerun-failed"}:
        if not COLABONE_SHA_RE.fullmatch(args.sha):
            arguments.error("provide a full 40-char commit SHA")
        if args.tag is not None and not COLABONE_RELEASE_TAG_RE.fullmatch(args.tag):
            arguments.error(
                "provide a vMAJOR.MINOR.PATCH[-prerelease] tag and full 40-char commit SHA"
            )
        if args.branch is not None:
            try:
                colabone_validate_branch_name(args.branch)
            except ColabOneActionsError:
                arguments.error(f"invalid branch name: {args.branch}")
    if args.operation in {"dispatch", "preflight-status"}:
        if not COLABONE_SHA_RE.fullmatch(args.sha):
            arguments.error("provide a full 40-char commit SHA")
        ref_value = args.ref if args.operation == "dispatch" else args.branch
        try:
            colabone_validate_branch_name(ref_value)
        except ColabOneActionsError:
            arguments.error(f"invalid branch name: {ref_value}")
    if args.operation in {"list", "preflight-status"} and args.created_after:
        if not COLABONE_ISO_UTC_RE.fullmatch(args.created_after):
            arguments.error(
                "created-after must be a UTC ISO-8601 timestamp like 2026-11-25T09:00:00Z"
            )
    if args.operation == "release" and not COLABONE_RELEASE_TAG_RE.fullmatch(args.tag):
        arguments.error("provide a vMAJOR.MINOR.PATCH[-prerelease] tag")

    try:
        remote = colabone_run_command(
            args.repo_root, ["git", "remote", "get-url", "origin"]
        )
        host, repo = colabone_parse_repository(remote)
        client = ColabOneActionsClient(
            repo, colabone_resolve_credential(args.repo_root, remote, host)
        )
        if args.operation == "list":
            ref_name = args.tag if args.tag is not None else args.branch
            event = (
                args.event
                if args.event is not None
                else ("push" if args.tag is not None else "workflow_dispatch")
            )
            runs = colabone_list_runs(
                client,
                workflow=args.workflow,
                ref_name=ref_name,
                sha=args.sha,
                event=event,
                created_after=args.created_after,
            )
            data = {"runs": [colabone_summarize_run(run) for run in runs]}
        elif args.operation == "show":
            data = colabone_show_run(client, args.run_id, args.attempt)
        elif args.operation == "logs":
            path = (
                f"actions/jobs/{args.job_id}/logs"
                if args.job_id
                else f"actions/runs/{args.run_id}/attempts/{args.attempt}/logs"
            )
            data = client.download(path, args.output)
        elif args.operation == "release":
            data = colabone_inspect_release(client, args.tag)
        elif args.operation == "dispatch":
            data = colabone_dispatch_ci(
                client,
                workflow=args.workflow,
                ref=args.ref,
                sha=args.sha,
                force=args.force,
            )
        elif args.operation == "preflight-status":
            data = colabone_preflight_status(
                client,
                workflow=args.workflow,
                branch=args.branch,
                sha=args.sha,
                created_after=args.created_after,
            )
            if args.require_green and not data["ready"]:
                raise ColabOneActionsError("preflight_not_ready", **data)
        else:
            ref_name = args.tag if args.tag is not None else args.branch
            event = (
                args.event
                if args.event is not None
                else ("push" if args.tag is not None else "workflow_dispatch")
            )
            data = colabone_rerun_failed(
                client,
                args.run_id,
                args.workflow,
                ref_name,
                args.sha,
                args.attempt,
                event=event,
            )
        # Standard ASCII JSON escapes preserve Unicode on non-UTF-8 output pipes.
        print(json.dumps(data))
        return 0
    except ColabOneActionsError as error:
        print(json.dumps({"error": error.details}), file=sys.stderr)
    except (
        OSError,
        ValueError,
        KeyError,
        http.client.HTTPException,
        subprocess.TimeoutExpired,
    ) as error:
        print(
            json.dumps(
                {"error": {"code": "local_or_protocol_error", "reason": str(error)}}
            ),
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
