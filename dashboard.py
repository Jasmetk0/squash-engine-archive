"""Offline overview of a local archive, or a separately collected public census.

No template interpolation of repository-provided text. Render from integer counts,
UTC dates, Git OIDs and fixed labels. Nothing needs to connect back to GitHub.
"""

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _count(value):
    return value if type(value) is int and 0 <= value < 2**64 else None


def _number(value):
    if _count(value) is None:
        return "—"
    return f"{value:,}".replace(",", "\u202f")


def _bytes(value):
    if _count(value) is None:
        return "—"
    units = ("B", "KiB", "MiB", "GiB", "TiB", "PiB", "EiB")
    power = max(0, (value.bit_length() - 1) // 10)
    if not power:
        return f"{value} B"
    human = f"{value / (1024**power):.2f}".replace(".", ",")
    return f'<span title="{_number(value)} B">{human} {units[power]}</span>'


def _date(value):
    if isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|\+00:00)",
        value,
    ):
        try:
            utc = datetime.fromisoformat(value).astimezone(timezone.utc)
            return utc.strftime("%d. %m. %Y · %H:%M:%S UTC")
        except ValueError:
            pass
    return "—"


def _oid(value):
    if isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", value):
        return f"<code>{value}</code>"
    return "—"


def _cards(items):
    return '<div class="cards">' + "".join(
        f'<article><div class="label">{label}</div><strong>{value}</strong>'
        f'<small>{caption}</small></article>' for label, value, caption in items
    ) + "</div>"


def _fields(title, values, fields):
    rows = []
    for key, label in fields:
        format_value = _bytes if key.endswith("bytes") else _number
        rows.append(f"<dt>{label}</dt><dd>{format_value(values.get(key))}</dd>")
    return f'<section><h2>{title}</h2><dl>{"".join(rows)}</dl></section>'


def _table(title, headers, rows):
    if not rows:
        return f'<section><h2>{title}</h2><p>Pro tento přehled chybějí údaje.</p></section>'
    thead = "".join(f"<th scope=\"col\">{name}</th>" for name in headers)
    tbody = "".join(
        f'<tr><th scope="row">{label}</th>'
        + "".join(f"<td>{_number(v)}</td>" for v in values)
        + "</tr>"
        for label, *values in rows
    )
    return f"""<section class="search">
    <div class="row"><h2>{title}</h2>
      <label class="enhance">Filtr <input type="search" placeholder="Hledat v tabulce"></label>
    </div>
    <div class="scroll"><table aria-label="{title}">
      <thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody>
    </table></div>
    <small role="status" aria-live="polite"></small></section>"""


def _bars(points, name):
    peak = max((value or 0 for _, value in points), default=0) or 1
    bars = []
    for label, value in points:
        height = round((value or 0) * 100 / peak, 3)
        if value is None:
            bar = '<path d="M2 50h20" stroke="currentColor" stroke-dasharray="3 3"/>'
        elif value == 0:
            bar = '<path d="M2 99h20" stroke="currentColor"/>'
        else:
            bar = (f'<rect width="24" rx="1" y="{100-height:.3f}" '
                   f'height="{height}" fill="currentColor"/>')
        bars.append(f'<div class="bar"><b>{_number(value)}</b>'
                    f'<svg aria-hidden="true" viewBox="0 0 24 100" preserveAspectRatio="none">'
                    f'{bar}</svg><span>{label}</span></div>')
    return f"""<figure><figcaption>{name}</figcaption>
        <div class="bars scroll" tabindex="0" aria-label="{name}">{"".join(bars)}</div></figure>"""


def _chart(title, data, note):
    choices = "".join(
        f'<button type="button" aria-pressed="false">{name}</button>'
        for name, points in data
    )
    figures = "".join(_bars(points, name) for name, points in data)
    return (f'<section class="chart"><h2>{title}</h2><p>{note}</p>'
            f'<div class="switch enhance">{choices}</div>{figures}</section>')


def _public(data):
    src = _mapping(data)
    if any(key in src for key in ("git", "metadata", "months", "families", "rescue")):
        raise ValueError("Expected census JSON, received an archive report")
    observed = src.get("artifacts_complete") == 0
    if observed:
        src = dict(src, earliest_expiry=src.get("earliest_observed_expiry"))
        for suffix in ("live_bytes","live","expired","expiring_24h","expiring_7d"):
            src["artifacts_"+suffix] = src.get("artifacts_observed_"+suffix)
    cards = _cards([
        ("Commity", _number(src.get("commits_buuk")), "Větev buuk"),
        ("Pull requesty", _number(src.get("pulls")), "Otevřené i uzavřené"),
        ("Běhy Actions", _number(src.get("runs")), "Včetně neúspěšných"),
        ("Živé artefakty", _bytes(src.get("artifacts_live_bytes")), "Objem před expirací"),
    ])
    plots = _chart("Artefakty a pull requesty", [
        ("Artefakty", [("Živé", _count(src.get("artifacts_live"))),
                       ("Do 24 hodin", _count(src.get("artifacts_expiring_24h"))),
                       ("Do 7 dnů", _count(src.get("artifacts_expiring_7d"))),
                       ("Prošlé", _count(src.get("artifacts_expired")))]),
        ("Pull requesty", [("Otevřené", _count(src.get("pulls_open"))),
                           ("Uzavřené", _count(src.get("pulls_closed"))),
                           ("Sloučené v indexu", _count(src.get("pulls_merged_indexed")))]),
    ], "Časová okna se překrývají. Mezi uzavřenými PR jsou i ty sloučené.")
    state = [
        ("Čas inventury", _date(src.get("at"))),
        ("Založení repozitáře", _date(src.get("created_at"))),
        ("Nejbližší expirace artefaktu", _date(src.get("earliest_expiry"))),
        ("Commit na buuk", _oid(src.get("buuk_sha"))),
    ]
    info = '<section><h2>Stav zdroje</h2><dl>' + "".join(
        f"<dt>{key}</dt><dd>{value}</dd>" for key, value in state
    ) + "</dl></section>"
    sets = [
        ("Git", [
            ("size_kib", "Velikost repozitáře dle API (KiB)"), ("branches", "Větve"),
            ("tags", "Tagy"), ("refs", "Reference"),
            ("pull_heads", "Reference PR · head"), ("pull_merges", "Reference PR · merge"),
        ]),
        ("Spolupráce", [
            ("issues", "Issues bez PR"), ("issue_comments", "Komentáře u Issues a PR"),
            ("review_comments", "Komentáře k revizím PR"), ("commit_comments", "Komentáře u commitů"),
            ("milestones", "Milníky"), ("labels", "Štítky"), ("releases", "Vydání"),
        ]),
        ("GitHub Actions", [
            ("workflows", "Workflow"), ("runs", "Běhy"), ("artifacts", "Artefakty dle API"),
            ("artifacts_seen", "Prohlédnuté artefakty"), ("artifacts_live", "Živé artefakty"),
            ("artifacts_live_bytes", "Objem živých artefaktů"),
        ]),
        ("Průběh inventury", [
            ("requests", "Požadavky na API"), ("response_bytes", "Objem odpovědí"),
            ("error_count", "Hlášené chyby inventury"),
        ]),
    ]
    errors = src.get("errors")
    metrics = dict(src, error_count=len(errors) if isinstance(errors, dict) else None)
    details = "".join(_fields(name, metrics, keys) for name, keys in sets)
    warning = ("<section><h2>Neúplný průchod</h2><p>Počty a objem artefaktů zahrnují pouze ověřené položky. Seznam se mohl během čtení změnit.</p></section>" if observed else "")
    return warning + cards + plots + info + f'<div class="grid">{details}</div>'


_FAMILIES = {
    "issues": "Issues", "pulls": "Pull requesty", "runs": "Běhy Actions",
    "reviews": "Revize PR", "jobs": "Úlohy Actions", "comments": "Komentáře",
    "timeline": "Časová osa", "events": "Události", "review_comments": "Komentáře k revizím",
    "issue_events": "Události Issues", "files": "Změněné soubory",
    "pull_commits": "Commity v PR", "commit_comments": "Komentáře u commitů",
    "commits": "Commity", "artifacts": "Artefakty", "releases": "Vydání",
    "labels": "Štítky", "milestones": "Milníky", "workflows": "Workflow",
    "branches": "Větve", "tags": "Tagy", "statuses": "Stavy commitů", "checks": "Kontroly",
    "annotations": "Anotace", "repository": "Repozitář", "reactions": "Reakce",
}


def _private(data):
    src = _mapping(data)
    git = _mapping(src.get("git"))
    metadata = _mapping(src.get("metadata"))
    rescue = _mapping(src.get("rescue"))
    cards = _cards([
        ("Commity", _number(git.get("commits")), "Zachycená historie Gitu"),
        ("Záznamy", _number(metadata.get("records")), "Jedinečná metadata"),
        ("Verze", _number(metadata.get("versions")), "Včetně starších podob"),
        ("Mezery", _number(src.get("gaps")), "Evidované v přehledu"),
    ])
    months = sorted(
        (month, _mapping(item)) for month, item in _mapping(src.get("months")).items()
        if isinstance(month, str) and re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month)
    )
    timeline = ""
    if months:
        series = [
            ("pulls", "Nové PR"), ("merged", "Sloučené PR"),
            ("issues", "Nové issues"), ("runs", "Běhy Actions"),
        ]
        plots = [(name, [(month, _count(item.get(key))) for month, item in months])
                 for key, name in series]
        timeline = _chart(
            "Aktivita v čase", plots,
            "Měsíce v UTC podle data vytvoření, u sloučených PR podle data sloučení. "
            "Zobrazeny jsou pouze měsíce obsažené v archivu.",
        )
        timeline += _table(
            "Po měsících", ["Měsíc"] + [name for key, name in series],
            [(month, *(item.get(key) for key, name in series)) for month, item in reversed(months)],
        )
    else:
        timeline = "<section><h2>Aktivita v čase</h2><p>Měsíční údaje zatím chybějí.</p></section>"
    groups = []
    unknown = 0
    for family, item in _mapping(src.get("families")).items():
        name = _FAMILIES.get(family)
        if name is None:
            unknown += 1
            name = f"Další kategorie {unknown}"
        item = _mapping(item)
        groups.append((name, item.get("records"), item.get("versions")))
    breakdown = _table("Obsah archivu", ["Kategorie", "Záznamy", "Verze"],
                       sorted(groups, key=lambda row: row[0]))
    details = _fields("Git", git, [
        ("snapshots", "Snímky referencí"), ("objects", "Objekty"),
        ("refs", "Reference"), ("branches", "Větve"), ("tags", "Tagy"),
        ("pull_refs", "Reference PR"), ("bundle_bytes", "Objem balíků Git"),
    ])
    details += _fields("Metadata", metadata, [
        ("pages", "Stránky API"), ("records", "Záznamy"),
        ("versions", "Verze"), ("bytes", "Objem metadat"),
    ])
    details += _fields("Artefakty a logy", rescue, [
        ("artifacts_seen", "Zjištěné artefakty"), ("artifacts_saved", "Uložené artefakty"),
        ("logs_seen", "Zjištěné pokusy o běh"), ("logs_saved", "Uložené logy pokusů"),
        ("objects", "Uložené objekty"), ("bytes", "Objem objektů"),
    ])
    details += _fields("Stav stahování", rescue, [
        ("expired", "Prošlé"), ("pending", "Čekající"), ("failures", "Neúspěšné"),
        ("transferred_bytes", "Přenesená data"),
    ])
    return cards + timeline + breakdown + f'<div class="grid">{details}</div>'


_STYLE = """
*{box-sizing:border-box}
:root{--ink:#122f38;--accent:#116d62;--paper:#f4f4ef;--line:#dce1dc;--muted:#52666b}
body{margin:0;color:var(--ink);font:16px/1.5 system-ui,sans-serif;background:var(--paper)}
main,header>div{max-width:1120px;padding:0 24px;margin:auto}
header{background:var(--ink);color:white;padding:28px 0 64px}
.row{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.brand{font-weight:680;letter-spacing:-.02em;display:inline-flex;align-items:center;gap:10px}
.badge,.label{font-size:.77rem;letter-spacing:.1em;text-transform:uppercase;font-weight:700}
.badge{color:#102f36;background:#baf3ce;border-radius:4px;padding:5px 10px}
.public .badge{background:#ffcf99}
h1{font-size:clamp(2rem,6vw,4.4rem);line-height:1.04;letter-spacing:-.055em;margin:42px 0 16px}
h2{font-size:1.22rem;margin:0;letter-spacing:-.02em}
p{margin:8px 0;color:var(--muted);max-width:78ch}
header p{color:#d6e5e9}
small,figcaption,.label{color:var(--muted)}
main{margin-top:-36px;padding-bottom:24px}
.cards,.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.cards{grid-template-columns:repeat(4,minmax(0,1fr));margin-bottom:20px}
article,section{background:white;border:1px solid var(--line);border-radius:14px;padding:22px}
article{border-top:4px solid var(--accent)}
article:last-child{border-top-color:#e48c58}
strong{display:block;letter-spacing:-.045em;font-size:clamp(1.35rem,3vw,2rem);margin:8px 0}
strong,dd,td,b{font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main>section{margin-bottom:16px}
.grid{margin-bottom:18px}
dl{display:grid;grid-template-columns:1fr minmax(0,1fr);margin:12px 0 0}
dt,dd{margin:0;padding:10px 0;border-top:1px solid var(--line)}
dt{color:var(--muted);padding-right:10px}
dd,td{font-weight:650;text-align:right}
.scroll{overflow-x:auto}
figure{margin:18px 0 0}
figcaption{font-size:.9rem}
.bars{display:flex;gap:4px;padding:12px 0 16px}
.bar{display:flex;flex-direction:column;justify-content:end;align-items:center;gap:6px;flex:1 0 86px}
.bar svg{height:150px;width:100%;max-width:52px;color:var(--accent)}
.bar:hover svg{color:#ba5924}
.bar b{font-size:.92rem}
.bar span{font-size:.86rem;color:var(--muted);white-space:nowrap}
.enhance{display:none}
.js .switch{display:flex;gap:6px;flex-wrap:wrap;margin-top:16px}
.js label{display:inline}
button,input{font:inherit;border:1px solid #aebdba;color:var(--ink);background:white;
  border-radius:8px;padding:7px 12px;max-width:100%}
button{cursor:pointer}
button[aria-pressed=true]{background:var(--accent);color:white;border-color:var(--accent)}
:focus-visible{outline:3px solid #d87834;outline-offset:2px}
table{width:100%;border-collapse:collapse;font-size:.95rem;margin:12px 0}
th,td{padding:10px 6px;border-bottom:1px solid var(--line)}
th{text-align:left;font-weight:500}
thead th{color:var(--muted);font-size:.9rem;text-align:right}
thead th:first-child{text-align:left}
tbody tr:hover{background:#effaf3}
footer{padding:14px 0;font-size:.88rem;color:var(--muted)}
@media(max-width:850px){.cards{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:650px){.grid{grid-template-columns:1fr}main,header>div{padding-inline:13px}
  article,section{padding:14px}.cards{gap:8px}.label{letter-spacing:.03em}body{font-size:15px}}
@media print{.enhance,.js .switch,.js label{display:none}figure[hidden]{display:block}
  header{background:white;color:var(--ink)}header p{color:var(--muted)}article,figure{break-inside:avoid}
  .bars{flex-wrap:wrap}.scroll{overflow:visible}.bars svg{height:80px}}
"""

_SCRIPT = """
'use strict';
document.querySelectorAll('.chart').forEach(chart => {
  const tabs = chart.querySelectorAll('button'), figures = chart.querySelectorAll('figure');
  function select(index) {
    tabs.forEach((tab, i) => tab.setAttribute('aria-pressed', String(i === index)));
    figures.forEach((figure, i) => {figure.hidden = i !== index;});
    const bars = figures[index].querySelector('.bars');
    bars.scrollLeft = bars.scrollWidth;
  }
  tabs.forEach((tab, i) => tab.addEventListener('click', () => select(i)));
  select(0);
});
document.querySelectorAll('.search').forEach(section => {
  const input = section.querySelector('input'), rows = section.querySelectorAll('tbody tr');
  const status = section.querySelector('[role=status]');
  const fold = value => value.normalize('NFD').replace(/[\\u0300-\\u036f\\s]/g,'').toLowerCase();
  input.addEventListener('input', () => {
    let count = 0;
    rows.forEach(row => {
      row.hidden = !fold(row.textContent).includes(fold(input.value));
      if (!row.hidden) count++;
    });
    status.textContent = 'Zobrazeno ' + count + ' z ' + rows.length;
  });
});
document.documentElement.classList.add('js');
"""


def _digest(block):
    return base64.b64encode(hashlib.sha256(block.encode()).digest()).decode("ascii")


def _page(content, public):
    if public:
        badge, title = "Veřejná inventura", "Inventura zdroje"
        description = ("Počty hlášené rozhraním GitHub API. Inventura sama neukládá "
                       "soubory, komentáře, logy ani artefakty.")
    else:
        badge, title = "Soukromý archiv", "Historie projektu"
        description = ("Přehled uložených dat. Nezachycené změny mohou chybět "
                       "i v případě, že přehled nehlásí žádné mezery.")
    return f"""<!doctype html>
<html lang="cs"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; script-src 'sha256-{_digest(_SCRIPT)}'; style-src 'sha256-{_digest(_STYLE)}'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Squash Engine</title><style>{_STYLE}</style></head>
<body class="{'public' if public else 'private'}">
<header><div>
  <div class="row"><span class="brand">
    <svg aria-hidden="true" width="30" height="30" viewBox="0 0 30 30">
      <path d="M1 22l14 7 14-7M1 15l14 7 14-7M1 8l14 7 14-7L15 1z"
            stroke="#baf3ce" stroke-width="2" fill="none"/></svg>
    Squash Engine · Archive 1.0</span><span class="badge">{badge}</span></div>
  <h1>{title}</h1><p>{description}</p>
  <p>Pomlčka označuje neznámou hodnotu. Nula je naměřený počet.</p>
</div></header>
<main>{content}<footer>Squash Engine Archive · Tento přehled funguje offline.</footer></main>
<script>{_SCRIPT}</script></body></html>"""


def _save(output, html):
    output = Path(output)
    fd, temporary = tempfile.mkstemp(dir=output.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(html.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, output)
    finally:
        Path(temporary).unlink(missing_ok=True)


def render(report: dict, output: Path):
    """Write the local archive dashboard atomically into an existing directory."""
    _save(output, _page(_private(report), False))


def render_census(census: dict, output: Path):
    """Write a separate public inventory view containing only census metrics."""
    _save(output, _page(_public(census), True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build an offline public census dashboard")
    parser.add_argument("--census", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.census.resolve() == args.output.resolve():
        parser.error("Choose a separate output file")
    render_census(json.loads(args.census.read_text(encoding="utf-8")), args.output)
