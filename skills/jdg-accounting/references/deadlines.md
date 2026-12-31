# Deadlines

## With the live connection
`jdg_deadlines(month, who)` gives the dates that **fall in** that calendar month. The papers *for* December are due in January, so ask for January.

`who`: `all` gives every line of the month. `zus`, `vat` or `vat-ue` gives what every owner on the tax scale has, plus the lines of that one group. Somebody with VAT, VAT-UE and ZUS needs `all`; leave out what does not concern them.

Each line has two dates. `date` is the last day in practice, already moved from a weekend or holiday; give this one. `legal_date` is the day named by the act; use it only to explain why they differ.

## Without it
1. Take the day from the rule: `sus.due_day`, `pit.advance_due_day` (on ryczałt `pit.ryczalt.payment_due_day`), `kpir.entries_due`, `vat.declaration.due_day`, `vat.payment_due_day`, `vat.ue.only_months_with_transactions`.
2. Put it into the next month.
3. Move it when it falls on a Saturday, a Sunday or a Polish public holiday: `ordynacja.deadline_shift`. Moveable holidays such as Easter Monday and Corpus Christi count too.

The engine does all of it on the person's computer: `python -m shramko_ksiegowy.calendar_pl`.

## The year at a glance
| When | What | Rule |
|---|---|---|
| every month | ZUS, PIT advance, KPiR, JPK_V7M and VAT, VAT-UE | the rules above |
| January | new registration for those who move to Mały ZUS Plus | `sus.mzp.registration_in_january` |
| January papers of ZUS | figures for Mały ZUS Plus | `sus.mzp.data_in_january_dra` |
| spring | annual PIT return | `pit.return_deadline`; on ryczałt PIT-28, `pit.ryczalt.return_deadline` |
| with the return | JPK_PKPIR | `pit.jpk_pkpir_and_st` |
| the DRA of that month | annual settlement of the health contribution | `zdr.annual_settlement` |
| within a month after | refund of the health contribution | `zdr.refund_application` |
| last day of the year | stock-taking | `kpir.spis_z_natury` |

One-off dates: `ksef.mandatory_all`, `ksef.cash_register_invoices_until`, `vat.ksef_number_in_transfer`, `ceidg.pkd2007_until`, `edoreczenia.ceidg`.

## Once a quarter instead of every month
1. Is the person small enough? `quarterly.small_taxpayer`, in zł `quarterly.small_taxpayer_2027`. Ryczałt has its own threshold: `quarterly.ryczalt`, `quarterly.ryczalt_2027`.
2. PIT: no notice, the choice goes into the annual return: `quarterly.pit_advances`.
3. VAT: a notice first, `quarterly.vat_who`, and not for everybody: `quarterly.vat_not_for`. The records still go every month: `quarterly.vat_records_monthly`. Back: `quarterly.vat_back_to_monthly`.
4. ZUS, VAT-UE and the tax advances of employees stay monthly: `sus.dra_every_month`, `vat.ue.only_months_with_transactions`, `pit.withheld_due_day`.

The calendar of the engine counts months only. For a person on quarters take the days from these rules.

## How to show them
- A short table: day, what, to which office. Put the weekday next to the day.
- Only what concerns this person. VAT-UE is for those who sell to EU firms or buy goods from them.
- Say from which rule the day comes, once, not in every row.
- Advise to pay a day earlier: a transfer made in the evening may leave the next morning.

## Remind
When you have a calendar or a reminder tool, offer to put the dates there, a few days ahead. Do it after the person says yes. The text of the entry names the paper, never an amount.

## A date is already past
Do not scare. Look at what is late and go to [fix-an-error.md](fix-an-error.md): sending it today is better than tomorrow.
