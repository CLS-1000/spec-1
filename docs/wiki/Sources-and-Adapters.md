# [Sources and Adapters]

## [RSS Feeds]

`DEFAULT_FEEDS` in `src/spec1_core/signal/harvester.py`, with credibility weights from
`src/spec1_core/config/calibration.py`:

| Key | Source | Credibility |
|-----|--------|-------------|
| `war_on_the_rocks` | War on the Rocks | 0.85 |
| `cipher_brief` | The Cipher Brief (SSL verification off: cert chain issue) | 0.88 |
| `just_security` | Just Security | 0.85 |
| `rand` | RAND blog | 0.90 |
| `atlantic_council` | Atlantic Council | 0.82 |
| `defense_one` | Defense One | 0.83 |
| `38_north` | 38 North | 0.89 |
| `nk_news` | NK News | 0.85 |
| `csis_korea` | CSIS Beyond Parallel | 0.88 |
| `yonhap` | Yonhap (English) | 0.82 |
| `lawfare` | Lawfare | 0.87 |
| `propublica` | ProPublica | 0.85 |
| `politico` | Politico politics | 0.78 |

`reuters_world`, `reuters_us` (0.90) and `ap_top` (0.88) have weights but no feed URL in
`DEFAULT_FEEDS`. Any source not in the table gets `DEFAULT_CREDIBILITY` 0.60, which is below
the 0.65 gate: **an unlisted source is blocked at the credibility gate.** Adding a feed means
adding a weight too.

## [cls_osint Adapters]

`src/cls_osint/adapters/`. Each subclasses `AdapterBase` and registers with
`register_adapter()`; built-ins register on import. `GET /api/v1/adapters` lists them.

| Adapter | Produces |
|---------|----------|
| `fara` | `FaraRecord`: Foreign Agents Registration Act filings |
| `congressional` | `CongressRecord`: bills and hearings |
| `narrative` | `NarrativeRecord`: narrative / influence tracking |
| `judicial` | `OSINTRecord`: court filings |
| `state_legislative` | `OSINTRecord`: OpenStates / LegiScan bills |
| `pdx911` | `OSINTRecord`: Portland 911 dispatch |
| `quant` | market signals |
| `verifier` | cross-checks records |

A new adapter needs `name`, `source_type`, `description`, `version`, `author`, `tags` and a
`fetch()` returning `list[OSINTRecord]`; `validate()` checks the class attributes.

## [titan Sources (Portland Metro)]

`src/titan/sources/`:

| Source | What |
|--------|------|
| `orestar` | Oregon campaign finance (ORESTAR) |
| `olis` | Oregon Legislature: measures, interim committee meetings and agendas |
| `sei` | Statements of economic interest (financial disclosures) |
| `wa_pdc` | Washington Public Disclosure Commission campaign finance (donor names kept) |

`src/titan/watch/` (infrastructure watch): OHSU, Portland Police Bureau, TriMet, PGE,
NW Natural, Schnitzer, Portland Water Bureau.

Adapter errors in [titan] are recorded in `CycleResult.adapter_errors` / `watch_errors` and
skipped, not fatal.
