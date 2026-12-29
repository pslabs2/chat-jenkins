"""Plan component CI and propose digest-pinned releases to the infra repository."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ruamel.yaml import YAML

COMPONENTS = ("frontend", "backend")
APP_URL = "https://github.com/pslabs2/chat-jenkins.git"
INFRA_URL = "https://github.com/pslabs2/infra.git"
API = "https://api.github.com/repos/pslabs2/infra"
BRANCH = "jenkins/chat-jenkins-homelab"
VALUES = Path("apps/chat-jenkins/values.yaml")
APPLICATION = Path("clusters/homelab/chat-jenkins.yaml")
STATE = Path(".ci-state")
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
YAML_IO = YAML()
YAML_IO.preserve_quotes = True
YAML_IO.indent(mapping=2, sequence=4, offset=2)


def git(*args, cwd=None, env=None):
    return subprocess.check_output(
        ["git", *args], cwd=cwd, env=env, text=True
    ).strip()


def repository(component):
    return f"ghcr.io/pslabs2/chat-jenkins-{component}"


def snapshot(infra):
    paths = [infra / VALUES, infra / APPLICATION]
    present = [path.is_file() for path in paths]
    if any(present) and not all(present):
        raise RuntimeError("Incomplete onboarding in infra/main; repair it before proceeding.")
    if not any(present):
        return {"values": None, "application": None}
    return {
        key: hashlib.sha256(path.read_bytes()).hexdigest()
        for key, path in zip(("values", "application"), paths, strict=True)
    }


def read_yaml(path):
    with path.open() as stream:
        return YAML_IO.load(stream)


def write_yaml(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as stream:
        YAML_IO.dump(data, stream)


def clone_infra(path):
    git("clone", "--depth", "1", "--branch", "main", "--no-tags", INFRA_URL, str(path))


def changed(base, head, paths):
    result = subprocess.run(["git", "diff", "--quiet", base, head, "--", *paths])
    if result.returncode not in (0, 1):
        raise RuntimeError(f"git diff failed for {paths}")
    return result.returncode == 1


def have_commit(sha):
    return subprocess.run(
        ["git", "cat-file", "-e", f"{sha}^{{commit}}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode == 0


def release_components(infra, head):
    if not (infra / VALUES).exists():
        return list(COMPONENTS)
    values = read_yaml(infra / VALUES)
    releases = []
    for name in COMPONENTS:
        image = values["components"][name]["image"]
        tag = str(image.get("tag", ""))
        sha = tag.removeprefix("sha-")
        # Unknown/legacy tags or missing digests cannot prove an image is current.
        if (
            image.get("repository") != repository(name)
            or not tag.startswith("sha-")
            or not SHA.fullmatch(sha)
            or not DIGEST.fullmatch(str(image.get("digest", "")))
            or not have_commit(sha)
            or changed(sha, head, [f"{name}/"])
        ):
            releases.append(name)
    return releases


def make_plan():
    head = git("rev-parse", "HEAD")
    branch = os.environ.get("BRANCH_NAME")
    pr = os.environ.get("CHANGE_ID")
    plan = {"source": head, "test": [], "release": [], "snapshot": None}
    if pr:
        target = os.environ["CHANGE_TARGET"]
        git("check-ref-format", f"refs/heads/{target}")
        # Compare the checked-out PR revision to its target, including first PR builds.
        # If a shallow clone or transient fetch prevents a reliable diff, test both.
        try:
            git("fetch", "--no-tags", APP_URL,
                f"+refs/heads/{target}:refs/remotes/origin/ci-target")
            base = git("merge-base", head, "refs/remotes/origin/ci-target")
        except subprocess.CalledProcessError:
            plan["test"] = list(COMPONENTS)
        else:
            shared = changed(base, head, ["Jenkinsfile", "ci/", "deploy/"])
            plan["test"] = [
                name for name in COMPONENTS
                if shared or changed(base, head, [f"{name}/"])
            ]
    elif branch == "main":
        # Compare with the *approved* version, not just the immediately previous
        # commit. This recovers failed releases and carries pending changes forward.
        if git("rev-parse", "--is-shallow-repository") == "true":
            try:
                git("fetch", "--unshallow", "--no-tags", APP_URL, "main")
            except subprocess.CalledProcessError:
                print("Shallow history unavailable; unknown baselines will rebuild.")
        with tempfile.TemporaryDirectory() as tmp:
            infra = Path(tmp) / "infra"
            clone_infra(infra)
            plan["snapshot"] = snapshot(infra)
            plan["release"] = release_components(infra, head)
            plan["test"] = plan["release"].copy()
    else:
        # Unexpected branches may run CI but never get release privileges.
        plan["test"] = list(COMPONENTS)
    return plan


def check_main(head):
    if os.environ.get("BRANCH_NAME") != "main" or os.environ.get("CHANGE_ID"):
        raise RuntimeError("Only a trusted main build may propose a deployment.")
    if git("rev-parse", "HEAD") != head:
        raise RuntimeError("Checkout differs from the revision tested by CI.")
    current = git("ls-remote", APP_URL, "refs/heads/main").split()
    if len(current) != 2 or current[0] != head:
        raise RuntimeError("Application main moved; let the newer main build release instead.")


def api(method, suffix, payload=None):
    request = urllib.request.Request(
        API + suffix,
        data=json.dumps(payload).encode() if payload is not None else None,
        method=method,
        headers={
            "Authorization": f"Bearer {os.environ['INFRA_TOKEN']}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API {method} {suffix}: HTTP {exc.code}: "
                           f"{exc.read().decode(errors='replace')}") from None


def open_prs():
    query = urllib.parse.urlencode({
        "state": "open", "head": f"pslabs2:{BRANCH}", "base": "main"
    })
    prs = api("GET", f"/pulls?{query}")
    if len(prs) > 1:
        raise RuntimeError("Multiple deployment PRs found; resolve them manually.")
    return prs


def image_updates(plan, state=STATE):
    updates = {}
    for component in plan["release"]:
        if component not in COMPONENTS:
            raise RuntimeError(f"Unexpected release component: {component}")
        digest = (state / f"{component}.digest").read_text().strip()
        if not DIGEST.fullmatch(digest):
            raise RuntimeError(f"Invalid published digest for {component}")
        updates[component] = {
            "repository": repository(component),
            "tag": f"sha-{plan['source']}",
            "digest": digest,
        }
    return updates


def update_manifests(infra, plan, updates):
    first_release = plan["snapshot"]["values"] is None
    if first_release:
        if set(updates) != set(COMPONENTS):
            raise RuntimeError("First deployment requires both scanned images.")
        values = read_yaml(Path("deploy/values.yaml"))
        (infra / APPLICATION).parent.mkdir(parents=True, exist_ok=True)
        (infra / APPLICATION).write_bytes(Path("deploy/application.yaml").read_bytes())
    else:
        values = read_yaml(infra / VALUES)
    for component, image in updates.items():
        # Keep existing configuration, comments and all unchanged image references.
        values["components"][component].setdefault("image", {}).update(image)
    if updates:
        write_yaml(infra / VALUES, values)


def push_branch(infra, head):
    # The dedicated bot branch is regenerated from infra/main. A lease prevents
    # overwriting a concurrent change between the read and push. Never push main.
    ref = f"refs/heads/{BRANCH}"
    existing = git("ls-remote", "origin", ref, cwd=infra).split()
    previous = existing[0] if existing else ""
    with tempfile.TemporaryDirectory() as tmp:
        askpass = Path(tmp) / "askpass"
        askpass.write_text(
            '#!/bin/sh\ncase "$1" in\n*Username*) printf "%s\\n" x-access-token;;\n'
            '*Password*) printf "%s\\n" "$INFRA_TOKEN";;\n*) exit 1;;\nesac\n'
        )
        askpass.chmod(0o700)
        env = {**os.environ, "GIT_ASKPASS": str(askpass), "GIT_TERMINAL_PROMPT": "0"}
        check_main(head)
        git("-c", "credential.helper=", "push", f"--force-with-lease={ref}:{previous}",
            "origin", f"HEAD:{ref}", cwd=infra, env=env)


def propose(plan):
    head = plan["source"]
    check_main(head)
    updates = image_updates(plan)
    with tempfile.TemporaryDirectory() as tmp:
        infra = Path(tmp) / "infra"
        clone_infra(infra)
        if snapshot(infra) != plan["snapshot"]:
            raise RuntimeError("Deployment config changed since CI planning; rerun main.")
        if not updates:
            # A later main commit may have reverted all pending changes. Do not leave
            # an open PR that would deploy an obsolete revision.
            for pr in open_prs():
                check_main(head)
                api("PATCH", f"/pulls/{pr['number']}", {"state": "closed"})
                print(f"Closed obsolete deployment PR: {pr['html_url']}")
            print("No component changes relative to approved image revisions.")
            return
        update_manifests(infra, plan, updates)
        git("add", "--", str(VALUES), str(APPLICATION), cwd=infra)
        if not git("status", "--porcelain", cwd=infra):
            print("No infrastructure changes needed.")
            return
        git("-c", "user.name=Jenkins", "-c", "user.email=jenkins@users.noreply.github.com",
            "commit", "-m", f"deploy(chat-jenkins): {head[:12]}", cwd=infra)
        push_branch(infra, head)

    lines = [
        f"Jenkins verified application commit: [{head}](https://github.com/pslabs2/chat-jenkins/commit/{head})",
        "",
        "Published images (Trivy HIGH/CRITICAL gate passed):",
        *[f"- `{image['repository']}@{image['digest']}`" for image in updates.values()],
        "",
        f"Jenkins build: {os.environ.get('BUILD_URL', 'see Jenkins')}",
        "",
        "Review the latest diff and merge manually to let Argo CD deploy. "
        "Do not edit this generated branch; it is refreshed by later main builds.",
    ]
    payload = {
        "title": f"deploy(chat-jenkins): {head[:12]}",
        "body": "\n".join(lines),
    }
    prs = open_prs()
    if prs:
        pr = api("PATCH", f"/pulls/{prs[0]['number']}", payload)
    else:
        pr = api("POST", "/pulls", {**payload, "head": BRANCH, "base": "main"})
    print(f"Awaiting manual approval: {pr['html_url']}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("plan", "propose"))
    args = parser.parse_args()
    if args.action == "plan":
        plan = make_plan()
        STATE.mkdir(exist_ok=True)
        (STATE / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
        print(json.dumps(plan, indent=2))
    else:
        propose(json.loads((STATE / "plan.json").read_text()))


if __name__ == "__main__":
    main()
