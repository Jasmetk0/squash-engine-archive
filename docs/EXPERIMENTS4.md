# Historie experimentů a původ měření

## Dvě vrstvy

Číselný export benchmark_index.py zachovává dosavadní sloupce. Jeden záznam identifikuje SHA původního blobu, řádek a pořadí měření v tomto řádku pro konkrétní verzi parseru. U JSON dokumentu je číslo řádku vždy 1. U JSONL a Markdownu jde o fyzický řádek. Při změně parseru se pořadí může změnit, proto k výsledku připoj také commit archivu s verzí parseru. První známý commit reportu slouží k dohledání dokumentu. Testovaná revize může být jiná.

Soukromý index v experiments4.py přidává přesnou cestu v Git, zdrojové verze dokumentu, rozpoznané zmínky o rozhodnutích a technologických generacích a dostupný kontext měření. Tento index patří výhradně na chráněný disk. Vytvářej ho v samostatné místní databázi, nikdy v primárním indexu soukromých odpovědí.

## Metodika

- Nové čtečky vycházejí ze schémat dříve nerozpoznaných reportů v [katalogu](https://github.com/Jasmetk0/squash-engine-archive/blob/7d25bea5fb3480d17a6221bc762a29066fbd54a4/reports.tsv). Rozlišují čas vlastního a vnořeného volání, dobu sezony, obnovu, čtení, zápis, objem databáze a přenos. Přibyly sloupce párových měření s označením ramene za názvem metriky a sloupce s výslovně uvedeným mediánem.
- Jednotky MB a MiB zůstávají oddělené. Pole RSS s příponou _mb označujeme MB podle názvu v reportu. Bez dalšího důkazu neznáme převodní základ konkrétního nástroje. Obdobně se nesčítají sekundy, milisekundy a nanosekundy. Samotné hodnoty wall a cpu bez jednotky zůstávají mimo export s výjimkou již doložených dvou původních formátů.
- Čas, hráči, týden a operace pocházejí ze stejného záznamu. Záznam bez jednoznačné operace nese unspecified, neznámý týden nebo počet hráčů 0. Nadřazené parametry JSON se do podřízené položky nepřenášejí. Nejednoznačné, chybné a nečíselné hodnoty nejsou podkladem pro výpočet změny.
- Soukromá vazba na měřenou revizi vznikne jen pro jedinou výslovně deklarovanou úplnou SHA v poli tested_commit_sha, measured_sha nebo measured_revision. Identifikátor je tvrzením reportu. Před vyhodnocením ověř jeho přítomnost v obnoveném Git grafu a původ reportu.
- Kandidát na srovnání potřebuje pojmenovanou operaci, metriku, jednotku, hráče, týden, rozpoznanou platformu, deklarovanou revizi a otisk explicitní konfigurace. Shoda skupiny sama nepotvrzuje srovnatelnost. Prověř stroj, typ vzorku, počet opakování, seed a stav zahřátí. Neznámé položky nezahrnuj do automatického hodnocení regresí.
- Značky DECIDED, PROVISIONAL, TARGET, OPEN, DEFERRED a LATER a zmínky o generacích, experimentech či regresích dávají odkaz na konkrétní řádek k ručnímu přečtení. Odlišuj popis stavu, souhlas a skutečné začlenění do kódu.

## Použití uvnitř soukromého procesu

Předej funkci `experiments4.build(repo, db)` cestu typu Path k obnovenému bare repozitáři a samostatné spojení sqlite3. Jedna transakce obnoví tři odvozené tabulky. Při chybě zůstanou předchozí řádky zachované.

| Tabulka | Význam |
| --- | --- |
| experiment_sources | Blob, commit zveřejnění, čas committera, přesná binární cesta a kategorie. Změny vůči prvnímu rodiči zahrnují merge. |
| experiment_metrics | Měření po jedinečných verzích obsahu, s volitelným kontextem. |
| experiment_markers | Výskyt značky na konkrétním řádku jedinečného dokumentu. |

Spojuj přes blob. Při sčítání metrik se vyhni násobení shodnými verzemi na více cestách. Pro výpis značek začni třeba tímto omezeným dotazem.

~~~sql
SELECT m.marker,m.line,m.blob,s.publisher,s.at_unix
FROM experiment_markers AS m JOIN experiment_sources AS s USING(blob)
WHERE m.marker='DECIDED' AND s.category='architecture'
ORDER BY s.at_unix DESC,s.publisher,m.blob,m.line
LIMIT 5
~~~

`experiments4.measure(repo)` provede stejný výpočet v paměti a vrátí pouze počty. Rozpočet pro reporty je 2 MiB na blob a 96 MiB celkem, nejvýše 120 000 měření. Ostatní soukromé dokumenty se procházejí po dávkách s limitem 32 MiB na jednotlivý blob. Při překročení limitu se zachová původní Git objekt a započítá se mezera v analýze. Počet kandidátů, načtených souborů, odmítnutých záznamů a dosažení limitu vyhodnocuj zvlášť. Nejde o počet nezávislých experimentů. Objem examined_bytes měří zpracovaný nekomprimovaný obsah, ne síťový přenos.

## Kontrolní průchod 13. 12. 2026

[První měření](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49173758921) omezil společný rozpočet. Načetlo se 1 572 z 8 743 verzí dokumentů. [Po úpravě dávkování](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49174421221) se načetlo 8 743 z 8 743 a 647 z 647 kandidátních reportů. Překryvy dokumentů a reportů se nesčítají. Parser pročetl 943 252 837 B za 74,691 s včetně identifikace kandidátů.

- Z 223 verzí reportů vzešlo 8 318 měření. Dalších 424 kandidátů neposkytlo rozpoznané měření. Šest záznamů bylo neplatných. Všechny výsledné řádky prošly kontrolou slovníku Project Memory.
- Výslovnou operaci mělo 2 497 záznamů a týden 201 záznamů. Zpřísněná podmínka pro společný kontext operace, hráčů, týdne, konfigurace, platformy a měřené revize nemá jedinou doloženou skupinu. Z tohoto měření nelze vyvozovat rychlostní srovnání.
- Z 41 110 výskytů značek bylo 1 385 DECIDED, 4 763 OPEN, 960 PROVISIONAL, 130 DEFERRED, 139 TARGET a 77 LATER. Gen II se vyskytla na 247 řádcích, regrese na 12 717. Značka se počítá na řádku verze dokumentu. Nové verze mohou opakovat starší formulace.
- Vznikl dočasný odvozený index. Ve veřejné větvi statistics zůstává dříve zveřejněný snímek do příštího ověřeného přepočtu.
