#!/usr/bin/env python3
"""Checagem mensal dos redirecionamentos 301 de produtos da French Stripes.

Para cada URL antiga redirecionada, confere:
  1. se o produto voltou a ser publicado na Nuvemshop (o 301 esconderia a página dele);
  2. se o 301 ainda está no ar;
  3. se o destino do 301 ainda abre (200).
Saída: uma linha só, "OK" ou "ALERTA: ..." (código de saída 1).
Ao criar ou remover um redirecionamento no painel, atualize REDIRECTS.
"""
import json
import sys
import urllib.error
import urllib.request

STORE = "6012957"
SITE = "https://www.frenchstripes.com.br"
# handle antigo -> destino do 301 (criados em 10/12/2026)
REDIRECTS = {
    "echarpe-em-la-natural-creme": "/acessorios/",
    "echarpe-em-la-natural-cinza": "/acessorios/",
    "camisa-poa-camille": "/produtos/blusa-genevieve-poa-noir/",
    "camiseta-bordada-desolee-bleu": "/produtos/camiseta-desolee-marine/",
    "calca-jeans-chocolate-olivia": "/produtos/calca-jeans-sable-olivia/",
    "sueter-trancado-agnes": "/tricots/",
    "blusa-listrada-leanne-edition-limitee": "/produtos/blusa-listrada-marinho-leanne-maison-de-campagne/",
    "blusa-listrada-bege-maelle-iykza": "/produtos/blusa-listrada-bege-maelle/",
    "blusa-listrada-trama-marinho-lilou": "/produtos/blusa-listrada-trama-bege-lilou/",
    "camiseta-cinza-bordada-sardines": "/camisetas/",
    "camiseta-algodao-amarela-tarte-au-citron": "/camisetas/",
}
UA = {"User-Agent": "Mozilla/5.0 (FrenchStripes-redirect-check)"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def status(url, follow=True):
    opener = urllib.request.build_opener() if follow else urllib.request.build_opener(NoRedirect)
    try:
        return opener.open(urllib.request.Request(url, headers=UA), timeout=30).status
    except urllib.error.HTTPError as e:
        return e.code


def published_handles():
    out, page = {}, 1
    while True:
        url = (f"https://api.nuvemshop.com.br/v1/{STORE}/products?per_page=200&page={page}"
               "&fields=handle,published")
        try:
            batch = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                break
            raise
        if not batch:
            break
        for p in batch:
            out[(p.get("handle") or {}).get("pt")] = p.get("published")
        page += 1
    return out


def main():
    alerts = []
    try:
        prods = published_handles()
    except Exception as e:
        print(f"ERRO: Nuvemshop: {str(e)[:120]}")
        return 1
    for handle, target in REDIRECTS.items():
        src = f"{SITE}/produtos/{handle}/"
        if prods.get(handle):
            alerts.append(f"{handle} foi reativado: remover o 301 para {target}")
            continue
        if status(src, follow=False) not in (301, 302, 308):
            alerts.append(f"{handle}: o 301 sumiu (a URL antiga não redireciona)")
        s = status(SITE + target)
        if s != 200:
            alerts.append(f"{handle}: destino {target} responde {s}")
    if alerts:
        print("ALERTA: " + " | ".join(alerts))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
