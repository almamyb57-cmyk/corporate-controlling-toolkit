# Methodology

## 1. Sign convention

All amounts are **costs**, so:

- `variance = actual - budget`;
- a positive variance is an **overspend**, which is unfavourable;
- `var % = variance / |budget|`, left empty when the budget is zero.

## 2. Accrual-basis actuals

Supplier invoices often arrive after the service was delivered. To charge each cost to the right month, the tool books an accrual for every expense request that was **received on or before the cut-off** but not yet (fully) invoiced:

```
accrual(cut-off) = received amount - amount invoiced by the cut-off      (never below 0)
```

The accrual is booked on the last day of the month and reversed on day 1 of the next month:

```
Day 31  Dr 622800 Consulting fees (cost centre)    140,000
        Cr 408100 Invoices not yet received                 140,000
Day 1   Dr 408100 Invoices not yet received        140,000
        Cr 622800 Consulting fees (cost centre)             140,000
```

The cost of a month is therefore:

```
month cost = invoices posted in the month + accrual(end of month) - accrual(end of previous month)
YTD cost   = invoices posted YTD           + accrual(end of month) - accrual(end of prior year)
```

**Worked example** (from the unit tests):

- January: service A is received and invoiced for 100. Service B is received for 50 but not invoiced, so 50 is accrued.
  - January cost = 100 + 50 − 0 = **150**.
- February: B's invoice (50) arrives. Service C is received for 80, with no invoice, so 80 is accrued.
  - February cost = 50 + 80 − 50 = **80**.
  - YTD cost = 150 invoiced + 80 accrued = **230**.

Accruals older than 90 days are flagged as **stale**. Either the invoice must be chased, or the accrual released if the service will never be billed.

## 3. Materiality

A cost centre × account line needs an explanation when, on a YTD basis, either of these is true:

```
(|variance| >= EUR 25,000  AND  |variance %| >= 10 %)   OR   |variance| >= EUR 100,000
```

The thresholds can be changed on the command line or in the dashboard. A line with a zero budget and a spend above the absolute threshold is always flagged.

## 4. Full-year landing, timing or permanent

```
landing FY = YTD actual + forecast for the remaining months
```

For a flagged line:

- **Timing**: the full-year landing is back within max(EUR 25k, 25 % of the YTD gap) of the full-year budget. The spend has only moved between months, as with an event postponed from March to September.
- **Permanent**: the full-year gap remains. The forecast or the budget has to be revised.

## 5. Budget consumption and approvals

```
open commitment = PO amount - amount received        (approved requests only)
consumed        = YTD actual + open commitments
available       = FY budget - consumed
```

Each request still waiting for approval at the cut-off is checked against what is available on its cost centre and account. A request is flagged **overdue** when it has waited more than 10 days.

## 6. Data checks

| Check | Why it matters |
|---|---|
| Unknown cost centre / account | The cost would be missing from every report |
| Possible duplicate invoice (same vendor, cost centre and amount within 30 days) | Risk of paying twice |
| Invoice without PO on a PO-driven account | Spend that bypassed approval (maverick spend) |
| Invoice above PO by more than 5 % | Price change, or work done outside the agreed scope |
| Posting date outside its period | Cut-off error |
| Stale accrual (over 90 days) | Overstated liabilities and costs |
