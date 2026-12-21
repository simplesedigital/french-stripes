#!/usr/bin/env python3
"""Troca dos textos de Natal para o pós-Natal (aplicar em 26/12).

- Categoria Noël: título/descrição SEO de "presentes de Natal" para "looks de festa e réveillon".
- Categoria SALE: título/descrição SEO mirando "liquidação".
- 6 posts do blog: a linha "Pensando em presente de Natal? ... /noel/" vira um convite para /sale/.

Sem --apply, só mostra o que mudaria. Com --apply, grava backup antes e confere tudo depois.
Cuidados da API (aprendidos em 10/12):
- PUT de post despublica e apaga a capa: o corpo leva a capa, o User-Agent leva o nome do autor
  e, se o post estava publicado, chama-se PATCH .../publish em seguida.
- PUT de categoria (v1) apaga name/description/handle se não forem enviados junto.
"""
import argparse
import json
import os
import re
import sys
import time

import requests

STORE = "6012957"
SITE = "https://www.frenchstripes.com.br"
CAT = f"https://api.nuvemshop.com.br/v1/{STORE}/categories"
POSTS = f"https://api.nuvemshop.com.br/2025-03/{STORE}/blogs/0195d90b-2b1a-7dd1-9855-f50248f2ab1e/posts"
UA = {"User-Agent": "Mozilla/5.0 (FrenchStripes-troca-janeiro)"}

CATEGORIES = {
    31267183: ("noel",
               "Coleção Noël | Looks de Festa e Réveillon | French Stripes",
               "Looks de festa e réveillon com estilo francês: blusas de laço, camisas bordadas, vestidos e calças "
               "em veludo. Frete grátis acima de R$ 549 e 5% OFF no Pix."),
    30450789: ("sale",
               "Liquidação de Moda Feminina Estilo Francês | SALE French Stripes",
               "Liquidação French Stripes: últimas peças com condições especiais em marinières, vestidos, camisas e "
               "acessórios. Frete grátis acima de R$ 549 e 5% OFF no Pix."),
}
POST_IDS = [
    "01a13b08-93af-7cc8-8317-8d81c062023b",  # camiseta listrada 10 looks
    "01a112a3-dee5-7113-ba0b-08b8450d778c",  # estilo francês 10 códigos
    "01a11289-b257-7cc8-826e-82a8f49e2d8d",  # moda francesa
    "01962622-976f-722b-bd82-4b1a155c1f06",  # marinière
    "01962571-d6ad-722b-bd79-6452337a19e6",  # je ne sais quoi
    "0196256d-828b-744f-bb3e-20a0213000a3",  # maria antonieta
]
OLD_LINE = re.compile(r'Pensando em presente de Natal\?\s*Veja a <a href="[^"]*/noel/">sele\S+ No\S+</a>, '
                      r'com frete gr\S+ acima de R\$ 549\.')
NEW_LINE = (f'Confira também as <a href="{SITE}/sale/">peças em SALE</a>, com condições especiais '
            'e frete grátis acima de R$ 549.')


def live_ok(path):
    r = requests.get(SITE + path, headers=UA, timeout=30)
    return r.status_code == 200 and "Erro - 404" not in r.text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--backup-dir", default="backup_troca_janeiro")
    a = ap.parse_args()

    # pré-condições
    sale = requests.get(SITE + "/sale/", headers=UA, timeout=30).text
    n_sale = len(set(re.findall(r"/produtos/([a-z0-9-]+)/", sale)))
    if n_sale < 4:
        print(f"ERRO: /sale/ tem só {n_sale} produtos; não troco os links para lá.")
        return 1

    cats = {cid: requests.get(f"{CAT}/{cid}", timeout=30).json() for cid in CATEGORIES}
    posts = {pid: requests.get(f"{POSTS}/{pid}", timeout=30).json() for pid in POST_IDS}
    plan = []
    for cid, (handle, title, desc) in CATEGORIES.items():
        c = cats[cid]
        if c["handle"]["pt"] != handle:
            print(f"ERRO: categoria {cid} não é {handle}")
            return 1
        plan.append(f"categoria {handle}: '{c['seo_title']['pt']}' -> '{title}'")
    for pid, p in posts.items():
        n = len(OLD_LINE.findall(p["data"][0]["content"]))
        if n != 1:
            plan.append(f"post {p['data'][0]['handle'][:40]}: linha de Natal encontrada {n}x, NÃO será alterado")
        else:
            plan.append(f"post {p['data'][0]['handle'][:40]}: linha de Natal -> link /sale/")
    print("\n".join(plan))
    if not a.apply:
        print(f"DRY-RUN OK (/sale/ com {n_sale} produtos). Nada foi gravado.")
        return 0

    os.makedirs(a.backup_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    json.dump({"categories": cats, "posts": posts}, open(f"{a.backup_dir}/antes_{stamp}.json", "w"),
              ensure_ascii=False, indent=1)

    errors = []
    for cid, (handle, title, desc) in CATEGORIES.items():
        c = cats[cid]
        body = {"name": c["name"], "handle": c["handle"],
                "seo_title": {"pt": title}, "seo_description": {"pt": desc}}
        if (c.get("description") or {}).get("pt"):
            body["description"] = c["description"]
        r = requests.put(f"{CAT}/{cid}", json=body, timeout=30)
        k = requests.get(f"{CAT}/{cid}", timeout=30).json()
        if r.status_code != 200 or k["name"] != c["name"] or k["description"] != c["description"] \
                or k["seo_title"]["pt"] != title:
            errors.append(f"categoria {handle}: verificação falhou ({r.status_code})")

    for pid, p in posts.items():
        d = p["data"][0]
        if len(OLD_LINE.findall(d["content"])) != 1:
            continue
        content = OLD_LINE.sub(NEW_LINE, d["content"])
        meta = {k: d[k] for k in ("title", "handle", "summary", "seo_title", "seo_description")}
        meta["language"] = d["language"]
        body = {"metadata": meta, "content": content}
        if p.get("thumbnail"):
            body["thumbnail"] = p["thumbnail"]
        hdr = {"User-Agent": p["author"]["name"]}
        r = requests.put(f"{POSTS}/{pid}", json=body, headers=hdr, timeout=30)
        if p.get("published_at"):
            requests.patch(f"{POSTS}/{pid}/publish", json={}, headers=hdr, timeout=30)
        k = requests.get(f"{POSTS}/{pid}", timeout=30).json()
        ok = (r.status_code == 204 and bool(k["published_at"]) == bool(p["published_at"])
              and k["thumbnail"] == p["thumbnail"] and k["author"]["name"] == p["author"]["name"]
              and NEW_LINE.split("<a")[0] in k["data"][0]["content"])
        if not ok or (p.get("published_at") and not live_ok(f"/blog/posts/{d['handle']}/")):
            errors.append(f"post {d['handle'][:40]}: verificação falhou")

    for path in ("/noel/", "/sale/"):
        if not live_ok(path):
            errors.append(f"{path} não abre")
    if errors:
        print("ERRO: " + " | ".join(errors))
        return 1
    print(f"OK: 2 categorias e {sum(1 for p in posts.values() if OLD_LINE.search(p['data'][0]['content']))} "
          f"posts trocados. Backup em {a.backup_dir}/antes_{stamp}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
