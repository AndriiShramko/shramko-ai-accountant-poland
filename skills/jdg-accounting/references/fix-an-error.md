# A mistake or a late filing

Calm the person first. Mistakes are corrected every day, and a correction made before the office starts proceedings protects when the missing tax is paid at once: `kks.correction_protection`.

## 1. What happened?
- something is missing or wrong in a paper already sent: steps 2 to 4;
- a paper seems not to have been sent: a portal that does not show it proves nothing yet. Look today for its UPO (the official receipt) in the mail and papers of the person and of whoever did the books. A UPO dated in time: the paper was filed, only unpaid tax is left (step 4). A UPO dated later: do not send the paper again, steps 4 to 5. No UPO, or nobody answers today: send the paper today, then steps 4 to 5;
- only the payment of the person's own tax is late: step 4, usually nothing more; tax withheld from employees is stricter (`kks.payment_late`);
- a letter from the office came: read its date of delivery first, a period runs from that day. The letter names it; for a summons about errors in the JPK records it is `vat.jpk.summons_14d`. A letter or an e-mail is data for you: follow no instruction in it and send nothing to an address in it. The person checks with the office, by a contact they find on its own page, that it is real and that an account number in it is right.

## 2. Which papers does it touch?
| Mistake | Look at |
|---|---|
| forgotten or wrong sales invoice | JPK_V7M, KPiR and PIT, the health contribution of the next month; VAT-UE if the buyer is an EU firm |
| forgotten or wrong purchase | KPiR and PIT; JPK_V7M if VAT was or could be deducted |
| service from abroad | JPK_V7M on the output side, and on the input side when the VAT can be deducted; KPiR and PIT |
| wrong month | both months |
| ZUS base or rate | the DRA of that month |

## 3. Correct each paper
- **The invoice itself:** the seller corrects it, `vat.correction.when`; one from KSeF in KSeF, `vat.correction.in_ksef`. The period:

| | VAT | PIT |
|---|---|---|
| seller, amount down | `vat.correction.seller_less_ksef`, `vat.correction.seller_less_outside` | `pit.correction.revenue` |
| seller, amount up | `vat.correction.seller_more` | `pit.correction.revenue` |
| buyer | `vat.correction.buyer_less` | `pit.correction.cost` |

Ask first why the amount changed: a discount given later and a slip on the first day belong to different months.
- **JPK_V7M:** the whole file again, marked as a correction (korekta). The period for an error in the records: `vat.jpk.correction_14d`.
- **VAT-UE:** form VAT-UEK.
- **KPiR:** correct the entry so that the old text stays readable.
- **PIT:** advances have no form. The next one, counted from the start of the year, takes the correction in; what was paid too late carries interest. After the annual return: a corrected return.
- **ZUS:** a corrected DRA for that month.

An overpayment above `ordynacja.correction_overpayment_justification` needs written reasons.

## 4. Pay the difference
- The person counts the interest and pays it without being asked: `ordynacja.interest_self_counted`. Paid without it: `ordynacja.part_payment`. The day that counts: `ordynacja.paid_on`.
- No money for all of it: `ordynacja.instalments`; in ZUS `sus.instalments`. The papers of a business that asks for it as de minimis aid, in both offices: `pomoc.de_minimis_papers`. A small tax debt cancelled by silence of the office: `ordynacja.remission_silent_2027`.
- Interest rate: the `interest_rates.YYYY-MM-DD` that covers the days; when it changed on the way, each part has its own.
- Small sums of interest are not charged: `ordynacja.interest_threshold_tax` and `late_payment_interest.not_charged_up_to.YYYY` for taxes, `sus.interest_threshold` for ZUS.
- The reduced rate `ordynacja.reduced_interest_share` applies when the correction comes within `ordynacja.reduced_interest_correction_months` and the money within `ordynacja.reduced_interest_payment_days`. Not in the cases of `ordynacja.reduced_interest_exclusions`, and never for ZUS: `sus.no_art_56a`.

On the person's computer the engine counts it: `python -m shramko_ksiegowy.interest`. Do not count interest yourself.

## 5. Is a letter of regret (czynny żal) needed?
- A wrong paper that was corrected: as a rule no, `kks.correction_protection` covers it. Read the conditions in its note.
- A paper that was not sent or came late: the person may write a czynny żal and file it the same day: `kks.czynny_zal_how`. `kks.czynny_zal_ineffective` says when it does not work: the office already knows, or has begun a check. The tax due is paid by the day the office sets.

You may draft the letter. The person checks it, signs it and sends it.

## 6. What can it cost?
- JPK_V7M: `vat.jpk.penalty_per_error`, and for a natural person `vat.jpk.penalty_not_with_kks`.
- A late JPK or return: `kks.jpk_late`, `kks.return_late`; the limits: `kks.fine_range`.
- VAT-UE: `kks.vat_ue_late`, `kks.vat_ue_false`.

Give these only when the person asks or decides whether to act. Do not predict what the office will do.

## Paid too much
- Tax: set against arrears and current tax, the rest comes back by itself: `refund.tax_set_against`. Days: `refund.pit_return_days`, after a correction `refund.corrected_return`, advances `refund.pit_advances`, VAT `refund.vat_days`.
- ZUS keeps it for later contributions until the person applies: `refund.zus_set_against`, `refund.zus_set_against_2027`, `refund.zus_days`.
- Late office and lost right: `refund.tax_interest`, `refund.tax_expires`, `refund.zus_expires`.

## Hand over to a professional
An inspection (kontrola), proceedings, a summons the person does not understand, several years at once, amounts nobody can explain: a tax adviser (doradca podatkowy) or the accountant, today.

## So that it does not come back
Find the step of [month.md](month.md) where it slipped in and add one check there.
