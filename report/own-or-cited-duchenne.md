# Own trial or citation: Duchenne muscular dystrophy

Ingest finished 2026-12-19T15:32:06+00:00. 217 (paper, trial) pairs where the paper names the
trial in its title, abstract or PubMed registry field: 210 judged, 7 labelled
unsure. Labels: `mentions-duchenne.csv`. Intervals are 95% Wilson intervals.

Rules against labels (rows: the label; columns: what the rules said):

| label | own | cited | unclear |
|---|---|---|---|
| own | 186 | 0 | 6 |
| cited | 6 | 12 | 0 |

| role | measure | right | of | rate | 95% interval |
|---|---|---|---|---|---|
| own | precision | 186 | 192 | 97% | 93%-99% |
| own | recall | 186 | 192 | 97% | 93%-99% |
| cited | precision | 12 | 12 | 100% | 76%-100% |
| cited | recall | 12 | 18 | 67% | 44%-84% |

By rule (right: the rule's role matches the label):

| rule | right | of | rate | 95% interval |
|---|---|---|---|---|
| methods_section | 14 | 17 | 82% | 59%-94% |
| no_cue | 0 | 6 | 0% | 0%-39% |
| other_trial | 5 | 5 | 100% | 57%-100% |
| registration_section | 68 | 68 | 100% | 95%-100% |
| registration_statement | 51 | 51 | 100% | 93%-100% |
| registry_field | 22 | 25 | 88% | 70%-96% |
| review_paper | 7 | 7 | 100% | 65%-100% |
| this_study | 10 | 10 | 100% | 72%-100% |
| uses_data | 21 | 21 | 100% | 85%-100% |

By confidence tier after linking (own: the paper reports the trial):

| tier | own | of | rate | 95% interval |
|---|---|---|---|---|
| high | 155 | 158 | 98% | 95%-99% |
| medium | 37 | 40 | 92% | 80%-97% |
| low | 0 | 12 | 0% | 0%-24% |

Every disagreement:

| pmid | nct_id | label | rules said | rule | where | label note |
|---|---|---|---|---|---|---|
| 31414621 | NCT02369731 | own | unclear | no_cue | abstract | STRIDE registry demographics |
| 35204752 | NCT02606136 | cited | own | registry_field | registry field | Mouse and cell study of CCN2 binding; the trial is in the registry field only |
| 37497476 | NCT03769116 | own | unclear | no_cue | abstract | Study 102 results |
| 38306745 | NCT03375164 | cited | own | methods_section | abstract: METHODS | Practical guidance drawing on trial experience; no trial data reported |
| 38306745 | NCT03769116 | cited | own | methods_section | abstract: METHODS | Practical guidance drawing on trial experience; no trial data reported |
| 38306745 | NCT04626674 | cited | own | methods_section | abstract: METHODS | Practical guidance drawing on trial experience; no trial data reported |
| 40152935 | NCT01519349 | cited | own | registry_field | registry field | Mouse kidney study; the trial is in the registry field only |
| 40152935 | NCT02354781 | cited | own | registry_field | registry field | Mouse kidney study; the trial is in the registry field only |
| 42933389 | NCT06594094 | own | unclear | no_cue | abstract | First-in-human trial results |
| 42954866 | NCT02760264 | own | unclear | no_cue | abstract | Compares this trial's data with the others named |
| 42954866 | NCT02760277 | own | unclear | no_cue | abstract | Compares this trial's data with the others named |
| 42954866 | NCT03038399 | own | unclear | no_cue | abstract | Compares this trial's data with the others named |

