# Experiment Intelligence · readiness audit

~~~powershell
python -B benchmark_readiness.py --archive .
~~~

Čte poslední veřejný statistický snímek z úplné lokální důvěryhodné historie statistics v refs/remotes/origin. Připne SHA, ověří ukotvenou lineární historii, přesný strom a manifest posledního snímku a jeho stávající sémantické kontrakty. Nepotřebuje API ani zdrojový checkout. Starší snímky v tomto dotazu sémanticky nepřehrává; k tomu slouží evidence_chain.py.

Výsledek počítá pokrytí reportů podle formátu a stavu, chybějící operaci, hráče, týden, společné vzory neúplnosti, jednotky a typy operací. Záznamy jsou měření podle lokátorů, nikoli nezávislé experimenty. Chybějící kontext je nula hráčů, nula týdnů nebo unspecified; počty jednotlivých chyb se překrývají, vzory jsou disjunktní.

Samostatně počítá výslovné dvojice ramen z jedné fyzické Markdown řádky a stejné verze reportu. Nezaměňuje cold/warm, druh metriky ani jednotky. Vyžaduje právě jeden záznam každého ramene. Různé jednotky se nepřevádějí, různá scénária se nepárují. JSON a JSONL se na základě pouhého čísla řádku nepárují, protože řádek může zahrnovat více objektů. same_public_scenario je jen kandidát k revizi, nikoli důkaz srovnatelnosti. Poměr, zrychlení ani regresi automaticky nepočítá.

Veřejná data neobsahují spolehlivě deklarovanou měřenou revizi, platformu, konfiguraci, hardware, režim vzorku, seed a warmup. První známý commit reportu není měřená revize. Hodnota automatically_comparable_measurements je proto nula. Nevyjadřuje neexistenci skutečných párových experimentů. Pro další analýzu jsou potřeba ověřené původní reporty a explicitní kontext; soukromé originály a úplnost zdroje zůstávají neposouzené.

Výchozí rozpočet: 128 snímků v řetězci, 128 MiB logických dat (poslední snímek), 10 000 reportů a 120 000 měření. Žádné automatické zápisy, časovače ani placená služba.
