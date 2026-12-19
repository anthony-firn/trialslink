# Own trial or citation: Myasthenia Gravis

Ingest finished 2026-12-19T15:00:15+00:00. 179 (paper, trial) pairs where the paper names the
trial in its title, abstract or PubMed registry field: 178 judged, 1 labelled
unsure. Labels: `mentions-myasthenia.csv`. Intervals are 95% Wilson intervals.

Rules against labels (rows: the label; columns: what the rules said):

| label | own | cited | unclear |
|---|---|---|---|
| own | 140 | 0 | 9 |
| cited | 16 | 11 | 2 |

| role | measure | right | of | rate | 95% interval |
|---|---|---|---|---|---|
| own | precision | 140 | 156 | 90% | 84%-94% |
| own | recall | 140 | 149 | 94% | 89%-97% |
| cited | precision | 11 | 11 | 100% | 74%-100% |
| cited | recall | 11 | 29 | 38% | 23%-56% |

By rule (right: the rule's role matches the label):

| rule | right | of | rate | 95% interval |
|---|---|---|---|---|
| methods_section | 12 | 17 | 71% | 47%-87% |
| no_cue | 0 | 11 | 0% | 0%-26% |
| registration_section | 64 | 64 | 100% | 94%-100% |
| registration_statement | 32 | 34 | 94% | 81%-98% |
| registry_field | 15 | 21 | 71% | 50%-86% |
| review_paper | 11 | 11 | 100% | 74%-100% |
| this_study | 6 | 6 | 100% | 61%-100% |
| uses_data | 11 | 14 | 79% | 52%-92% |

By confidence tier after linking (own: the paper reports the trial):

| tier | own | of | rate | 95% interval |
|---|---|---|---|---|
| high | 134 | 146 | 92% | 86%-95% |
| medium | 15 | 21 | 71% | 50%-86% |
| low | 0 | 11 | 0% | 0%-26% |

Every disagreement:

| pmid | nct_id | label | rules said | rule | where | label note |
|---|---|---|---|---|---|---|
| 28801338 | NCT02110706 | cited | own | registry_field | registry field | Retrospective MuSK review at ten centres; BeatMG is named only in the registry field |
| 30130439 | NCT03052751 | cited | own | registry_field | registry field | Antibody discovery paper; names the trial as where the drug is being tested |
| 30767274 | NCT01997229 | own | unclear | no_cue | abstract: INTRODUCTION | Extension report with results from REGAIN and exacerbations since the year before it |
| 31698177 | NCT01997229 | cited | unclear | no_cue | abstract | Extension subanalysis from the extension's baseline; REGAIN only says where patients came from |
| 31698177 | NCT02301624 | own | unclear | no_cue | abstract | Subanalysis of the REGAIN extension |
| 32098874 | NCT02110706 | cited | own | registration_statement | abstract | Systematic review of published studies; BeatMG is not among its data |
| 33219142 | NCT03971422 | cited | own | registry_field | registry field | Names the phase 3 trial as ongoing |
| 33796147 | NCT02301624 | cited | own | registration_statement | abstract: RESULTS | Post-marketing surveillance; patients from the extension were excluded |
| 34146511 | NCT03770403 | cited | own | methods_section | abstract: METHODS | Names the open-label extension as ongoing |
| 36598575 | NCT03669588 | own | unclear | no_cue | abstract | Quality-of-life results from ADAPT |
| 36852670 | NCT03920293 | cited | own | registry_field | registry field | Drug review summarising CHAMPION MG |
| 37059507 | NCT04124965 | cited | own | methods_section | abstract: METHODS | Names a completed extension study |
| 37059507 | NCT04650854 | cited | own | methods_section | abstract: METHODS | Names an extension study still underway |
| 37059508 | NCT04225871 | cited | own | methods_section | abstract: METHODS | Names the extension as ongoing |
| 37353270 | NCT04146051 | cited | own | registry_field | registry field | Comment on the trial's report |
| 38267496 | NCT00727194 | cited | own | uses_data | abstract | Survey of registry records; names three trials as examples |
| 38267496 | NCT03315130 | cited | own | uses_data | abstract | Survey of registry records; names three trials as examples |
| 38267496 | NCT03669588 | cited | own | uses_data | abstract | Survey of registry records; names three trials as examples |
| 40105996 | NCT03971422 | cited | unclear | no_cue | abstract: BACKGROUND | Extension report from the extension's baseline; MycarinG is background and where patients came from |
| 40105996 | NCT04650854 | cited | own | methods_section | abstract: METHODS | Names the study patients could switch to |
| 40504283 | NCT03315130 | own | unclear | no_cue | abstract: BACKGROUND | Dose changes measured from the parent studies' baseline through RAISE-XT |
| 40504283 | NCT04115293 | own | unclear | no_cue | abstract: BACKGROUND | Dose changes measured from the parent studies' baseline through RAISE-XT |
| 40755069 | NCT03971422 | own | unclear | no_cue | abstract: BACKGROUND | PRO results from MycarinG |
| 41194516 | NCT02950155 | own | unclear | no_cue | abstract: BACKGROUND | Long-term RINOMAX follow-up |
| 41547654 | NCT04431895 | own | unclear | no_cue | abstract | Tofacitinib cohort from this pilot study |
| 42360473 | NCT04951622 | own | unclear | no_cue | abstract: BACKGROUND | Prespecified analysis of Vivacity-MG3 |
| 42853533 | NCT06312644 | cited | own | registry_field | registry field | Pharmacovigilance paper; names an ongoing pregnancy study |

