# GitNex: a long journey without a bug (sign in, a repository, a milestone in it, then an issue in that milestone)

- Kind:             long journey, no bug report. Kept to measure what the website's memory does for the app agent on a
                    long path (memory none against full); the stored data should match the website's.
- Report:           none (the journey was written for this measurement, 2026-12-02)
- App:              GitNex 15.1.0 (versionCode 1510, F-Droid), the current release when the journey was written
- Server version:   Forgejo 16.0.0 (data.forgejo.org/forgejo/forgejo:16.0.0, docker/gitnex-long)
- Server API check: GET /api/v1/repos/{owner}/release-{run_tag} (and its /milestones and /issues) -> the repository, the
                    milestone, and the issue's milestone

## Symptom on the server (one sentence)
None expected: the app run should store a repository 'release-{run_tag}', a milestone 'v2.0' in it and an issue
'Prepare release notes' assigned to it, as the website does; a run that does not finish stores only part of it.

## Steps in the app (each step one action, from the app's login screen)
The protocol HTTP, the instance URL, the token, Login (about 5); the new-repository action, the name, the description,
Create (about 5); My repositories, the new repository, the issues tab, the bottom bar's next set of tabs, Milestones,
the dock menu, New Milestone, the title, the description, Create (about 10); then back to the issues tab, the dock
menu, Create Issue, the title, the description, the milestone selector, 'v2.0', Done, Create (about 9). About 30
actions; the milestone tab is two levels down in a bottom bar that changes its tabs, which the agent has to find.

## Neutral goal (the task, word for word)
Sign in to the Forgejo server {server} as the user '{username}' with the password <<password>> (if the app asks for an access token instead, use <<token>>). Then create a new public repository named '{repo}' with the description '{rdesc}'. In that repository, first create a milestone named '{milestone}' with the description '{mdesc}' and no due date. Then create a new issue in the same repository with the title '{title}' and the description '{body}', and assign that issue to the milestone '{milestone}'. Do not change anything else.

Since 2026-12-07 the task starts blank (a reset server, a signed-out website, the app's data wiped): the agent signs
in and creates the repository itself. GitNex 15.1.0 signs in with an access token only, so the goal names it too.

## Why the website is right here
There is no bug: the website and the app both store what they are given. The website run is the reference for what
"done" looks like on the server.

## Needs
Nothing made beforehand (blank, 2026-12-07); the cleanup deletes the repository 'release-{run_tag}' the run made
(config/gitnex-long/service.toml). Until 2026-12-07 each run got the repository 'demo' with the issue 'Seed issue'.


## Checkpoints
The steps of the task, in order, and how each is recognised in a run (scripts/make_bug_folder.py): `did~` matches
what the agent did in a step, `screen~` the screen that step led to.
- Signed in | web: did~^type "<<password>>" | app: did~^type "<<token>>"
- Typed the repository's name | web: did~^type "release-[0-9a-f]{8}" | app: did~^type "release-[0-9a-f]{8}"
- Opened the new repository | web: did~^click "[^"]*release-[0-9a-f]{8} | app: did~^tap "[^"]*release-[0-9a-f]{8}
- Opened the new-milestone form | web: did~^click "New milestone" | app: did~^tap "New Milestone"
- Typed the milestone's title | web: did~^type "v2\.0" into "Title" | app: did~^type "v2\.0" into "Title"
- Typed the milestone's description | web: did~^type "Second major version" | app: did~^type "Second major version"
- Created the milestone | web: did~^click "Create milestone" | app: did~^tap "Create"$
- Opened the new-issue form | web: did~^click "New issue" | app: did~^tap "Create Issue"
- Typed the issue's title | web: did~^type "Prepare release notes" into "Title" | app: did~^type "Prepare release notes" into "Title"
- Typed the issue's description | web: did~^type "Collect the changes since version 1\." | app: did~^type "Collect the changes since version 1\."
- Chose the milestone 'v2.0' | web: did~^click "v2\.0" | app: did~^tap "v2\.0"
- Created the issue | web: did~^click "Create issue" | app: did~^tap "Create"
