# Standby Watch (free, no AI credits)

A personal monitoring dashboard that runs like any normal website. It does not call Claude or any other AI.
A small Python script collects headlines from RSS/Atom feeds and Google News search feeds for 34 sectors,
saves them to `docs/data/feed.json`, and the page in `docs/` displays them.

    fetch_feeds.py  ->  docs/data/feed.json  ->  docs/index.html

## Fastest way to run it (your own computer, nothing to sign up for)

    python3 fetch_feeds.py          # collect (takes about a minute)
    cd docs && python3 -m http.server 8000
    # open http://localhost:8000

Re-run `fetch_feeds.py` whenever you want fresh data, or schedule it (cron on Mac/Linux, Task Scheduler on Windows).
Opening index.html by double-click will not work, because browsers block it from loading the data file.

## Free hosting that updates itself

1. Create a GitHub repository and upload everything in this folder (keep the `.github` folder).
2. In the repo go to Actions, pick "Update feeds", press "Run workflow". After that it runs every 3 hours.
   Confirm it works by checking that `docs/data/feed.json` has a recent commit.
3. Host the `docs` folder on one of these:
   - **Cloudflare Pages** (free, works with private repos): connect the repo, build command empty, output directory `docs`.
     It redeploys on every data commit. You can put Cloudflare Access (free tier) in front if you want a login.
   - **GitHub Pages**: Settings > Pages > deploy from branch, folder `/docs`. On a free plan the site is public to anyone with the link
     (the page is marked noindex, but that is not access control).

GitHub can pause scheduled workflows on repos with no activity for about 60 days. If the page starts warning that data is old,
re-run the workflow from the Actions tab.

## Changing what it tracks

Edit `feeds.json`. Each sector has:
- `news_query`: a Google News search (supports OR, quotes, `site:example.com`)
- `feeds`: direct RSS/Atom URLs to add (official sources are better than news search where they exist)

## Checking it works

The "Feed health" panel on the page lists any feed that failed on the last run and why. Some official feed URLs change over time;
replace a dead one in `feeds.json` or drop it. If every feed for a sector fails, the page keeps showing that sector's last good data
and marks it.

## What changed from the AI version

- The dashboard shows headlines, sources and links as published. It no longer writes summaries.
- "Query the Desk" is now a keyword search over everything collected. Answering open questions needs an AI model,
  and free AI tiers (Gemini, Groq and similar) have limits and change terms, so they were left out. They can be added later as an optional extra.
