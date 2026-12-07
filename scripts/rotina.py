#!/usr/bin/env python3
# French Stripes: preenche a planilha de resultados (ultimos N dias ate ontem, BRT).
# Fontes: GA4, Nuvemshop, Google Ads, Meta Ads. Saida: "OK" ou uma linha "ERRO: ...".
import base64, json, os, subprocess, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

SHEET = "10hb4JD9pcBdrUjh2frlt-BcNIlKp7QSMlE0t9U_2EE8"
STORE = "6012957"
META_ACT = os.environ.get("META_AD_ACCOUNT_ID", "act_174123601")
DAYS = 5
BRT = timezone(timedelta(hours=-3))
TABS = {1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun",
        7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez"}
LABELS = {7: "Sessões (GA4)", 9: "Pedidos Captados (Nuvem)", 11: "Faturamento (Nuvem)",
          15: "Direto", 16: "Orgânico", 17: "E-Mail", 18: "Referral/Social",
          25: "Direto", 26: "Orgânico", 27: "E-Mail", 28: "Referral/Social",
          44: "TRÁFEGO PAGO - GOOGLE", 45: "Sessoes", 47: "Cliques", 49: "Investimento",
          50: "Receita Painel", 51: "Receita GA4",
          56: "TRÁFEGO PAGO - FACE", 57: "Sessoes", 59: "Cliques", 61: "Investimento",
          62: "Receita Painel", 63: "Receita GA4"}
CHANNEL = {"Direct": "dir", "Organic Search": "org", "Organic Shopping": "org",
           "Organic Video": "org", "Email": "mail", "Organic Social": "ref",
           "Referral": "ref", "AI Assistant": "ref", "Paid Search": "goo",
           "Cross-network": "goo", "Paid Shopping": "goo", "Paid Social": "meta"}


def http(url, body=None, headers=None):
    h = {"User-Agent": "FrenchStripes-Sheets", **(headers or {})}
    data = None
    if body is not None:
        data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        return json.load(urllib.request.urlopen(req, timeout=90))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {url.split('?')[0]}: {e.read()[:200].decode('utf-8', 'replace')}")


def google_token():
    try:
        from google.oauth2 import service_account
        import google.auth.transport.requests as gr
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "google-auth", "requests"],
                       check=True, capture_output=True)
        from google.oauth2 import service_account
        import google.auth.transport.requests as gr
    info = json.loads(base64.b64decode(os.environ["GA4_SERVICE_ACCOUNT_JSON_B64"]))
    c = service_account.Credentials.from_service_account_info(info, scopes=[
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/analytics.readonly",
        "https://www.googleapis.com/auth/adwords"])
    c.refresh(gr.Request())
    return c.token


def ga4(tok, a, b):
    r = http(f"https://analyticsdata.googleapis.com/v1beta/properties/{os.environ['GA4_PROPERTY_ID']}:runReport",
             {"dateRanges": [{"startDate": a, "endDate": b}],
              "dimensions": [{"name": "date"}, {"name": "sessionDefaultChannelGroup"}],
              "metrics": [{"name": "sessions"}, {"name": "purchaseRevenue"}], "limit": 10000},
             {"Authorization": "Bearer " + tok})
    out = {}
    for row in r.get("rows", []):
        d, ch = (v["value"] for v in row["dimensionValues"])
        s, rev = int(row["metricValues"][0]["value"]), float(row["metricValues"][1]["value"])
        x = out.setdefault(d, {"tot": 0, **{k: [0, 0.0] for k in ("dir", "org", "mail", "ref", "goo", "meta")}})
        x["tot"] += s
        if ch == "Unassigned":
            x["dir"][1] += rev
        elif ch in CHANNEL:
            x[CHANNEL[ch]][0] += s
            x[CHANNEL[ch]][1] += rev
    return out


def nuvem(a, b):
    base = (f"https://api.nuvemshop.com.br/v1/{STORE}/orders?per_page=200&fields=created_at,status,total"
            f"&created_at_min={a}T00:00:00-03:00&created_at_max={b}T23:59:59-03:00")
    out, page = {}, 1
    while True:
        try:
            batch = http(f"{base}&page={page}")
        except RuntimeError as e:
            if "HTTP 404" in str(e):
                break
            raise
        if not batch:
            break
        for o in batch:
            if o["status"] == "cancelled":
                continue
            d = datetime.fromisoformat(o["created_at"].replace("+0000", "+00:00")).astimezone(BRT).strftime("%Y%m%d")
            x = out.setdefault(d, [0, 0.0])
            x[0] += 1
            x[1] += float(o["total"])
        page += 1
    return out


def gads(tok, a, b):
    cid = os.environ["GOOGLE_ADS_CUSTOMER_ID"].replace("-", "")
    h = {"Authorization": "Bearer " + tok,
         "login-customer-id": os.environ["GOOGLE_ADS_LOGIN_CUSTOMER_ID"].replace("-", "")}
    if os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN"):
        h["developer-token"] = os.environ["GOOGLE_ADS_DEVELOPER_TOKEN"]
    r = http(f"https://googleads.googleapis.com/v23/customers/{cid}/googleAds:search",
             {"query": "SELECT segments.date, metrics.clicks, metrics.cost_micros, metrics.conversions_value "
                       f"FROM customer WHERE segments.date BETWEEN '{a}' AND '{b}'"}, h)
    return {x["segments"]["date"].replace("-", ""): (int(x["metrics"].get("clicks", 0)),
            int(x["metrics"].get("costMicros", 0)) / 1e6, float(x["metrics"].get("conversionsValue", 0)))
            for x in r.get("results", [])}


def meta(a, b):
    q = urllib.parse.urlencode({"level": "account", "time_increment": 1, "limit": 100,
                                "time_range": json.dumps({"since": a, "until": b}),
                                "fields": "date_start,spend,inline_link_clicks,action_values"})
    url, out = f"https://graph.facebook.com/v23.0/{META_ACT}/insights?{q}", {}
    while url:
        r = http(url)
        for d in r.get("data", []):
            av = {x["action_type"]: float(x["value"]) for x in d.get("action_values", [])}
            out[d["date_start"].replace("-", "")] = (int(d.get("inline_link_clicks", 0)), float(d.get("spend", 0)),
                                                    av.get("omni_purchase", av.get("purchase", 0.0)))
        url = r.get("paging", {}).get("next")
    return out


def col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def grid(tok, tab, render):
    r = http(f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET}/values/"
             f"{urllib.parse.quote(tab + '!A1:BB65')}?valueRenderOption={render}",
             headers={"Authorization": "Bearer " + tok})
    return r.get("values", [])


def cell(g, row, c):  # row 1-based, c 0-based
    return g[row - 1][c] if row - 1 < len(g) and c < len(g[row - 1]) else ""


def main():
    dry = "--dry-run" in sys.argv
    end = datetime.now(BRT).date() - timedelta(days=1)
    days = [end - timedelta(days=i) for i in range(DAYS - 1, -1, -1)]
    a, b = days[0].isoformat(), end.isoformat()
    tok = google_token()
    errs, src = [], {}
    for name, fn in (("GA4", lambda: ga4(tok, a, b)), ("Nuvemshop", lambda: nuvem(a, b)),
                     ("Google Ads", lambda: gads(tok, a, b)), ("Meta Ads", lambda: meta(a, b))):
        try:
            src[name] = fn()
        except Exception as e:
            errs.append(f"{name}: {e}")

    writes = {}  # tab -> {(row, colidx): value}
    for d in days:
        k, c, w = d.strftime("%Y%m%d"), 22 + d.day, writes.setdefault(TABS[d.month], {})
        if "GA4" in src:
            g = src["GA4"].get(k) or {"tot": 0, **{x: [0, 0.0] for x in ("dir", "org", "mail", "ref", "goo", "meta")}}
            w[(7, c)] = g["tot"]
            for row, key in ((15, "dir"), (16, "org"), (17, "mail"), (18, "ref")):
                w[(row, c)], w[(row + 10, c)] = g[key][0], round(g[key][1], 2)
            w[(45, c)], w[(51, c)] = g["goo"][0], round(g["goo"][1], 2)
            w[(57, c)], w[(63, c)] = g["meta"][0], round(g["meta"][1], 2)
        if "Nuvemshop" in src:
            n = src["Nuvemshop"].get(k, [0, 0.0])
            w[(9, c)], w[(11, c)] = n[0], round(n[1], 2)
        if "Google Ads" in src:
            cl, cost, val = src["Google Ads"].get(k, (0, 0.0, 0.0))
            w[(47, c)], w[(49, c)], w[(50, c)] = cl, round(cost, 2), round(val, 2)
        if "Meta Ads" in src:
            cl, sp, val = src["Meta Ads"].get(k, (0, 0.0, 0.0))
            w[(59, c)], w[(61, c)], w[(62, c)] = cl, round(sp, 2), round(val, 2)
    writes.setdefault(TABS[end.month], {})[(5, 4)] = end.day  # E5 = dia de ontem

    data, checks = [], {}
    for tab, cells in writes.items():
        try:
            g = grid(tok, tab, "FORMULA")
        except RuntimeError as e:
            errs.append(f"aba {tab} ilegível ({str(e)[:80]})")
            continue
        bad = [r for r, t in LABELS.items() if str(cell(g, r, 2)).strip() != t]
        if bad:
            errs.append(f"aba {tab} fora do layout (coluna C, linhas {bad[:5]})")
            continue
        days_bad = sorted({c - 22 for (r, c) in cells if r != 5 and str(cell(g, 6, c)).strip() != str(c - 22)})
        if days_bad:
            errs.append(f"aba {tab}: cabeçalho da linha 6 não bate nos dias {days_bad}")
            continue
        formulas = [f"{col(c + 1)}{r}" for (r, c) in cells if str(cell(g, r, c)).startswith("=")]
        if formulas:
            errs.append(f"aba {tab}: células com fórmula {formulas[:5]}")
            continue
        checks[tab] = cells
        data += [{"range": f"{tab}!{col(c + 1)}{r}", "values": [[v]]} for (r, c), v in cells.items()]

    if data and not dry:
        http(f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET}/values:batchUpdate",
             {"valueInputOption": "RAW", "data": data}, {"Authorization": "Bearer " + tok})
        for tab, cells in checks.items():
            g = grid(tok, tab, "UNFORMATTED_VALUE")
            diff = [f"{col(c + 1)}{r}" for (r, c), v in cells.items()
                    if not isinstance(cell(g, r, c), (int, float)) or abs(cell(g, r, c) - v) > 0.005]
            if diff:
                errs.append(f"aba {tab}: leitura diferente do gravado em {diff[:5]}")
    if errs:
        raise RuntimeError("; ".join(errs))


if __name__ == "__main__":
    try:
        main()
        print("OK")
    except Exception as e:
        print("ERRO: " + " ".join(f"{type(e).__name__}: {e}".split())[:500])
        sys.exit(1)
