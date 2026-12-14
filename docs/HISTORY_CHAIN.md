# Úplný audit řetězce veřejné historie (Phase 6)

Dřívější kontrola `archive_health.py` ověřuje aktuální a předcházející snímek. Nový doplňkový audit `history_chain.py` přehraje celý řetězec větve history od známého prvního snímku, pokud se vejde do rozpočtu. Nejde o nový sběrač ani úložiště.

## Co ověřuje

- Přesný kořen `d4f26db92863b5d5ddf42db4d9e2d41a0d337c73`, skutečné rodiče Git commitů a neměnnou posloupnost bez merge a bez skryté mělké hranice.
- Přesný seznam souborů, jejich typ, velikost a kontrolní součty. Znovu použije nezávislou kontrolu audit_public.py, včetně grafu, počtů a kontinuity Actions. Ztracená identita běhu, odlišná data neměnného commitu nebo neúplný řetězec jsou chyba.
- Sjednocení všech pozorovaných zdrojových commitů. Uvede rozdíl proti aktuálnímu grafu a zvlášť dříve připnuté kandidáty obnovy. Zmizení z grafu není důkaz smazání objektu. Výsledek neověřuje dostupnost původních Git objektů ani trvalé soukromé zálohy.
- Při explicitním dotazu na SHA najde první a poslední snímek, ve kterém bylo SHA skutečně pozorované. Volitelný výběr nejvýše 50 dříve pozorovaných SHA chybějících v aktuálním grafu obsahuje stejné důkazy. Nikdy nevypisuje původní text, logy ani neveřejné cesty.

## Použití

V důvěryhodné běžné kopii archivačního repozitáře, nikoli zdrojového enginu:

```powershell
git -c http.followRedirects=false fetch --no-tags https://github.com/Jasmetk0/squash-engine-archive.git "refs/heads/history:refs/remotes/origin/history"
python -B history_chain.py --archive .
python -B history_chain.py --archive . --missing-limit 20
```

Volba --sha přijímá přesné čtyřicetiznakové SHA zdrojového commitu. --tip přijímá přesné SHA historického veřejného snímku. Audit sám je offline; používá místní Git data a vytváří jen dočasné pracovní soubory. Před spuštěním musí být požadovaný řetězec dostupný v místním archivu. Nevytváří soukromé úložiště ani nemění zdroj.

Výchozí rozpočet: 128 snímků, 512 MiB logických dat, nejvýše 500 000 různých identit grafu, nejvýše 40 MiB na soubor. Při větší historii lze výslovně zvýšit --max-snapshots až na 2048 a --max-mib až na 2048. Vyčerpání rozpočtu nebo mělký řetězec vyvolají chybu bez tvrzení o úplnosti. Nejde o výkonnostní návrh pro neomezené přehrávání desítek let; další škálování vyžaduje ověřené kontrolní body.

Workflow `Audit complete public history chain` je pouze pro explicitní ruční spuštění na buuk a PR měnící tento audit. Nepřidává nový pravidelný náklad a nic nepublikuje. Stáhne nejvýše 129 úrovní veřejné historie a vypíše souhrn, nikoli seznam SHA. Síťový Git fetch workflow je oddělený od offline auditu, jehož `network_requests` je nula.

## Hranice tvrzení

`anchored_chain_complete` potvrzuje přehrání dostupného řetězce od připnutého kořene po zvolený snímek. Nepotvrzuje, že nebyla dříve ztracena nějaká dosud nepozorovaná historie, dostupnost logů/artefaktů ani kopii na zařízení vlastníka. Součet bajtů je logický objem načtených souborů jednotlivých snímků, nikoli fyzická komprese nebo síťový objem. Starší kandidáti nejsou automaticky přidáváni do původního soukromého sběru. Případná aktivace a použití pro skutečnou obnovu vyžadují samostatné rozhodnutí vlastníka.
