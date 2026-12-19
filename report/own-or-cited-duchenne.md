# Own trial or citation: Duchenne muscular dystrophy

Ingest finished 2026-12-19T14:53:30+00:00. 208 (paper, trial) pairs where the paper names the
trial in its title, abstract or PubMed registry field: 202 judged, 6 labelled
unsure. Labels: `mentions-duchenne.csv`. Intervals are 95% Wilson intervals.

Rules against labels (rows: the label; columns: what the rules said):

| label | own | cited | unclear |
|---|---|---|---|
| own | 181 | 0 | 7 |
| cited | 3 | 11 | 0 |

| role | measure | right | of | rate | 95% interval |
|---|---|---|---|---|---|
| own | precision | 181 | 184 | 98% | 95%-99% |
| own | recall | 181 | 188 | 96% | 93%-98% |
| cited | precision | 11 | 11 | 100% | 74%-100% |
| cited | recall | 11 | 14 | 79% | 52%-92% |

By rule (right: the rule's role matches the label):

| rule | right | of | rate | 95% interval |
|---|---|---|---|---|
| methods_section | 14 | 17 | 82% | 59%-94% |
| no_cue | 0 | 7 | 0% | 0%-35% |
| other_trial | 5 | 5 | 100% | 57%-100% |
| registration_section | 68 | 68 | 100% | 95%-100% |
| registration_statement | 51 | 51 | 100% | 93%-100% |
| registry_field | 17 | 17 | 100% | 82%-100% |
| review_paper | 6 | 6 | 100% | 61%-100% |
| this_study | 10 | 10 | 100% | 72%-100% |
| uses_data | 21 | 21 | 100% | 85%-100% |

By confidence tier after linking (own: the paper reports the trial):

| tier | own | of | rate | 95% interval |
|---|---|---|---|---|
| high | 151 | 151 | 100% | 98%-100% |
| medium | 37 | 40 | 92% | 80%-97% |
| low | 0 | 11 | 0% | 0%-26% |

Every disagreement:

| pmid | nct_id | label | rules said | rule | where | label note |
|---|---|---|---|---|---|---|
| 31414621 | NCT02369731 | own | unclear | no_cue | abstract | STRIDE registry demographics |
| 37497476 | NCT03769116 | own | unclear | no_cue | abstract | Study 102 results |
| 38306745 | NCT03375164 | cited | own | methods_section | abstract: METHODS | Practical guidance drawing on trial experience; no trial data reported |
| 38306745 | NCT03769116 | cited | own | methods_section | abstract: METHODS | Practical guidance drawing on trial experience; no trial data reported |
| 38306745 | NCT04626674 | cited | own | methods_section | abstract: METHODS | Practical guidance drawing on trial experience; no trial data reported |
| 40957504 | NCT03439670 | own | unclear | no_cue | abstract | Evidence from VISION-DMD |
| 42933389 | NCT06594094 | own | unclear | no_cue | abstract | First-in-human trial results |
| 42954866 | NCT02760264 | own | unclear | no_cue | abstract | Compares this trial's data with the others named |
| 42954866 | NCT02760277 | own | unclear | no_cue | abstract | Compares this trial's data with the others named |
| 42954866 | NCT03038399 | own | unclear | no_cue | abstract | Compares this trial's data with the others named |

