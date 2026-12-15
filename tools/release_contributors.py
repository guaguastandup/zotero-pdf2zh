"""Generate series credits from commits reachable at a published stable tag."""
import json
import re
import subprocess
import sys

MARKER = "<!-- series-contributors -->"


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def contributors(repo, tag):
    match = re.fullmatch(r"v(\d+\.\d+)\.\d+", tag)
    if not match:
        raise ValueError("Expected a stable vX.Y.Z release")
    series = match[1]
    tags = run("git", "tag", "--merged", tag, "--sort=-version:refname").splitlines()
    base = next((t for t in tags if re.fullmatch(r"v\d+\.\d+\.\d+", t)
                 and not t.startswith("v" + series + ".")), None)
    commits = run("git", "rev-list", f"{base}..{tag}" if base else tag).splitlines()
    owner, name = repo.split("/")
    people = {owner.lower(): owner}
    for start in range(0, len(commits), 20):
        batch = commits[start:start + 20]
        fields = " ".join('c%d:object(oid:"%s"){... on Commit {authors(first:50){nodes{user{login}}} associatedPullRequests(first:20){nodes{state author{login} mergeCommit{oid}}}}}' % (i, sha)
                          for i, sha in enumerate(batch))
        query = 'query($owner:String!,$name:String!){repository(owner:$owner,name:$name){' + fields + '}}'
        data = json.loads(run("gh", "api", "graphql", "-f", "query=" + query,
                              "-f", "owner=" + owner, "-f", "name=" + name))
        for commit in data["data"]["repository"].values():
            users = [node["user"] for node in commit["authors"]["nodes"]]
            users += [pr["author"] for pr in commit["associatedPullRequests"]["nodes"]
                      if pr["state"] == "MERGED" and (pr["mergeCommit"] or {}).get("oid") in commits]
            for user in users:
                if user and user["login"].lower() not in {"claude", "web-flow"} and not user["login"].endswith("[bot]"):
                    people[user["login"].lower()] = user["login"]
    return series, [owner] + sorted((u for u in people.values() if u != owner), key=str.lower)


def notes_with_credits(body, series, people):
    credits = " · ".join("@" + person for person in people)
    section = f"{MARKER}\n### {series} 系列贡献者 · Series contributors\n\n{credits}\n{MARKER}"
    parts = body.split(MARKER)
    if len(parts) == 3:
        return parts[0] + section + parts[2]
    return body.rstrip() + "\n\n" + section + "\n"


if __name__ == "__main__":
    repo, tag = sys.argv[1:]
    body = json.loads(run("gh", "release", "view", tag, "--repo", repo, "--json", "body"))["body"]
    print(notes_with_credits(body, *contributors(repo, tag)), end="")
