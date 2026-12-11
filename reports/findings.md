# Findings report: Olist e-commerce, Jan 2017 – Aug 2018

**Scope.** 97,905 valid orders (canceled and unavailable orders excluded) from 94,703 customers,
Jan 2017 – Aug 2018. All amounts are in Brazilian reais (R$). Every number below comes from a query in
[`sql/analysis/`](../sql/analysis), and its full output is saved in [`reports/results/`](results).

## Headline numbers

| Metric | Value | Source |
|---|---|---|
| Revenue (GMV = item price + freight) | **R$ 15.68M** | `01_kpi_summary` |
| Orders / customers | 97,905 / 94,703 | `01_kpi_summary` |
| Average order value | R$ 160.19 | `01_kpi_summary` |
| Average review | 4.12 ★ (13.7% are 1–2 ★) | `01_kpi_summary` |
| Median delivery time | 10.2 days (customers are promised ~24 days) | `01_kpi_summary` |
| Late deliveries | 6.8% of delivered orders | `01_kpi_summary` |
| Repeat-customer rate | 3.03% | `08_repeat_purchase` |

## 1. Late deliveries are the main driver of bad reviews

- Late orders average **2.27 ★** against **4.29 ★** for orders delivered on time or early.
- **62.4%** of late orders get a 1–2 ★ review, against 9.2% of on-time orders.
- Late orders are only 6.8% of deliveries but produce **32.6% of all 1–2 ★ reviews**.
- The effect grows with the delay: 1–3 days late → 3.29 ★; 4–7 days late → 2.10 ★; 8+ days late → ~1.7 ★
  (`04_delivery_vs_reviews`).
- Orders arrive on average **11.8 days before** the promised date. Being early barely moves the score
  (4.20–4.32 ★). **Keeping the promise matters more than raw speed.**

*Caveat:* this is observational data, so it shows a strong association, not proof of cause. The clear
dose-response pattern (the later, the worse), the matching dips in monthly reviews when lateness spiked
(Nov 2017: 12.4% late, 3.95 ★; Mar 2018: 19.0% late, 3.76 ★), and a 1.6–2.3 ★ gap in every state with at least
50 late orders make the link convincing.

## 2. Distance explains much of the lateness

| Route | Avg delivery days | Late | Freight % of order | Avg review |
|---|---|---|---|---|
| Seller in the customer's state | 7.9 | 4.5% | 11.4% | 4.27 ★ |
| Seller in another state | 15.1 | 8.1% | 15.5% | 4.09 ★ |

São Paulo customers wait 8.7 days on average and are late 4.5% of the time. Northeast states wait 18–25 days:
Alagoas is late 21.5% of the time (avg 24.5 days), Maranhão 17.5% (`05_state_performance`). Rio de Janeiro
is the outlier among big states: 13.4% of revenue, but 12.1% late and 3.91 ★.

## 3. The business runs on new customers: almost nobody comes back

- Only **3.03%** of customers (2,874 of 94,703) ordered more than once in 20 months.
- Of those, **30%** placed the second order on the same day as the first (a split basket, not loyalty).
  The median repeat customer came back after 28 days.
- Cohort retention is below 1% in every month after the first purchase (avg 0.48% in month 1)
  (`07_cohort_retention`).

**RFM segmentation** (`06_rfm_segments`): because Frequency is almost always 1, the model uses Recency and
Monetary quintiles plus a one-time vs repeat flag.

| Segment | % customers | % revenue | Suggested action |
|---|---|---|---|
| High-value newcomers | 10.9% | **28.8%** | Push a 2nd purchase within 30 days |
| At risk (big spenders) | 14.7% | **27.5%** | Highest-value win-back campaign |
| Recent one-timers | 31.3% | 18.3% | Onboarding + cross-sell emails |
| Hibernating | 24.2% | 10.6% | Cheap broad campaigns only |
| Needs attention | 15.9% | 9.2% | Low-cost reminders |
| Loyal (going quiet) | 1.7% | 3.1% | Personal win-back offer |
| Champions | 1.3% | 2.5% | Loyalty perks, referrals |

Two segments hold **56% of revenue** with only a quarter of customers: those are where retention budget pays off.

## 4. Revenue is concentrated

- **Categories:** 18 of 74 categories make 80% of revenue. Top 3: Health & beauty (9.1%), Watches & gifts (8.3%),
  Bed, bath & table (7.9%, but the lowest rating of the top 3 at 3.97 ★) (`03_category_pareto`).
- **Sellers:** the top 10% of sellers earn **66.5%** of revenue and the top 20% earn **81.9%**: a textbook 80/20
  (`09_seller_performance`). 35 sellers with 20+ orders average under 3.5 ★.
- **Geography:** the Southeast region is **64.6%** of revenue (São Paulo alone 37.4%); the North is 2.6%.

## 5. Growth and seasonality

- Jan–Aug 2018 revenue was **R$ 8.59M vs R$ 3.57M** in Jan–Aug 2017 (+140%).
- **Black Friday (Nov 2017)**: R$ 1.17M, +53% vs October, the best month in the data. It also caused the
  first lateness spike (12.4% late).
- 2018 levelled off at R$ 0.98–1.16M per month (`02_monthly_trends`).
- 82% of orders are placed between 10:00 and 22:00; Monday–Tuesday are the busiest days and Saturday the quietest
  (`11_ordering_patterns`).

## 6. Payments

- Credit card is the main method for 75.5% of orders; boleto (bank slip) 19.9%.
- Credit-card orders split into 7+ instalments average **R$ 334.67**, 3.3× the R$ 100.81 of orders paid in full
  (`10_payment_behaviour`). Instalments are how customers afford bigger baskets.

## Recommendations

1. **Protect the delivery promise.** Set estimates per route (state pair) instead of padding every order, flag
   orders at risk of running late, and tell customers before the promised date passes. Prepare carrier capacity
   before Black Friday.
2. **Bring sellers closer to customers.** Recruit sellers outside São Paulo (especially the Northeast and Rio de
   Janeiro) or use regional fulfilment: same-state orders are twice as fast and half as often late.
3. **Build a second-purchase programme.** Target "High-value newcomers" within 30 days of their first order and run
   a win-back for "At risk (big spenders)". Each extra percentage point of customers who come back once is about
   950 more orders (≈ R$ 150K at the current average order value) with no acquisition cost.
4. **Coach the 35 high-volume, low-rated sellers** through the seller success team: their customers are Olist's
   customers.
5. **Promote interest-free instalments** on high-ticket categories (watches, computers, furniture) to lift order value.

## Limitations

- Data is a 2016–2018 sample released by Olist, anonymised; it is not the full marketplace.
- Reviews are left by ~99% of buyers here, which may not hold in other markets.
- No marketing, traffic or cost data, so profitability and acquisition cost cannot be measured.
- The delivery/review link is observational (see caveat above).
