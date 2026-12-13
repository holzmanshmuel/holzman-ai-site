# holzman-ai-site

The source of https://holzman.ai: hand-written pages plus a small Cloudflare Worker.

## Before you change anything
- **This repository is public.** Anyone can read every file and every commit.
  - Never commit client names, personal details, secrets, webhook addresses or internal notes.
  - Check both Latin and Hebrew text before pushing.
- **A merge to the main branch is the deploy.** Cloudflare publishes the whole tree every time. There is no staging step, so work on a branch and open a pull request.
- **Every file in the repository is served as part of the site, including files in folders,** unless the asset ignore list names it or its folder. Add any new repo-only file or folder (notes, tooling, tests) to that list in the same change.

## What is here
- The pages, styles, script and images that make up the site.
- A small Worker. It serves those files and accepts the homepage contact form. The form's destination is kept as a Worker secret and never appears in this repository.
- A date check for the "current as of" line on the page for AI agents. It runs on every pull request.
- The menu and footer are copied into every page. When you change one, change all of them.
- A menu, footer and link check. It runs on every pull request and fails when one page was missed, or when an internal link points at nothing the site serves. It also checks the site's own addresses in page metadata (preview images, page addresses) and in the sitemap. Pages that differ on purpose are listed in the check's exceptions file, each with its reason.
- A content check (`public-wording` in CI). It runs on every pull request and fails when a listed term appears in any file or file name, in the pull request's title, body or branch name, or in a commit message.
