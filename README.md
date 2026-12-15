# Playbook keep-alive

A GitHub Actions job that keeps a Playbook workspace showing regular activity.
It runs every Sunday and Wednesday at 9:00 AM IST.

Each run views one asset, adds the tag `claude-keepalive` to it, then removes
the tag again. Nothing is uploaded, moved, shared, published or deleted.

## Setup (about 5 minutes)

1. Create a **private** GitHub repo (for example `playbook-keepalive`) and add
   these files at the same paths:
   - `keepalive.py`
   - `.github/workflows/playbook-keepalive.yml`
2. In Playbook, open the **Developer** tab in the workspace sidebar and create
   an API token. If it shows an expiry date, note it. Tokens on the free plan
   expire after 30 days.
3. In the GitHub repo, go to **Settings → Secrets and variables → Actions →
   New repository secret**. Name it `PLAYBOOK_TOKEN` and paste the token.
4. Optional: if the token can see more than one workspace, add a repository
   **variable** `PLAYBOOK_ORG` set to the workspace slug. The first run's log
   lists the slugs it can see.
5. Open **Actions → Playbook keep-alive → Run workflow** to test it. A green
   run that ends with "Done. Activity recorded." means it works.

## When something goes wrong

GitHub emails you when a run fails. The log says why:

- **401**: the token expired or was revoked. Create a new one and update the
  secret.
- **402**: the monthly API allowance is used up. The next run after the reset
  works again.

## Notes

- Keep the repo private. GitHub turns off scheduled jobs in public repos after
  60 days with no commits.
- The job uses well under a minute of GitHub Actions time per run.
- To stop it, disable the workflow in the Actions tab or delete the repo.
