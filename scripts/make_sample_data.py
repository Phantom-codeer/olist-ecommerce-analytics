"""Generate the SYNTHETIC Indian D2C orders file used as the demo dataset.

    python scripts/make_sample_data.py      ->  data/sample/india_d2c_orders_sample.csv

Every row is invented by this script (fixed random seed, so the file is
reproducible). It is not data from any real company. The behaviour built in is
modelled on well-known patterns of Indian online retail, so that the analyzer
has something realistic to find:

- growth over time, a festive-season spike before Diwali and smaller sale peaks
  (Republic Day, Independence Day, end-of-season sales);
- Tier 2 and Tier 3 cities gaining share; Cash on Delivery more common there;
- COD orders refused at the door (RTO) far more often than prepaid orders;
- slower and later deliveries in the North-East and East, and late deliveries
  getting worse ratings and fewer repeat customers;
- apparel and footwear returned more often (size issues);
- the export is a little messy on purpose (state codes and capitals, old city
  names, "GPay" vs "UPI", amounts with commas, a few duplicate and broken rows)
  so the cleaning step has real work to do.
"""
import sys
import zlib
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from lib.analyzer import india  # noqa: E402

OUT = ROOT / "data" / "sample" / "india_d2c_orders_sample.csv"
START, END = date(2024, 1, 1), date(2026, 11, 30)
SEED = 42

CITIES = {  # city, state code, weight within its tier
    "Tier 1": [("Mumbai", "MH", 14), ("Delhi", "DL", 13), ("Bengaluru", "KA", 13), ("Hyderabad", "TG", 8),
               ("Chennai", "TN", 8), ("Pune", "MH", 7), ("Kolkata", "WB", 7), ("Ahmedabad", "GJ", 5),
               ("Gurugram", "HR", 4), ("Noida", "UP", 4), ("Thane", "MH", 3), ("Ghaziabad", "UP", 2),
               ("Navi Mumbai", "MH", 2), ("Faridabad", "HR", 1.5), ("Howrah", "WB", 1)],
    "Tier 2": [("Jaipur", "RJ", 4), ("Lucknow", "UP", 4), ("Surat", "GJ", 3), ("Indore", "MP", 3),
               ("Nagpur", "MH", 2.5), ("Kochi", "KL", 2.5), ("Coimbatore", "TN", 2.5), ("Chandigarh", "CH", 2.5),
               ("Bhopal", "MP", 2), ("Patna", "BR", 2.5), ("Vadodara", "GJ", 2), ("Visakhapatnam", "AP", 2),
               ("Ludhiana", "PB", 2), ("Kanpur", "UP", 2), ("Nashik", "MH", 1.5), ("Guwahati", "AS", 2),
               ("Bhubaneswar", "OD", 2), ("Dehradun", "UK", 1.5), ("Ranchi", "JH", 1.5), ("Raipur", "CG", 1.5),
               ("Madurai", "TN", 1.5), ("Mysuru", "KA", 1.5), ("Thiruvananthapuram", "KL", 1.5),
               ("Vijayawada", "AP", 1.5), ("Amritsar", "PB", 1), ("Agra", "UP", 1), ("Varanasi", "UP", 1.5),
               ("Jodhpur", "RJ", 1), ("Mangaluru", "KA", 1), ("Rajkot", "GJ", 1), ("Siliguri", "WB", 1),
               ("Jammu", "JK", 1), ("Shimla", "HP", 0.6), ("Panaji", "GA", 0.8), ("Puducherry", "PY", 0.5),
               ("Udaipur", "RJ", 0.8), ("Jamshedpur", "JH", 1)],
    "Tier 3": [("Satara", "MH", 1), ("Hosur", "TN", 1), ("Kottayam", "KL", 1), ("Bhilwara", "RJ", 1),
               ("Darbhanga", "BR", 1.2), ("Begusarai", "BR", 1), ("Purnia", "BR", 0.8), ("Sitapur", "UP", 1),
               ("Bahraich", "UP", 0.8), ("Ballia", "UP", 0.8), ("Muzaffarnagar", "UP", 1), ("Etawah", "UP", 0.7),
               ("Hazaribagh", "JH", 0.8), ("Sambalpur", "OD", 0.8), ("Berhampur", "OD", 0.8),
               ("Tezpur", "AS", 0.6), ("Dibrugarh", "AS", 0.6), ("Jorhat", "AS", 0.6), ("Silchar", "AS", 0.6),
               ("Shillong", "ML", 0.6), ("Agartala", "TR", 0.6), ("Aizawl", "MZ", 0.4), ("Imphal", "MN", 0.5),
               ("Kohima", "NL", 0.4), ("Itanagar", "AR", 0.4), ("Gangtok", "SK", 0.4), ("Port Blair", "AN", 0.2),
               ("Karimnagar", "TG", 0.8), ("Nizamabad", "TG", 0.8), ("Ongole", "AP", 0.7), ("Anantapur", "AP", 0.7),
               ("Tumakuru", "KA", 0.8), ("Davanagere", "KA", 0.8), ("Shivamogga", "KA", 0.7), ("Ratnagiri", "MH", 0.7),
               ("Jalna", "MH", 0.7), ("Bathinda", "PB", 0.7), ("Hisar", "HR", 0.8), ("Rohtak", "HR", 0.8),
               ("Karnal", "HR", 0.8), ("Mandi", "HP", 0.4), ("Solan", "HP", 0.4), ("Haldwani", "UK", 0.6),
               ("Korba", "CG", 0.6), ("Satna", "MP", 0.7), ("Rewa", "MP", 0.7), ("Bhuj", "GJ", 0.6),
               ("Navsari", "GJ", 0.6), ("Morbi", "GJ", 0.5), ("Alwar", "RJ", 0.8), ("Sikar", "RJ", 0.7),
               ("Udupi", "KA", 0.6), ("Thanjavur", "TN", 0.7), ("Nagercoil", "TN", 0.6), ("Bardhaman", "WB", 0.8),
               ("Malda", "WB", 0.7), ("Kharagpur", "WB", 0.6), ("Anantnag", "JK", 0.4), ("Leh", "LA", 0.2),
               ("Silvassa", "DH", 0.3), ("Margao", "GA", 0.4), ("Karaikal", "PY", 0.2), ("Kavaratti", "LD", 0.05)],
}
CATALOGUE = {  # category: (weight, extra return probability, [(product, price in ₹)])
    "Fashion": (0.30, 0.07, [("Cotton Kurta", 899), ("Printed Saree", 1499), ("Slim Fit Jeans", 1299),
                              ("Graphic T-Shirt", 499), ("Linen Shirt", 1199), ("Palazzo Set", 999),
                              ("Ethnic Dupatta", 399), ("Track Pants", 699)]),
    "Footwear": (0.12, 0.05, [("Running Shoes", 2499), ("Leather Sandals", 1299), ("Kolhapuri Chappals", 799),
                               ("Casual Sneakers", 1899), ("Flip Flops", 299)]),
    "Beauty & Personal Care": (0.18, 0.0, [("Vitamin C Serum", 599), ("Herbal Hair Oil", 249),
                                           ("Sunscreen SPF 50", 449), ("Face Wash", 199), ("Kajal Pencil", 149),
                                           ("Beard Oil", 349), ("Lip Balm Set", 299)]),
    "Home & Kitchen": (0.14, 0.01, [("Steel Water Bottle", 449), ("Non-stick Tawa", 899), ("Cotton Bedsheet", 1199),
                                    ("Pressure Cooker 3L", 1799), ("Masala Box", 599), ("Table Lamp", 1399)]),
    "Electronics Accessories": (0.16, 0.02, [("Wireless Earbuds", 1799), ("Power Bank 10000mAh", 1199),
                                              ("Fast Charger", 699), ("Smartwatch", 3499), ("USB-C Cable", 299),
                                              ("Bluetooth Speaker", 2299)]),
    "Jewellery & Accessories": (0.10, 0.02, [("Oxidised Earrings", 349), ("Silver Anklet", 899),
                                              ("Analog Watch", 1599), ("Sling Bag", 999), ("Sunglasses", 799)]),
}
GIFTING = {"Electronics Accessories", "Jewellery & Accessories", "Home & Kitchen"}
HOURS = np.array([2, 1, 0.5, 0.3, 0.3, 0.5, 1, 2, 3.5, 4.5, 5, 5.5, 6.5, 6.5, 5.5, 5, 5, 5.5, 6, 7, 8, 9, 7, 4])
WEEKDAY = np.array([1.0, 0.97, 0.97, 1.0, 1.03, 1.08, 1.15])
CHANNELS = (["App", "Website", "Instagram", "WhatsApp"], [0.45, 0.33, 0.13, 0.09])
MESSY_STATE = {"OD": "Orissa", "PY": "Pondicherry", "TN": "Tamilnadu", "DL": "New Delhi", "CG": "Chattisgarh",
               "TG": "Telengana"}
OLD_CITY = {"Bengaluru": "Bangalore", "Gurugram": "Gurgaon", "Mumbai": "Bombay", "Kochi": "Cochin"}


def season(d: date) -> float:
    m = 1.0
    window = india.festive_window(d.year)
    if window and window[0] <= d <= window[1]:
        diwali = india.DIWALI[d.year]
        m = 2.6 if d <= window[0] + timedelta(days=5) else 2.3 if d >= diwali - timedelta(days=7) else 1.7
    elif date(d.year, 1, 18) <= d <= date(d.year, 1, 26):
        m = 1.3
    elif date(d.year, 8, 8) <= d <= date(d.year, 8, 15):
        m = 1.35
    elif date(d.year, 6, 20) <= d <= date(d.year, 6, 30) or d >= date(d.year, 12, 20):
        m = 1.2
    elif d.month == 7:
        m = 0.92
    return m * WEEKDAY[d.weekday()]


def is_festive(d: date) -> bool:
    w = india.festive_window(d.year)
    return bool(w and w[0] <= d <= w[1])


def main() -> None:
    rng = np.random.default_rng(SEED)
    n_days = (END - START).days + 1
    tier_names = list(CITIES)
    city_tables = {t: (np.array([c for c, _, _ in v]), np.array([s for _, s, _ in v]),
                       np.array([w for _, _, w in v], dtype=float) / sum(w for _, _, w in v))
                   for t, v in CITIES.items()}
    for t in tier_names:  # the generator's tiers must agree with the analyzer's own tier lists
        for city in city_tables[t][0]:
            assert india.city_tier(india.clean_city(city)) == t, (city, t)
    pin_prefix = {s: india.pin_prefixes(s) for s in india.STATE_NAME}
    cats = list(CATALOGUE)
    cat_w = np.array([CATALOGUE[c][0] for c in cats])

    # customer pool (grows as new customers arrive)
    cust = {k: [] for k in ("id", "tier", "city", "state", "pin", "loyalty", "last_day", "last_failed", "last_late", "cod_pref")}
    rows, order_seq = [], 0

    for day in range(n_days):
        d = START + timedelta(days=day)
        progress = day / n_days
        lam = 7.0 * (1.035 ** (day / 30.4)) * season(d)
        n_orders = rng.poisson(lam)
        if n_orders == 0:
            continue
        p_return_cust = 0.06 + 0.30 * (1 - np.exp(-day / 240))
        n_ret = min(rng.binomial(n_orders, p_return_cust), len(cust["id"]))
        chosen = []
        if n_ret:
            last = np.array(cust["last_day"])
            w = (np.array(cust["loyalty"]) * np.exp(-(day - last) / 150)
                 * np.where(cust["last_failed"], 0.35, 1.0) * np.where(cust["last_late"], 0.5, 1.0)
                 * (day - last >= 1))
            if w.sum() > 0:
                n_ret = min(n_ret, int((w > 0).sum()))
                chosen = list(rng.choice(len(w), size=n_ret, replace=False, p=w / w.sum()))
        n_returning = len(chosen)
        for _ in range(n_orders - n_returning):  # new customers
            tier_p = np.array([0.52 - 0.14 * progress, 0.30 + 0.04 * progress, 0.18 + 0.10 * progress])
            tier = tier_names[rng.choice(3, p=tier_p / tier_p.sum())]
            names, states, weights = city_tables[tier]
            i = rng.choice(len(names), p=weights)
            prefixes = pin_prefix[states[i]] or [110]
            cust["id"].append(f"C{100000 + len(cust['id'])}")
            cust["tier"].append(tier)
            cust["city"].append(names[i])
            cust["state"].append(states[i])
            cust["pin"].append(f"{prefixes[zlib.crc32(names[i].encode()) % len(prefixes)]}{rng.integers(1, 99):03d}")
            cust["loyalty"].append(float(rng.lognormal(0, 0.6)))
            cust["cod_pref"].append({"Tier 1": 0.24, "Tier 2": 0.40, "Tier 3": 0.56}[tier])
            for k in ("last_day", "last_failed", "last_late"):
                cust[k].append(0 if k == "last_day" else False)
            chosen.append(len(cust["id"]) - 1)

        for pos, ci in enumerate(chosen):
            returning = pos < n_returning
            order_seq += 1
            tier, state = cust["tier"][ci], cust["state"][ci]
            zone = india.STATE_ZONE[india.STATE_NAME[state]]
            ts = datetime(d.year, d.month, d.day, int(rng.choice(24, p=HOURS / HOURS.sum())), int(rng.integers(0, 60)))
            festive = is_festive(d)
            channel = rng.choice(CHANNELS[0], p=CHANNELS[1])

            # basket
            n_lines = rng.choice([1, 2, 3], p=[0.72, 0.20, 0.08])
            cw = cat_w * np.array([1.5 if festive and c in GIFTING else 1.0 for c in cats])
            basket, extra_return = [], 0.0
            for c in rng.choice(cats, size=n_lines, replace=False, p=cw / cw.sum()):
                products = CATALOGUE[c][2]
                zipf = 1 / np.arange(1, len(products) + 1) ** 1.1
                name, price = products[rng.choice(len(products), p=zipf / zipf.sum())]
                price = round(price * (1.0 + 0.05 * (d.year - 2024)), 0)
                qty = int(rng.choice([1, 2, 3], p=[0.88, 0.10, 0.02]))
                disc = 0.0
                if rng.random() < (0.65 if festive else 0.35):
                    disc = round(price * qty * rng.uniform(0.05, 0.30), 0)
                basket.append((c, name, price, qty, disc))
                extra_return = max(extra_return, CATALOGUE[c][1])
            value = sum(p * q - dsc for _, _, p, q, dsc in basket)

            # payment
            p_cod = cust["cod_pref"][ci] - 0.004 * (day / 30.4) + (0.10 if channel == "Instagram" else 0)
            p_cod *= 0.75 if returning else 1.0
            if rng.random() < max(p_cod, 0.05):
                pay = rng.choice(["COD", "Cash on Delivery", "cod"], p=[0.7, 0.25, 0.05])
                is_cod = True
            else:
                kinds = ["UPI", "Credit", "Debit", "NetBanking", "Wallet", "EMI"]
                kw = np.array([0.62, 0.10, 0.08, 0.04, 0.06, 0.10 if value > 3000 else 0.0])
                kind = rng.choice(kinds, p=kw / kw.sum())
                pay = {"UPI": rng.choice(["UPI", "GPay", "PhonePe", "Paytm UPI", "upi"], p=[0.5, 0.2, 0.2, 0.07, 0.03]),
                       "Credit": "Credit Card", "Debit": "Debit Card", "NetBanking": "NetBanking",
                       "Wallet": rng.choice(["Paytm Wallet", "Amazon Pay", "MobiKwik"]), "EMI": "No Cost EMI"}[kind]
                is_cod = False

            # delivery promise and actual delivery
            promised = {"Tier 1": 3, "Tier 2": 5, "Tier 3": 6}[tier] + \
                {"North-East": 4, "East": 1, "Central": 1}.get(zone, 0) + (5 if state in ("AN", "LD", "LA") else 0)
            p_late = 0.05 + {"North-East": 0.12, "East": 0.05}.get(zone, 0) + (0.04 if tier == "Tier 3" else 0) \
                + (0.10 if festive else 0)
            late = rng.random() < p_late
            actual = promised + 1 + int(rng.geometric(0.35)) - 1 if late else max(1, promised - int(rng.integers(0, 3)))

            # outcome
            if rng.random() < (0.07 if is_cod else 0.03):
                status = "Cancelled"
            elif rng.random() < ((0.16 + {"Tier 3": 0.06, "Tier 2": 0.03}.get(tier, 0)
                                  + (0.04 if zone == "North-East" else 0)) if is_cod else 0.04) \
                    + extra_return + (0.05 if late else 0):
                status = "RTO" if is_cod and rng.random() < 0.8 else "Returned"
            elif rng.random() < 0.004:
                status = rng.choice(["Lost in Transit", "Damaged"])
            else:
                status = "Delivered"
            delivered = d + timedelta(days=actual)
            if status == "Delivered" and delivered > END:
                status = rng.choice(["In Transit", "Shipped"])

            rating = None
            if status == "Delivered" and rng.random() < 0.45:
                delay = actual - promised
                probs = [0.03, 0.04, 0.10, 0.30, 0.53] if delay <= 0 else \
                    [0.15, 0.15, 0.25, 0.25, 0.20] if delay <= 3 else [0.40, 0.25, 0.15, 0.12, 0.08]
                rating = int(rng.choice([1, 2, 3, 4, 5], p=probs))

            # messy-but-realistic text, as exported by a typical store back-office
            state_text = india.STATE_NAME[state]
            roll = rng.random()
            if roll < 0.03:
                state_text = ""  # blank: the analyzer fills it from the PIN code
            elif roll < 0.13:
                state_text = state
            elif roll < 0.28:
                state_text = state_text.upper()
            elif state in MESSY_STATE and roll < 0.6:
                state_text = MESSY_STATE[state]
            city_text = cust["city"][ci]
            if city_text in OLD_CITY and rng.random() < 0.4:
                city_text = OLD_CITY[city_text]
            if rng.random() < 0.1:
                city_text = city_text.upper()

            for cat, prod, price, qty, disc in basket:
                rows.append({
                    "Order ID": f"ORD{order_seq:07d}",
                    "Order Date": ts.strftime("%d-%m-%Y %H:%M"),
                    "Customer ID": cust["id"][ci],
                    "Customer City": city_text,
                    "State": state_text,
                    "Pincode": cust["pin"][ci],
                    "Channel": channel,
                    "Category": cat,
                    "Product": prod,
                    "Qty": qty,
                    "Unit Price (₹)": f"{price:,.2f}",
                    "Discount (₹)": f"{disc:.0f}" if disc else "0",
                    "Payment Mode": pay,
                    "Order Status": status,
                    "Promised Delivery Date": (d + timedelta(days=promised)).strftime("%d-%m-%Y"),
                    "Delivered Date": delivered.strftime("%d-%m-%Y") if status in ("Delivered", "Returned") else "",
                    "Rating": rating if rating is not None else "",
                })
            cust["last_day"][ci] = day
            cust["last_failed"][ci] = status in ("Cancelled", "RTO", "Returned")
            cust["last_late"][ci] = late and status == "Delivered"

    df = pd.DataFrame(rows)
    # a few export glitches for the cleaning step to catch
    dupes = df.sample(25, random_state=SEED)
    broken = df.sample(6, random_state=SEED + 1).assign(**{"Order Date": ""})
    df = pd.concat([df, dupes, broken]).sort_values(["Order ID"], kind="stable").reset_index(drop=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False, encoding="utf-8")
    print(f"Wrote {len(df):,} rows, {df['Order ID'].nunique():,} orders, "
          f"{df['Customer ID'].nunique():,} customers -> {OUT.relative_to(ROOT)} "
          f"({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
