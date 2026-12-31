# ZUS: social and health contributions of the owner

The day for the DRA declaration and the payment: `sus.due_day`.

## Which ZUS does the person have?
| Kind | Social contributions | Rules and articles |
|---|---|---|
| Start relief (ulga na start) | none, health only | `sus.start_relief.months`, code `sus.code.start_relief` |
| Preferential, after the start | from a low base | `sus.preferential.months`, `zus.preferential_base_share_of_minimum_wage.YYYY`, code `sus.code.preferential` |
| Mały ZUS Plus | from last year's income | see below, code `sus.code.mzp` |
| Full | from the standard base | `zus.standard_base_share_of_forecast_wage.YYYY`, `forecast_average_wage.YYYY`, code `sus.code.full` |
| Another insurance at the same time | often health only | see "Several insurances" |

Rates: `zus.social_rates_percent.emerytalne.YYYY`, `zus.social_rates_percent.rentowe.YYYY`, `zus.social_rates_percent.chorobowe.YYYY` (voluntary), `zus.social_rates_percent.wypadkowe.YYYY`, `zus.social_rates_percent.fundusz_pracy.YYYY` (Fundusz Pracy and Fundusz Solidarnościowy together). Yearly cap: `zus.annual_base_limit.YYYY`.

What a person pays in a month, ready: `zus.monthly.full_social.YYYY-MM-DD`, `zus.monthly.preferential_social.YYYY-MM-DD`, the same two `..._with_sickness.YYYY-MM-DD`, and `zus.monthly.health_skala_minimum.YYYY-MM-DD`. Their notes say what is not inside.

At the turn of the year a single rate may still be `pending`. Then do not multiply the old rate by the new wage: give what is verified and say which rate is not published yet.

## A new business: the order
1. Start relief, when it is a first business or after `sus.start_relief.break_months`, and not `sus.start_relief.not_for_former_employer`. It can be given up: `sus.start_relief.give_up`.
2. Preferential ZUS: `sus.preferential.after_start_relief`. Who may: `sus.preferential.break_months`, `sus.preferential.not_for_former_employer`.
3. Mały ZUS Plus, `sus.mzp.not_while_preferential`, or the full ZUS.

Each change of the kind is a new registration with its code, within `sus.registration_days`; for the move to Mały ZUS Plus from January `sus.mzp.registration_in_january`. A missed day is an error to correct, not a detail. Two papers, one after the other: `sus.code_change`.

## Several insurances
Ask only what the other title is and whether its base reaches `minimum_wage.YYYY`, not the pay.
- A job: `sus.several.job_at_minimum`, `sus.several.job_below_minimum`.
- A contract of mandate: `sus.several.contract`; on a lower ZUS: `sus.several.contract_reduced_zus`.
- A pension: `sus.several.old_age_pension`, `sus.several.disability_pension`. A student: `sus.several.student`. Maternity benefit: `sus.several.maternity`.
- Two businesses: `sus.several.two_businesses`, `zdr.several.two_businesses`.
- Sickness insurance: `sus.several.sickness_voluntary`.
- On sick leave from one of them: `sick_leave.gainful_work`, `sick_leave.two_titles_2027`, `sick_leave.tell_payer_2027`; until the end of the old year `sick_leave.two_titles_until_2026`. Ask for which of the two the doctor wrote the leave; what the illness is you do not ask.
- The health contribution: `zdr.several.each_title`, except `zdr.several.free_small_pension`, `zdr.several.free_disability`, `zdr.several.free_minimum_wage_job`.

## Mały ZUS Plus
- May the person use it? `zus.maly_zus_plus.revenue_limit.YYYY`, `sus.mzp.months`, `sus.mzp.min_days_previous_year`; not for: `sus.mzp.not_for`. Given up: `sus.mzp.give_up`.
- Moving to it: `sus.mzp.registration_in_january`. The day passes before the January papers are due and is easy to miss.
- Leaving it: `sus.mzp.leaving`. At the turn of the year the ZWUA can go already in December, and the ZUA after ZUS has processed it, in the first days of January: `sus.code_change`.
- The base: `sus.mzp.formula`.
- What is sent and when: `sus.mzp.data_in_january_dra`.
- Is it worth it? A lower base also means a lower pension and lower sickness benefit. The person decides.

## Health contribution on the tax scale
- Rate: `zus.health.skala.rate_percent.YYYY`.
- Base: `zus.health.skala.base.YYYY`, at least `zus.health.skala.minimum_base.YYYY-MM-DD`. Its year runs from February to January, so January still has the old minimum.
- Once a year: `zdr.annual_settlement`, and when too much was paid `zdr.refund_application`.

On the flat tax the rate is `zus.health.liniowy.rate_percent.YYYY`, on the lump sum the base follows the revenue: `zdr.ryczalt.base_by_revenue`. The yearly settlement there is not covered.

## Contribution holiday (wakacje składkowe)
`sus.rws.one_month_a_year` and `sus.rws.social_contributions_only`; the conditions stand in SUS, art. 17a.
- When to apply: `sus.rws.filing_month`. Too late or too early does not work.
- Think first: `sus.rws.no_withdrawal`.
- Conditions not met: `sus.rws.decision_when_conditions_fail`.
- The free month still has its papers: `sus.rws.settlement_documents`.

## Paid late
`sus.interest_threshold`, the rate `interest_rates.YYYY-MM-DD` that covers the day, and `sus.no_art_56a`. More in [fix-an-error.md](fix-an-error.md).

No money for it: `sus.instalments`. Attach everything to the first application: `pomoc.de_minimis_papers`; something is missing: `sus.instalments_summons`. The current contributions are paid on time all the while.

## Papers
`sus.documents_retention`. The person sends the DRA from their ZUS account at https://www.zus.pl or from their program.

## Let the engine count
On the person's computer: `python -m shramko_ksiegowy.zus mzp` counts the Mały ZUS Plus base, `python -m shramko_ksiegowy.zus compare` compares two dates of starting it.
