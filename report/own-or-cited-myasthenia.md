# Own trial or citation: Myasthenia Gravis

Ingest finished 2026-12-19T15:00:15+00:00. 173 (paper, trial) pairs where the paper names the
trial in its title, abstract or PubMed registry field: 172 judged, 1 labelled
unsure. Labels: `mentions-myasthenia.csv`. Intervals are 95% Wilson intervals.

Rules against labels (rows: the label; columns: what the rules said):

| label | own | cited | unclear |
|---|---|---|---|
| own | 137 | 0 | 11 |
| cited | 14 | 7 | 3 |

| role | measure | right | of | rate | 95% interval |
|---|---|---|---|---|---|
| own | precision | 137 | 151 | 91% | 85%-94% |
| own | recall | 137 | 148 | 93% | 87%-96% |
| cited | precision | 7 | 7 | 100% | 65%-100% |
| cited | recall | 7 | 24 | 29% | 15%-49% |

By rule (right: the rule's role matches the label):

| rule | right | of | rate | 95% interval |
|---|---|---|---|---|
| methods_section | 12 | 17 | 71% | 47%-87% |
| no_cue | 0 | 14 | 0% | 0%-22% |
| registration_section | 64 | 64 | 100% | 94%-100% |
| registration_statement | 32 | 34 | 94% | 81%-98% |
| registry_field | 12 | 16 | 75% | 51%-90% |
| review_paper | 7 | 7 | 100% | 65%-100% |
| this_study | 6 | 6 | 100% | 61%-100% |
| uses_data | 11 | 14 | 79% | 52%-92% |

By confidence tier after linking (own: the paper reports the trial):

| tier | own | of | rate | 95% interval |
|---|---|---|---|---|
| high | 131 | 143 | 92% | 86%-95% |
| medium | 17 | 22 | 77% | 57%-90% |
| low | 0 | 7 | 0% | 0%-35% |

Every disagreement:

| pmid | nct_id | label | rules said | rule | where | label note |
|---|---|---|---|---|---|---|
| 28801338 | NCT02110706 | cited | own | registry_field | registry field | Retrospective MuSK review at ten centres; BeatMG is named only in the registry field |
| 30130439 | NCT03052751 | cited | unclear | no_cue | abstract | Antibody discovery paper; names the trial as where the drug is being tested |
| 30767274 | NCT01997229 | own | unclear | no_cue | abstract: INTRODUCTION | REGAIN extension analysis that follows patients from REGAIN |
| 31698177 | NCT02301624 | own | unclear | no_cue | abstract | Subanalysis of the REGAIN extension |
| 32098874 | NCT02110706 | cited | own | registration_statement | abstract | Systematic review of published studies; BeatMG is not among its data |
| 33219142 | NCT03971422 | cited | unclear | no_cue | abstract: CONCLUSION | Names the phase 3 trial as ongoing |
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
| 39227284 | NCT04735432 | own | unclear | no_cue | abstract | Reports ADAPT-SC and the ADAPT-SC+ interim analysis |
| 39227284 | NCT04818671 | own | unclear | no_cue | abstract | Reports ADAPT-SC and the ADAPT-SC+ interim analysis |
| 40105996 | NCT03971422 | cited | unclear | no_cue | abstract: BACKGROUND | Extension report; names MycarinG as the parent study |
| 40105996 | NCT04650854 | cited | own | methods_section | abstract: METHODS | Names the study patients could switch to |
| 40504283 | NCT03315130 | own | unclear | no_cue | abstract: BACKGROUND | Dose changes measured from the parent studies' baseline through RAISE-XT |
| 40504283 | NCT04115293 | own | unclear | no_cue | abstract: BACKGROUND | Dose changes measured from the parent studies' baseline through RAISE-XT |
| 40755069 | NCT03971422 | own | unclear | no_cue | abstract: BACKGROUND | PRO results from MycarinG |
| 41194516 | NCT02950155 | own | unclear | no_cue | abstract: BACKGROUND | Long-term RINOMAX follow-up |
| 41547654 | NCT04431895 | own | unclear | no_cue | abstract | Tofacitinib cohort from this pilot study |
| 42360473 | NCT04951622 | own | unclear | no_cue | abstract: BACKGROUND | Prespecified analysis of Vivacity-MG3 |
| 42853533 | NCT06312644 | cited | own | registry_field | registry field | Pharmacovigilance paper; names an ongoing pregnancy study |

