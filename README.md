# Headcount

Headcount counts the real users of on-chain products. Each product gets one figure, a conservative minimum,
published with a proof hash and the evidence behind it.

**Site:** https://nikifers85.github.io/headcount/

![Headcount: wallets are cheap, real users aren't](assets/og.png)

First census: Robinhood Chain, 16 Nov to 16 Dec 2026.

Headcount is an independent project. It is not affiliated with Robinhood, Arbitrum, Uniswap or any product listed
on the site.

## Is your product listed?

- **Confirm your entry.** On the [declaration page](https://nikifers85.github.io/headcount/declare.html), sign with
  the address that deployed one of your contracts or with its current `owner()`, or publish a `headcount.json` file
  in the repository that your product page cites. Then open an issue here with the result.
- **Ask for a correction.** [Open an issue](https://github.com/nikifers85/headcount/issues) or write to
  [@rmendezz__ on X](https://x.com/rmendezz__). Each change is dated on the product page.

## How it is counted

The [method page](https://nikifers85.github.io/headcount/method.html) has the rules. In short: find the real sender
of every transaction, keep the wallets active on two or more days, group the wallets that belong together, and
leave the team out.

## What is in this repository

- `main`: the generator of the site (`build.py`), its checks (`tests/`) and the accepted declarations
  (`declarations/`).
- `gh-pages`: the site as published, with the data files under `data/`.

The measurement engine is not in this repository yet. The site is built from the engine's output at a fixed commit
(`motor_commit` in `config.json`), and every published figure can be checked against the proof and evidence files
on the site.

## Licence

Code: MIT (`LICENSE`). Data: CC BY 4.0 (`LICENSE-DATA.md`). Typefaces: SIL Open Font License 1.1 (`assets/fonts/`).

---

# Working on the site

Plain HTML/CSS/JS, no external resources (the two typefaces are files of the site). Every link inside the site is
relative, so it works at the root of a domain or in a subfolder; `dist/index.html` works when opened from disk, also
without JavaScript (JS only adds search and sorting).

## Build

```
python build.py                  # writes dist/  (Python 3 stdlib; eth-account only if declarations/ has files)
python -m pytest -q tests        # 35 checks, no network (pytest, eth-hash, eth-account, Pillow; Node for one check)
python capturas.py               # assets/og.png and screenshots in capturas/ with the installed Edge, headless
python capturas.py og.png        # only the share image (then rebuild, or copy it to dist/assets)
```

`build.py` reads `../motor` (the engine, not public yet) with `git show <commit>`: `fichas/*.json`,
`censo/censo.csv` and `motor/prueba.py` (the engine's own `canonica()` writes the bytes of each
`data/<slug>.proof.json`). The engine folder is never written. The output is deterministic: the date in the footer
is the date of the engine commit, not the build time. `dist/` and `capturas/` are not tracked.

## Publishing

The site is the `gh-pages` branch, served by GitHub Pages. Commit and push `main` first, so the source of what is
published is public too.

```
python build.py
python -m pytest -q tests
python -m ghp_import -n -p -m "Headcount: site of <date>" dist    # commits dist/ to gh-pages and pushes it
```

## Design

One dot is one wallet. Every figure of the site is drawn as dots of four tones, always with the same meaning:

| tone | meaning | variable in `assets/style.css` |
|---|---|---|
| pale red | seen on one day | `--pale` |
| small ink dot | team, left out | `--ink` |
| red | came back, grouped with others | `--red` |
| blue | real users | `--accent` |

- `build.py`, section «dot fields»: `tone_counts` turns the four figures of a sheet into dots per tone,
  `field_blocks` tiles them as rectangles of a CSS grid, and `fields` writes each field twice: a wide one, filled
  column by column, and a narrow one for phones, filled row by row. `style.css` shows one of them and sets the dot
  pitch (`--p`) per screen width, always a whole number of pixels. The home page draws the whole census
  (`TOTAL_COLS` columns), each product page its own wallets, and the ranking 100 dots per product (`per100`).
- The tests count the dots of every field against the sheets (`test_home_field_shows_the_totals`,
  `test_sheet_fields_show_the_sheet`, `test_ranking_dots_are_out_of_100`).
- Colours only through the variables of the two `:root` blocks (light and dark); `test_contrast_aa` reads them. The
  «How it's counted» band uses the `--band-*` variables in both modes.
- Typefaces: Jost (text and figures) and DM Mono (addresses, hashes and code), both under the SIL Open Font License
  1.1, as `assets/fonts/*.woff2` with their licences beside them (from the npm packages `@fontsource-variable/jost`
  5.3.1 and `@fontsource/dm-mono` 5.3.1). Jost has no «≥» glyph: the browser takes it from a system face.
- Motion: on load the red and the blue dots take their colour (0.7 s); nothing moves with «reduce motion» on.
- `capturas.py` shoots with reduced motion forced, so the dots are in their final colours. `HEADCOUNT_BROWSER` and
  `HEADCOUNT_BROWSER_ARGS` point it at another Chromium browser.
- Badges carry a 1 px light rim, so they also read on dark pages.
- The wordmark draws its first «o» as a dot. The letter stays in the markup, visually hidden, so the name reads
  whole as plain text; the link carries the name as its label.

## When the sheets change

1. Commit the new sheets in `../motor`.
2. Set `motor_commit` in `config.json` to that commit.
3. A new sheet needs a display name in `names.json` (an empty name means: the verified name of the implementation,
   else `Proxy 0x1234…`). New Spanish texts in the sheets (category, contract origin, token warning) stop the build
   with an «untranslated» message: add the translation in `build.py`.
4. `python build.py && python -m pytest -q tests`.

## Configuration (`config.json`)

- `product_name`, `whats_next` (section on/off).
- `contact`: an email address or an https link; an X profile reads as «@handle on X». It is shown on the home page
  and under Corrections in about.html.
- `repo_url` (e.g. `https://github.com/owner/repo`): the issue link beside the contact, the link on declare.html
  that opens an issue with the signed result, the issue link under Corrections, and «Source» in the footer.
  With `contact` and `repo_url` both empty the home page says «Contact details will be added before launch.»
- `site_url` (e.g. `https://example.org/headcount`): turns on `og:url`, `og:image` (assets/og.png, large card on X),
  canonical links, `sitemap.xml`, the `Sitemap:` line in robots.txt, the `<base>` of 404.html, and the Markdown/HTML
  code under each badge. Empty: none of these is shown.
- `maintainer`: the «Maintainer» section of about.html. Empty: no section.
- `explorer_address_url`: Blockscout of chain 4663, the address link the engine writes in its sheets.
- `public_slugs`: public file name for a sheet whose attribution must not be named.

The tests build with these keys empty, so they do not depend on `config.json`; `test_site_as_configured` then
builds the site as configured and checks that nothing loads from another host and that every link out goes to the
explorer, the data licence, the contact, the repository or the site itself.

## Pages and files

- `declare.html`: a team builds its declaration (canonical JSON, same serialization as the proof files), signs it with
  `personal_sign` through `window.ethereum` (no libraries, `assets/declare.js`) or pastes a signature made elsewhere,
  and copies the result. Nothing is sent to any server.
- `about.html`, `404.html`, `robots.txt`; `og.html` is only the source of `assets/og.png` (1200 × 630).
- `badge/<slug>.svg` for each sheet with 10 real users or more (`≥` on sampled sheets), shown in a «Badge» block.
- Each sheet's «Updated» date is the date of the last engine commit that changed it.
- `data/census.json` and `data/census.csv`, plus `data/<slug>.proof.json` and `data/<slug>.evidence.json` per sheet.

## Declarations

Format and checks: `declaration.py`. A submission is
`{"via": "signature", "declaration": {...}, "signer": "0x…", "signature": "0x…"}` (what declare.html produces) or
`{"via": "repository", "declaration": {...}, "repository": "owner/name"}`.

1. `python tools/verify_declaration.py <file>` (no network): format, signer recovered from the EIP-191 signature,
   and whether it is the deployer or the current `owner()` of a declared contract in the engine's sheets. A contract
   that is in no sheet has to be measured first.
2. Repository route: the tool cannot check GitHub offline. Open `https://github.com/<repo>/blob/HEAD/headcount.json`
   by hand and compare it with the declaration's canonical JSON; the repository must be the one the sheet cites.
3. Copy the accepted file to `declarations/` and build. The build checks every file again (a rejected one stops it);
   the sheet then shows «declared by the team», the date and route, the declared name and links.
