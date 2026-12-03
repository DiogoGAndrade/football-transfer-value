# Static application

Plain HTML, CSS and one script, with no library, build step or network request.
The numbers come from `data.js`.

Live: <https://football-transfer-value.pages.dev/>

## Run it locally

Opening `index.html` directly in a browser works (checked in Chrome). The
supported alternative is a local web server, from the repository root:

```powershell
py -3.11 -m http.server 8000 --directory site
```

then open `http://localhost:8000`.

## What it contains

`data.js` holds **aggregates only**: no player, club or individual deal, and no
prediction for one. The slider is arithmetic on a hypothetical expectation, not
an estimator. A "try your own player" estimator has not been built or tested.

## Rebuilding the data

`scripts/export_site.py` writes `data.js` and `reports/site_aggregates.md` from
`reports/` and the holdout predictions of the one final run. Those predictions
are private, so this step cannot be run from the public repository. The export
fits, retunes and scores nothing, and refuses to write if a name or deal
identifier would appear.

Sentences get their numbers from `data.js` through `data-v` attributes. Audit
facts typed into the page are checked against the audit report by the tests.
Other prose summarises the reports and must be reread if they change.

## Hosting

`_headers` sets the security headers on Cloudflare Pages, including a content
security policy that allows only the page's own files. `404.html` is the
not-found page. This README is not deployed.
