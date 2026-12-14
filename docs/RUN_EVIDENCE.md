# Sjednocený důkaz o běhu Actions

Rozšíření Project Memory je výhradně lokální čtečka ověřené veřejné kopie archivu. Nespouští zdrojové workflow ani nečte originální logy.

Po načtení úplné historie větví history a attempts do refs/remotes/origin:

~~~powershell
python -B run_evidence.py --run 35592172371 --limit 5 --budget 4096
~~~

Program připne obě špičky, ověří jejich ukotvenou lineární historii, přesný strom a SHA-256 manifesty potřebných snímků. Ověří vazbu attempts na citovaný history snímek a použije i poslední pozorovaný history snímek. Starší pozorování není přepsáno novějším. Každý záznam nese zdroj a fyzický řádek; zdrojová tabulka, SHA a čas jsou v evidence. Shodný pokus ze dvou časových řezů má dvě pozorování, ale počítá se jako jediná identita.

Pole latest_attempt je poslední číslo ve veřejném indexu, nikoli živý stav GitHubu. not_observed_within_latest je počet chybějících identit v známé řadě 1 až latest_attempt. Pokud běh není v posledním snímku, oba ukazatele pokrytí jsou null. prior_at_linked_cut rozlišuje dřívější pokusy očekávané v době attempts snímku; not_prior_at_linked_cut není tvrzení, že pokus vznikl až po tomto snímku. outside_latest_observation uchovává pozorování mimo aktuálně doloženou řadu. Úspěch pozorování neprokazuje dostupnost logu, jednotlivých jobů ani soukromých originálů. Není-li pokus doložen, výstup jej označí not_observed, nikdy failure.

Stránkování používá stejný kurzor a bajtový limit jako Project Memory; při změně snímků se kurzor odmítne. Pro více než 128 snímků lze zvyšovat --max-snapshots (nejvýše 2048). Výchozí čtecí rozpočet je 128 MiB, maximálně 512 MiB. Při překročení hranice nebo neověřené vazbě nástroj odmítne výstup. Čtení Git objektů je lokální, žádné API ani automatická publikace. Logical bytes nejsou fyzická spotřeba disku ani tokeny.
