# Discogs Wrapped

A static, collection-led year-end recap for any Discogs library. Rankings use distinct albums in the collection, so duplicate pressings do not inflate artist counts. No studio-discography matching or MusicBrainz setup is required.

![Example Discogs Wrapped page showing collection stats, album artwork collages, and yearly artist leaders](assets/wrapped-preview.png)

## Collection inputs

Use one source per build. Python 3.10+ is required; the generator uses only the standard library.

```sh
python3 wrapped.py --json path/to/discogs-collection.json --out dist
python3 wrapped.py --csv path/to/discogs-collection.csv --out dist
python3 wrapped.py --username YOUR_DISCOGS_USERNAME --out dist
```

Generate a set of year-specific recaps from the same source with `--years`. A range creates `dist/YEAR/index.html` pages, a root page that opens the newest recap, and navigation between years:

```sh
python3 wrapped.py --json path/to/discogs-collection.json --years 2022-2026 --out dist
```

You can also pass comma-separated years, such as `--years 2022,2024,2026`. Use `--year 2024` for one recap at `dist/index.html`. Historical pages estimate each year's collection from currently held records with a Discogs Date Added on or before that year; removed records and records without dates cannot be reconstructed. With `--ai`, a separate short story is generated for each year.

Discogs requires an authenticated API request even for public collections, so `--username` needs a valid `DISCOGS_TOKEN` environment variable. If you do not want to use a PAT, use a CSV or JSON export. `Date Added` tracks when an item was added to Discogs, not necessarily when it was purchased.

## Collection leaders and artwork

The recap highlights the artist with the most distinct albums across the collection, plus the top artist for each of the last five years. Yearly rankings count unique album/master IDs added to Discogs during that calendar year. Each leader gets an artwork collage when cover URLs are present in the source data. JSON and API sources usually include cover URLs; CSV exports may not.

The searchable album browser is included by default. It has artist filters, cover art, pressing counts, and Discogs links:

```sh
python3 wrapped.py --json path/to/discogs-collection.json --out dist
```

Use `--no-library` for a smaller recap without the searchable album list. The full list is embedded in the generated HTML. Review the page before publishing it publicly.

## Optional AI narration

AI is off by default. Choose `--ai openai` or `--ai claude`; set `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in the environment. Optional `OPENAI_MODEL` and `ANTHROPIC_MODEL` variables select a model. Only aggregate counts, top artist names and style counts are sent for the short narrative. The collection rankings and artwork collages do not need AI.

## Output and publishing

- **Local HTML:** open `dist/index.html`; no GitHub account or AI key is needed.
- **Public Pages:** configure the repository Pages source as GitHub Actions in Settings → Pages, add `DISCOGS_TOKEN` as a repository secret, and run the `Build and publish` workflow. The `include_library` option defaults to on and can be turned off for a smaller page.
- **Private Pages:** the account or organization plan must support privately published Pages. Repository privacy alone does not make the Pages site private.

The workflow runs manually for a Discogs API source. Add `DISCOGS_TOKEN` as a secret, plus optional `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`; set `DISCOGS_USERNAME` as a secret or enter a username in the workflow. Leave the workflow's `years` field blank for the last five years, or enter a range such as `2022-2026`. GitHub's manual workflow form cannot upload a CSV, so CSV input is local: generate and review `dist/`, then force-add it (`git add -f dist`), commit, and push to `main` for Pages deployment. Collection CSV/JSON source files are ignored by Git and should not be committed.

The generated page includes Discogs’ required API attribution notice. Never put API keys in workflow inputs, source files or committed `.env` files. A public page reveals artist rankings and leader collages; review before publishing.

## Forking or cloning

Use GitHub's **Fork** or **Use this template** button. For a local clone, copy the HTTPS or SSH URL shown by GitHub for your own fork, then run:

```sh
git clone YOUR_REPOSITORY_URL
cd discogs-wrapped
```
