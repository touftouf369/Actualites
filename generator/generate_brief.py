"""Génère le brief du matin à partir de plusieurs flux RSS, résumé par Claude.

Usage :
    python generator/generate_brief.py            # appel à l'API Claude (ANTHROPIC_API_KEY requis)
    python generator/generate_brief.py --dry-run  # sans IA : pour tester l'affichage

Le résultat est écrit dans web/data/ :
    AAAA-MM-JJ.json  le brief du jour
    latest.json      copie du dernier brief
    index.json       liste des dates disponibles (pour le swipe vers la veille)
"""

from __future__ import annotations

import argparse
import email.utils
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "generator" / "config.json").read_text(encoding="utf-8"))
DATA_DIR = ROOT / "web" / "data"
UA = "Mozilla/5.0 (compatible; BriefDuMatin/1.0)"

SOURCE_NAMES = {
    "lemonde.fr": "Le Monde",
    "francetvinfo.fr": "franceinfo",
    "lefigaro.fr": "Le Figaro",
    "20minutes.fr": "20 Minutes",
    "futura-sciences.com": "Futura",
    "sciencesetavenir.fr": "Sciences et Avenir",
    "nature.com": "Nature",
    "numerama.com": "Numerama",
    "01net.com": "01net",
    "frandroid.com": "Frandroid",
    "liberation.fr": "Libération",
    "ouest-france.fr": "Ouest-France",
    "la-croix.com": "La Croix",
    "bfmtv.com": "BFMTV",
    "rfi.fr": "RFI",
}


# --------------------------------------------------------------------------- flux RSS

def _text(el: ET.Element | None) -> str:
    if el is None:
        return ""
    raw = "".join(el.itertext())
    raw = re.sub(r"<[^>]+>", " ", html.unescape(raw))
    return re.sub(r"\s+", " ", raw).strip()


def _date(value: str) -> datetime | None:
    if not value:
        return None
    try:
        d = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def fetch_feed(url: str) -> list[dict]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            root = ET.fromstring(r.read())
    except Exception as exc:  # un flux en panne ne doit pas bloquer le brief
        print(f"[flux ignoré] {url} : {exc}", file=sys.stderr)
        return []
    host = urlparse(url).netloc.removeprefix("www.")
    source = SOURCE_NAMES.get(host, host)
    out = []
    # RSS 2.0 et RDF (<item>) ou Atom (<entry>)
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        fields = {c.tag.split("}")[-1]: c for c in it}

        def first(*names: str) -> ET.Element | None:
            return next((fields[n] for n in names if n in fields), None)

        link = fields.get("link")
        href = (link.get("href") if link is not None and link.get("href") else _text(link))
        published = _date(_text(first("pubDate", "published", "updated", "date")))
        title = _text(fields.get("title"))
        if not title or not href:
            continue
        out.append({
            "source": source,
            "title": title,
            "desc": _text(first("description", "summary", "encoded"))[:400],
            "url": href.strip(),
            "published": published,
        })
    return out


_EXCLUDE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in CONFIG["exclude_keywords"]) + r")s?\b", re.IGNORECASE
)


def collect(general_max: int = 90, theme_max: int = 40) -> dict[str, list[dict]]:
    """Renvoie les articles récents et non politiques, regroupés par thème."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=CONFIG["lookback_hours"])
    groups = {t["id"]: t["feeds"] for t in CONFIG["themes"] if t["feeds"]}
    groups["general"] = CONFIG["general_feeds"]
    urls = sorted({u for feeds in groups.values() for u in feeds})
    with ThreadPoolExecutor(max_workers=8) as pool:
        fetched = dict(zip(urls, pool.map(fetch_feed, urls)))

    seen: set[str] = set()
    result: dict[str, list[dict]] = {}
    for gid, feeds in groups.items():
        # On alterne entre les médias pour garder une diversité de lignes éditoriales.
        queues = [list(fetched[u]) for u in feeds]
        items = []
        while any(queues):
            for q in queues:
                if not q:
                    continue
                a = q.pop(0)
                key = re.sub(r"\W+", "", a["title"].lower())[:80]
                if key in seen or (a["published"] and a["published"] < cutoff):
                    continue
                if _EXCLUDE.search(a["title"] + " " + a["desc"]):
                    continue
                seen.add(key)
                items.append(a)
        result[gid] = items[: general_max if gid == "general" else theme_max]
    return result


# --------------------------------------------------------------------------- IA

class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    summary: str
    source_ids: list[str]
    perspective: str  # regard critique : divergences entre sources, info non confirmée… ("" si rien à signaler)


class Theme(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    items: list[Item]


class Figure(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str
    explanation: str
    source_ids: list[str]


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    top: list[Item]
    themes: list[Theme]
    figure: Figure


def build_prompt(groups: dict[str, list[dict]], index: dict[str, dict], today: str) -> str:
    lines = []
    for gid, items in groups.items():
        lines.append(f"\n## Groupe « {gid} »")
        for a in items:
            aid = f"a{len(index) + 1}"
            index[aid] = a
            lines.append(f"[{aid}] ({a['source']}) {a['title']} — {a['desc']}")
    themes = "\n".join(f"- {t['id']} : {t['name']} — jusqu'à {t['max_items']} sujet(s)" for t in CONFIG["themes"])
    lo, hi = CONFIG["summary_words"]
    excl = "\n".join(f"- {e}" for e in CONFIG["exclude_topics"])
    return f"""Nous sommes le {today}. Tu rédiges le brief d'actualité du matin d'un lecteur français.
Il doit pouvoir tout lire en moins de {CONFIG['max_reading_minutes']} minutes.

Voici les articles publiés ces dernières heures par plusieurs médias, identifiés par [id] :
{''.join(chr(10) + l for l in lines)}

Ta mission :
1. « top » : choisis les {CONFIG['top_items']} informations les plus importantes ou marquantes du jour,
   tous thèmes confondus (par exemple une grande découverte scientifique, une avancée médicale,
   un événement sportif majeur, une annonce économique qui touche le quotidien).
2. « themes » : pour chacun des thèmes ci-dessous, choisis les meilleurs sujets restants
   (sans répéter ceux du top). Le thème « bonne » contient une seule histoire positive et inspirante,
   prise dans n'importe quel groupe.
{themes}
3. « figure » : un chiffre marquant du jour tiré des articles, avec une phrase d'explication.

Règles strictes :
- N'inclus AUCUN sujet relevant de :
{excl}
  Si un article touche à ces sujets, même indirectement, ignore-le. Dans le doute, écarte-le.
- Neutralité absolue : le brief ne doit favoriser aucun parti, aucune idéologie, aucun camp.
  Vocabulaire factuel, sans adjectifs chargés ni formules militantes. Ne reprends jamais le ton
  ou l'angle d'un média : reformule avec tes propres mots, de façon descriptive.
- Esprit critique sur les sources :
  * Les médias listés ont des lignes éditoriales différentes. Pour chaque sujet, compare ce qu'en
    disent les différentes sources présentes et privilégie les faits sur lesquels elles convergent.
  * Préfère les sujets couverts par plusieurs médias ; un sujet vu par une seule source n'est retenu
    que s'il vient d'une source spécialisée fiable (revue scientifique, organisme officiel cité).
  * Distingue faits établis, annonces (« selon X ») et hypothèses. N'avance rien comme certain
    si les articles ne le présentent pas comme tel. N'invente aucun fait absent des articles.
  * Méfie-toi des titres sensationnalistes, des études non publiées ou non relues, des chiffres sans
    source : vérifie qu'ils sont étayés dans le résumé, sinon écarte le sujet ou signale la réserve.
  * « perspective » : une phrase courte qui aide le lecteur à prendre du recul, UNIQUEMENT si c'est
    utile : divergence entre médias sur un chiffre ou une interprétation, information pas encore
    confirmée, étude préliminaire, conflit d'intérêts possible, point de vue d'une autre source.
    Cite les médias concernés. Sinon, laisse une chaîne vide.
- Chaque « summary » fait entre {lo} et {hi} mots (4 à 5 lignes sur un téléphone) : ce qui s'est passé,
  le contexte utile, et ce que ça change concrètement. Phrases courtes, sans jargon.
- Quand plusieurs articles parlent du même sujet, fusionne-les en un seul sujet et cite tous leurs ids.
- « title » : un titre clair et neutre de 12 mots maximum, sans point final.
- « source_ids » : uniquement des ids présents ci-dessus.
- Les « id » de thème doivent être exactement : {', '.join(t['id'] for t in CONFIG['themes'])}.
- Un thème sans sujet pertinent peut avoir une liste vide : mieux vaut moins de sujets que des sujets clivants.
Écris en français."""


def summarize(groups: dict[str, list[dict]], index: dict[str, dict], today: str) -> Brief:
    import anthropic

    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=CONFIG["model"],
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={
            "effort": CONFIG["effort"],
            "format": {"type": "json_schema", "schema": Brief.model_json_schema()},
        },
        messages=[{"role": "user", "content": build_prompt(groups, index, today)}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Le modèle a refusé de générer le brief.")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Réponse tronquée (max_tokens atteint).")
    text = "".join(b.text for b in response.content if b.type == "text")
    return Brief.model_validate_json(text)


def dry_run(groups: dict[str, list[dict]], index: dict[str, dict]) -> Brief:
    """Brief sans IA : reprend les premiers articles de chaque groupe (pour tester l'appli)."""
    def item(a: dict) -> Item:
        aid = f"a{len(index) + 1}"
        index[aid] = a
        return Item(title=a["title"], summary=a["desc"] or a["title"], source_ids=[aid], perspective="")

    general = groups.get("general", [])
    top = [item(a) for a in general[: CONFIG["top_items"]]]
    themes = [Theme(id=t["id"], items=[item(a) for a in groups.get(t["id"], [])[: t["max_items"]]])
              for t in CONFIG["themes"]]
    return Brief(top=top, themes=themes, figure=Figure(value="—", explanation="Mode test sans IA.", source_ids=[]))


# --------------------------------------------------------------------------- sortie

def to_json(brief: Brief, index: dict[str, dict], now: datetime) -> dict:
    def sources(ids: list[str]) -> list[dict]:
        out, seen = [], set()
        for i in ids:
            a = index.get(i)
            if a and a["url"] not in seen:
                seen.add(a["url"])
                out.append({"name": a["source"], "url": a["url"]})
        return out

    def item(it: Item) -> dict:
        return {"title": it.title, "summary": it.summary, "perspective": it.perspective.strip(),
                "sources": sources(it.source_ids)}

    by_id = {t.id: t for t in brief.themes}
    themes = [
        {"id": t["id"], "name": t["name"], "color": t["color"],
         "items": [item(i) for i in by_id[t["id"]].items[: t["max_items"]]] if t["id"] in by_id else []}
        for t in CONFIG["themes"]
    ]
    themes = [t for t in themes if t["items"]]
    top = [item(i) for i in brief.top]
    words = sum(len(i["summary"].split()) + len(i["title"].split()) for i in top) + sum(
        len(i["summary"].split()) + len(i["title"].split()) for t in themes for i in t["items"])
    return {
        "date": now.date().isoformat(),
        "generated_at": now.isoformat(timespec="minutes"),
        "reading_minutes": max(1, round(words / 180)),
        "top": top,
        "figure": {"value": brief.figure.value, "explanation": brief.figure.explanation,
                   "sources": sources(brief.figure.source_ids)},
        "themes": themes,
    }


def write(doc: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(doc, ensure_ascii=False, indent=1)
    (DATA_DIR / f"{doc['date']}.json").write_text(payload, encoding="utf-8")
    (DATA_DIR / "latest.json").write_text(payload, encoding="utf-8")
    dates = sorted((p.stem for p in DATA_DIR.glob("????-??-??.json")), reverse=True)
    keep, drop = dates[: CONFIG["history_days"]], dates[CONFIG["history_days"]:]
    for d in drop:
        (DATA_DIR / f"{d}.json").unlink()
    (DATA_DIR / "index.json").write_text(json.dumps({"dates": keep}, indent=1), encoding="utf-8")


WORK = ROOT / "generator" / ".work"


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="sans appel à l'IA")
    mode.add_argument("--export", action="store_true",
                      help="prépare les articles et la consigne dans generator/.work/ (rédaction par Claude hors API)")
    mode.add_argument("--import-brief", metavar="FICHIER",
                      help="publie un brief JSON rédigé à partir de l'export")
    args = parser.parse_args()

    now = datetime.now(ZoneInfo(CONFIG["timezone"]))
    today = now.strftime("%d/%m/%Y")

    if args.import_brief:
        index = json.loads((WORK / "index.json").read_text(encoding="utf-8"))
        brief = Brief.model_validate_json(Path(args.import_brief).read_text(encoding="utf-8"))
        unknown = {i for it in brief.top + [x for t in brief.themes for x in t.items] for i in it.source_ids} - set(index)
        if unknown:
            sys.exit(f"Ids de sources inconnus : {sorted(unknown)}")
        _finish(brief, index, now)
        return

    groups = collect(45, 15) if args.export else collect()
    total = sum(len(v) for v in groups.values())
    print(f"{total} articles retenus après filtrage")
    if total == 0:
        sys.exit("Aucun article récupéré : brief non généré.")

    index: dict[str, dict] = {}
    if args.export:
        WORK.mkdir(parents=True, exist_ok=True)
        prompt = build_prompt(groups, index, today)
        schema = json.dumps(Brief.model_json_schema(), ensure_ascii=False)
        prompt += ("\n\nRéponds UNIQUEMENT par un objet JSON conforme à ce schéma JSON "
                   f"(à enregistrer dans generator/.work/brief.json) :\n{schema}\n")
        (WORK / "prompt.md").write_text(prompt, encoding="utf-8")
        (WORK / "index.json").write_text(json.dumps(
            {k: {**v, "published": None} for k, v in index.items()}, ensure_ascii=False), encoding="utf-8")
        print(f"Consigne écrite dans {WORK / 'prompt.md'} ({len(prompt)} caractères)")
        return

    brief = dry_run(groups, index) if args.dry_run else summarize(groups, index, today)
    _finish(brief, index, now)


def _finish(brief: Brief, index: dict[str, dict], now: datetime) -> None:
    doc = to_json(brief, index, now)
    write(doc)
    print(f"Brief du {doc['date']} écrit : {sum(len(t['items']) for t in doc['themes']) + len(doc['top'])} sujets, "
          f"~{doc['reading_minutes']} min de lecture")


if __name__ == "__main__":
    main()
