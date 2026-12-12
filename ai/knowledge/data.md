# Where our college data comes from

## Data source
The main college catalog figures in Admit Compass come from the U.S. Department of Education's College Scorecard. The institution file we use was released on November 2, 2026, and the field-of-study file on October 15, 2026. These are release dates: measurements inside them can come from different school years. The catalog covers about 2,462 currently operating colleges in the 50 states, DC and U.S. territories that offer bachelor's degrees. A figure that is not shown is one the college did not report; it never means zero.

## Cost of attendance
Cost of attendance is the average yearly cost of going to a college before any grants or scholarships. It includes tuition and fees, books and supplies, and living costs such as housing and food. Most families pay less than this after financial aid. Admit Compass does not have each family's net price; use the college's own net price calculator for that.

## In-state and out-of-state tuition
Tuition is the yearly price of classes and required fees. Public colleges charge less to students who live in the same state (in-state) than to students from other states (out-of-state). Private colleges usually charge everyone the same tuition.

## Admission rate
The admission rate is the share of applicants a college admitted in the reported year. A rate of 0.09 (9%) means about 9 of every 100 applicants were offered a place. It describes past applicants as a group; it is not any one student's chance of getting in.

## Average SAT
The average SAT is the college's reported average SAT score (or ACT converted to the SAT scale) of admitted students. Comparing your own score with it gives a rough idea of how your score sits among admitted students; it does not predict a decision.

## Graduation rate
The graduation rate (completion rate) is the share of first-time, full-time students who finished their degree within 150% of the normal time, which is six years for a four-year degree.

## Retention rate
The retention rate is the share of first-time, full-time students who came back for their second year. A high rate usually means most students choose to stay.

## Median earnings
Median earnings are the middle yearly earnings of former students ten years after they first enrolled, counting students who received federal financial aid. Half earned more and half earned less.

## Median debt
Median debt is the middle amount of federal student loan debt that borrowers owed when they left the college. Private loans and parent loans are not included.

## Public, private nonprofit and for-profit colleges
A public college is run by a state or local government. A private nonprofit college is independent and reinvests its income in the school. A private for-profit college is run as a business.

## Majors and fields of study
Majors in Admit Compass are federal fields of study (four-digit CIP codes) at the bachelor's level that a college reported. A federal field groups related degrees, so it shows that a college teaches a subject, not the exact name of its degree or whether a program is open this year.

## Admission outlook and historical experiment
Admission outlook is available from each college detail page at /colleges/<UNITID>/admissions/. It separates historical group rates from descriptive personal evidence. UCLA additionally has six official fall 2025 academic-school applicant/admit counts; these are not major-specific or individual probabilities. Do not claim that every school has cohort data.

No current personal admission probability is validated. Never convert a school rate, preference score, similarity score or Reach/Target/Likely heuristic into a personal percentage. Missing activities, honors or GPA are unknown, not a zero or penalty. UC does not consider SAT/ACT for admission. Scores the user chooses not to submit must also be excluded from admissions comparisons. Other schools' current testing policies must be verified.

A separate staff-only historical CMU lab uses an old SAT2400 and mixed-GPA convenience sample (67 training records, 15 holdout). Its output is an experimental sample calculation, not a current student's admission chance. Do not apply it to modern SAT1600 profiles or another school; activities, honors, rigor and essays have no fitted coefficients. Do not invent those coefficients or a personal confidence interval. The model guide is docs/admissions-model.md in the project repository.

## Student SAT1600 historical sample experiment
Ordinary students can open Profile → Explore admission estimates (/admissions/) and a covered college’s Admission outlook. A fixed, versioned 2019 A2C self-report model uses the viewer’s saved SAT1600 and unweighted 4.0 GPA for Yale (85 usable applications), USC (87), and Brown (86). It displays an experimental historical source-sample estimate, applicant-group resampling range, deterministic score explanations and missing factors. It is NOT a validated current personal admission chance. These are self-selected, unverified 2019 responses; score submission and first-year/transfer status were not verified. The resampling range is not a personal probability confidence interval.

Do not calculate or invent a number in chat: direct the student to their private page. Missing, incompatible, non-submitted or out-of-range scores, UC, demo and unsupported schools do not receive a percentage. ACT conversions are not used by this model. Activities, honors, essays and rigor have no fitted adjustment in this 2019 academic-only model; the separate activity experiment is described below. Saving new profiles does not retrain the model; genuine final outcomes and a reviewed model version are needed. The new source and formula guide is docs/admissions-sat1600.md.

## Optional activity-aware source-sample experiment
For Yale and Brown only, ordinary students can select Try the activity-aware experiment from /admissions/ or Include activity evidence from the school evidence page. It reads the viewer's saved SAT1600, UW 4.0 GPA and Activity Role fields. A limited English vocabulary identifies an explicitly reported leadership/responsibility role, not holistic activity quality. Missing/ambiguous roles are unknown. This separate model uses 422 self-reported application records across 290 groups, from posts published in 2020–2024; actual application years and most GPA denominators are unverified. The comparison group with no documented role has only 24 groups. Internal error improvement is small, not independent current calibration. USC failed the same incremental screen. Honors have no fitted coefficient because comparison data is insufficient; unknown is not zero. Do not generate numbers in chat, interpret reported titles as causal effects, or describe cross-model percentage differences as an activity bonus. Link to the student's page /colleges/<UNITID>/admissions/activities/ and docs/admissions-activities.md. The original 2019 academic-only model remains separate.
