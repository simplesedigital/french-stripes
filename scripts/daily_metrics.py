#!/usr/bin/env python3
"""Pull daily metrics (GA4, Nuvemshop, Google Ads) for the French Stripes report sheet.

Usage:
    python3 scripts/daily_metrics.py                 # last 3 days ending yesterday (America/Sao_Paulo)
    python3 scripts/daily_metrics.py --end 2026-11-30 --days 3

Prints JSON: a list of {date, tab, column, cells: {row: value}} ready to write into
the month tab of spreadsheet 10hb4JD9pcBdrUjh2frlt-BcNIlKp7QSMlE0t9U_2EE8.

Env vars: GA4_SERVICE_ACCOUNT_JSON_B64, GA4_PROPERTY_ID, GOOGLE_ADS_CUSTOMER_ID,
GOOGLE_ADS_LOGIN_CUSTOMER_ID. Nuvemshop auth is injected by the network proxy.
Meta Ads rows (59, 61, 62) are NOT covered: there is no Meta API access here.
"""
import argparse
import base64
import collections
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
STORE_ID = "6012957"
GOOGLE_ADS_API_VERSION = "v23"
MONTH_TABS = {1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun",
              7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez"}

# GA4 default channel group -> sheet bucket
CHANNELS = {
    "Direct": "direto",
    "Organic Search": "organico", "Organic Shopping": "organico", "Organic Video": "organico",
    "Email": "email",
    "Organic Social": "referral", "Referral": "referral", "AI Assistant": "referral",
    "Paid Search": "google", "Cross-network": "google", "Paid Shopping": "google",
    "Paid Social": "meta",
}
SESSION_ROWS = {"direto": 15, "organico": 16, "email": 17, "referral": 18}
REVENUE_ROWS = {"direto": 25, "organico": 26, "email": 27, "referral": 28}


def col_letter(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def credentials(scopes):
    from google.oauth2 import service_account
    info = json.loads(base64.b64decode(os.environ["GA4_SERVICE_ACCOUNT_JSON_B64"]))
    return service_account.Credentials.from_service_account_info(info, scopes=scopes)


def ga4(start, end):
    from google.analytics.data_v1beta import BetaAnalyticsDataClient
    from google.analytics.data_v1beta.types import DateRange, Dimension, Metric, RunReportRequest
    client = BetaAnalyticsDataClient(credentials=credentials(
        ["https://www.googleapis.com/auth/analytics.readonly"]))
    prop = f"properties/{os.environ['GA4_PROPERTY_ID']}"

    def run(dims):
        r = client.run_report(RunReportRequest(
            property=prop, dimensions=[Dimension(name=d) for d in dims],
            metrics=[Metric(name="sessions"), Metric(name="purchaseRevenue")],
            date_ranges=[DateRange(start_date=start.isoformat(), end_date=end.isoformat())],
            limit=10000))
        return [([v.value for v in x.dimension_values], int(x.metric_values[0].value),
                 float(x.metric_values[1].value)) for x in r.rows]

    out = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0.0]))
    for (d,), s, _ in run(["date"]):
        out[d]["total"][0] = s
    for (d, ch), s, rev in run(["date", "sessionDefaultChannelGroup"]):
        if ch == "Unassigned":  # sessions dropped; revenue counted as Direct (matches sheet history)
            out[d]["direto"][1] += rev
            continue
        b = CHANNELS.get(ch)
        if b:
            out[d][b][0] += s
            out[d][b][1] += rev
    return out


def nuvemshop(start, end):
    url = (f"https://api.nuvemshop.com.br/v1/{STORE_ID}/orders?per_page=200"
           f"&created_at_min={start.isoformat()}T00:00:00-03:00"
           f"&created_at_max={end.isoformat()}T23:59:59-03:00"
           "&fields=id,number,created_at,status,total")
    orders, page = [], 1
    while True:
        req = urllib.request.Request(f"{url}&page={page}",
                                     headers={"User-Agent": "FrenchStripes-Sheets"})
        try:
            batch = json.load(urllib.request.urlopen(req, timeout=60))
        except urllib.error.HTTPError as e:
            if e.code == 404:  # past last page
                break
            raise
        if not batch:
            break
        orders += batch
        page += 1
    out = collections.defaultdict(lambda: [0, 0.0])
    for o in orders:
        if o["status"] == "cancelled":
            continue
        d = datetime.fromisoformat(o["created_at"].replace("+0000", "+00:00")).astimezone(BRT)
        k = d.strftime("%Y%m%d")
        out[k][0] += 1
        out[k][1] += float(o["total"])
    return out


def google_ads(start, end):
    import google.auth.transport.requests
    creds = credentials(["https://www.googleapis.com/auth/adwords"])
    creds.refresh(google.auth.transport.requests.Request())
    cid = os.environ["GOOGLE_ADS_CUSTOMER_ID"].replace("-", "")
    q = ("SELECT segments.date, metrics.clicks, metrics.cost_micros, metrics.conversions_value "
         f"FROM customer WHERE segments.date BETWEEN '{start}' AND '{end}'")
    headers = {"Authorization": "Bearer " + creds.token, "Content-Type": "application/json",
               "login-customer-id": os.environ["GOOGLE_ADS_LOGIN_CUSTOMER_ID"].replace("-", "")}
    if os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN"):
        headers["developer-token"] = os.environ["GOOGLE_ADS_DEVELOPER_TOKEN"]
    req = urllib.request.Request(
        f"https://googleads.googleapis.com/{GOOGLE_ADS_API_VERSION}/customers/{cid}/googleAds:search",
        data=json.dumps({"query": q}).encode(), headers=headers)
    res = json.load(urllib.request.urlopen(req, timeout=60))
    out = {}
    for r in res.get("results", []):
        m = r["metrics"]
        out[r["segments"]["date"].replace("-", "")] = (
            int(m.get("clicks", 0)), int(m.get("costMicros", 0)) / 1e6,
            float(m.get("conversionsValue", 0)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", help="last day (YYYY-MM-DD); default yesterday in BRT")
    ap.add_argument("--days", type=int, default=3)
    a = ap.parse_args()
    end = date.fromisoformat(a.end) if a.end else datetime.now(BRT).date() - timedelta(days=1)
    start = end - timedelta(days=a.days - 1)

    errors = []
    try:
        g = ga4(start, end)
    except Exception as e:
        g, errors = {}, errors + [f"GA4: {e}"]
    try:
        n = nuvemshop(start, end)
    except Exception as e:
        n, errors = {}, errors + [f"Nuvemshop: {e}"]
    try:
        ads = google_ads(start, end)
    except Exception as e:
        ads, errors = {}, errors + [f"Google Ads: {e}"]

    result = []
    d = start
    while d <= end:
        k = d.strftime("%Y%m%d")
        cells = {}
        if g:
            day = g.get(k, {})
            cells[7] = day.get("total", [0])[0] if day else 0
            for b, row in SESSION_ROWS.items():
                cells[row] = day[b][0] if day else 0
            for b, row in REVENUE_ROWS.items():
                cells[row] = round(day[b][1], 2) if day else 0
            cells[45] = day["google"][0] if day else 0
            cells[51] = round(day["google"][1], 2) if day else 0
            cells[57] = day["meta"][0] if day else 0
            cells[63] = round(day["meta"][1], 2) if day else 0
        if n is not None and "Nuvemshop" not in " ".join(errors):
            cells[9] = n[k][0] if k in n else 0
            cells[11] = round(n[k][1], 2) if k in n else 0
        if "Google Ads" not in " ".join(errors):
            c, cost, val = ads.get(k, (0, 0.0, 0.0))
            cells[47], cells[49], cells[50] = c, round(cost, 2), round(val, 2)
        result.append({"date": d.isoformat(), "tab": MONTH_TABS[d.month],
                       "column": col_letter(23 + d.day),
                       "cells": dict(sorted(cells.items()))})
        d += timedelta(days=1)
    json.dump({"days": result, "errors": errors}, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
