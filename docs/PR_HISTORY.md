# Historie pozorování PR pro Project Memory

~~~powershell
python -B pr_history.py --number 2169 --limit 5 --budget 8192
~~~

Vyžaduje úplnou důvěryhodnou lokální historii čtyř veřejných větví history, statistics, conversations, events v refs/remotes/origin. Nečte soukromé originály, nespouští kód ani workflow zdroje, nic nepublikuje.

Připne špičky, ověří ukotvenou lineární historii, přesné stromy a manifesty. Pro každý doložený PR head, skutečný merge a dočasnou pull_merge referenci udržuje oddělené role. Dohledá stejné SHA v commitech, bězích, reportech, měřeních a hranách událostí. Diskuse a události propojuje rovněž přes přesné číslo. Dočasný test merge není skutečné sloučení. Shoda SHA není důkaz členství commitu v PR, autorství, příčiny regrese ani měřené revize; report mohl být uložen později. Nepoužívá spekulativní procházení předků ani shodu textu. Předchozí pokusy Actions řeší samostatné rozšíření #18.

Každý výsledek má větev, SHA snímku, čas dokončení pozorování, tabulku, fyzický řádek a typ vazby. Pořadí je podle času pozorování snímku; vlastní časy událostí zůstávají v záznamech. Stejná identita ve dvou snímcích je dvě pozorování, nikoli dva běhy či dvě měření. Shrnutí počítá pozorování a unikátní SHA s rolemi, nikoli počet unikátních běhů či úplnost projektu. V prvním statistickém snímku chybí katalog reportů; ověřená legacy výjimka zůstává omezena na připnutý genesis.

Pro runs se při samostatné obnově indexu použije runs_finished_at. Starší snímky bez této položky používají čas celé projekce. Plné přehrání načítá i předchozí verze tabulek do paměti. Při omezené RAM použij poslední snímky přes project_memory.py. Limit logických bajtů neurčuje špičkovou RAM.

Stránkování používá stávající bajtový limit Project Memory. Výchozí hranice jsou 128 snímků na větev, 512 MiB logických dat celkem, 50 000 odpovídajících pozorování a 10 000 doložených revizí. Po změně snímků použij nový dotaz bez kurzoru. Při překročení hranice nebo neověřené vazbě nástroj bezpečně odmítne výstup. Úplnost zdroje, soukromé originály ani skutečné členství změn v PR nejsou posouzeny.
