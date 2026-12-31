---
description: Commit and push a finished feature, then guide its pull request and cleanup
argument-hint: "Spec name, e.g. 06-date-filter-profile"
disable-model-invocation: true
---

Ship the feature for the spec named: $ARGUMENTS

If no spec name was given, work out the spec from the branch name and changes. If that is unclear, ask.

## Step 1: Check

1. Run `git branch --show-current`. If it is `main`, stop and say: "You are on main. Create a feature branch first." Never commit to main.
2. Run `git status --short`, `git diff HEAD` and `git log main..HEAD --oneline`.
3. Run `venv/Scripts/python.exe -m pytest`. If anything fails, stop and report it.
4. Stop if the changes include secrets, a `.env` file or a database file.

## Step 2: Confirm

Write a commit message: `feat:`, `fix:`, `docs:` or `chore:`, lowercase, under 72 characters, no full stop, saying what the user can now do. Show the message, the branch and the files to be committed, pointing out any that look unrelated. Ask for approval and wait.

## Step 3: Commit and push

Add only the approved files by name, commit, then run `git push -u origin <branch>`. Never force-push.

## Step 4: Pull request

Write a title and a description with: what it does, changes, definition of done, and how to test. Tick a definition of done item only if it was actually verified.

- If GitHub tools or the `gh` command are available, create the pull request into `main` and give its link.
- Otherwise, give the user the link `https://github.com/<owner>/<repo>/compare/main...<branch>?expand=1`, using the owner and repo from `git remote get-url origin`, with the title and description to paste.

Then ask the user to review and merge it on GitHub and to say when it is merged. Don't merge it yourself unless they ask.

## Step 5: Clean up, once the user says it is merged

1. Run `git fetch origin` and confirm that `origin/main` contains the feature's changes. If it doesn't, stop.
2. Run `git switch main` and `git pull origin main`.
3. Ask before deleting the feature branch, locally and on GitHub.

Finish with a short list of what was done, and suggest `/create-spec` for the next feature.
