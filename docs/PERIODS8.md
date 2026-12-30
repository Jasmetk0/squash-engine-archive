# Vývoj v čase

Použij ověřenou místní referenci `origin/statistics` podle [Memory API](MEMORY_API.md).
Následující příklady fungují v PowerShellu i v shellu Linuxu.

~~~sh
python -B project_memory.py periods --group month --since 2026-10-01
python -B project_memory.py periods --group week --subsystem save --since 2026-12-01
python -B project_memory.py periods --group interval --since 2026-12-01 --until 2026-12-30 --subsystem replay
~~~

`month` je kalendářní měsíc, `week` týden ISO včetně roku ISO, `interval` jeden součet.
Všechny hranice jsou v UTC a oba krajní dny se započítají.
Výstup zahrnuje jen průnik s denní řadou. `evidence.coverage` uvádí meze zdroje a případné oříznutí.
Poslední den může být neúplný. Chybějící den uvnitř řady a nesouhlas revizí zastaví výpočet.
Stránkování používá stejná pravidla jako Memory API. Každá stránka čte a kontroluje všechny tři tabulky včetně ověření měření proti reports.tsv, bez sítě a zápisů.

## Výklad výsledku

- `project` vždy popisuje celý projekt. Datum committera vymezuje práci v dostupném grafu. Změny řádků kódu používají heuristiku daily.py a vynechávají merge commity. Rebasy mohou zachytit tutéž práci vícekrát.
- `formal_pr_merges` počítá PR podle merged_at, `git_merges` commity s více rodiči. `reachable_from_buuk_at_capture` počítá všechny commity období dosažitelné z buuk při snímání, včetně `reachable_git_merges`. Dřívější datum commitu neříká, kdy se dostal na buuk.
- `--subsystem` omezuje výhradně `report_evidence`. Platí přesná operace z veřejného indexu (např. save, execute, transition) nebo skupina metrik replay, restore, ranking a storage definovaná v [engineering_periods.py](../engineering_periods.py). Soubory změněné v daném subsystému ani jejich PR z toho určit nelze. Skupiny se mohou překrývat.
- Identitu měření tvoří blob, řádek a pořadí v řádku. `distinct_blobs` počítá různé verze reportů. `example` odkazuje na první shodu v pořadí tabulky. Rozhoduje datum commitu nesoucího report. Měřená revize a datum spuštění mohou být jiné. Nula znamená pouze chybějící shodu ve vybrané části indexu.
- Ověřený přínos a subjektivní význam zůstávají nehodnocené. Pro hodnocení konkrétní změny vyžaduj samostatný důkaz.

## Kontrolní součty pro příklad replay

[Statistics 91fa674](https://github.com/Jasmetk0/squash-engine-archive/tree/91fa674c75601993c5348dc3201f23f55fb17690) z 30. 12. 2026 v 11:19:37 UTC.
Nezávislé sečtení [denních řádků 249–278](https://github.com/Jasmetk0/squash-engine-archive/blob/91fa674c75601993c5348dc3201f23f55fb17690/daily.tsv#L249-L278) dává 9 463 nemergovacích commitů, 663 Git merge commitů a 116 formálních sloučení PR. Z celkových 10 126 commitů bylo v okamžiku snímání 1 416 dosažitelných z buuk.
Filtr metriky replay nachází 10 řádků v 8 verzích reportů ([první shoda](https://github.com/Jasmetk0/squash-engine-archive/blob/91fa674c75601993c5348dc3201f23f55fb17690/benchmarks.tsv#L2442)).
Tyto hodnoty jsou očekáváním pro přesně tento snímek. Vstup je 24 181 B denních záznamů a 1 786 682 B měření a 185 476 B katalogu reportů. Soukromé originály se nepoužívají.
