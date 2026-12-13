# Architektura a hranice důvěry

## Veřejná část

Jedna větev buuk nese kód, druhá větev history pouze strojově vytvořené snímky. Plánovač běží po šesti hodinách, v 00:17, 06:17, 12:17 a 18:17 UTC. Uplatní se až po integraci workflow do výchozí větve. Workflow je uzamčeno na jméno archivačního repozitáře a výchozí větev. Na zdroj se posílají pouze čtecí dotazy a anonymní Git požadavky. Zdrojová větev se nikdy necheckoutuje a žádný její program se nespouští.

1. Před čtením ověřit číselné ID a veřejnou viditelnost. Nepřejímat libovolné adresy z odpovědi. Po sběru znovu ověřit identitu.
2. Ze zveřejnitelných typů sestavit TSV, souhrny JSON a HTML. Projekce PR vyžaduje shodu identit v seznamech Issues a PR. Pro časy PR má přednost jeho vlastní záznam. Pokud v seznamu chybí výsledné SHA, použije se čtecí dotaz GraphQL na sloučené PR s kontrolou čísla a okamžiku sloučení. Nedostupné pole je pomlčka. Při změnách během inventury artefaktů zůstanou dostupné ověřené položky a příznak neúplnosti.
3. Na dočasném izolovaném disku shromáždit Git reference a objekty. Po úspěšné obnově exportovat pouze topologii. Zprávy, autorství, názvy cest a původní objekty se na veřejný výstup nekopírují. Po doběhu se pracovní adresář ruší.
4. Uzavřít přesný seznam souborů pomocí SHA-256. Nový commit smí navazovat na předchozí vrchol history. Chyba ukončí běh před posunem větve. Žádné force push, žádné GitHub Actions artefakty nebo soukromé klíče.
5. Běhy Actions jsou samostatný průběžný index. Načítá ověřenou předchozí verzi, nejnovější tři stránky a blok od nejstarších dostupných běhů podle kurzoru. Nejvýše 48 stran na průchod. Při posunu seznamu se části překrývají, neviděná ID zůstávají uložená. Počet chybějících ID je dolní mez. Úplná data jobů a logů do indexu nepatří.
6. Ověřit změny proti předchozím snímkům přes Git. U každého pozorování platí časové okno v census.json a metrics.json. Součet počtů mezi okny neměří unikátní položky.

## Soukromá část po budoucí aktivaci

Lokální proces má zámek pro celou operaci. V nativním Windows se kontroluje NTFS, aktivní BitLocker, oprávnění a zakázané odkazy. Instalační snímek je oddělený od pracovního repozitáře. Token zůstává chráněný přes DPAPI. Ze spuštěného Pythonu se ihned odstraní z prostředí. Git používá vlastní omezené prostředí. V pravidelném provozu jsou povoleny pouze oficiální API, ověřený jednorázový redirect ke stažení a Git čtení pevného zdroje.

| Vrstva | Primární uložený obsah | Obnova a mezery |
| --- | --- | --- |
| git | Neměnné mapy refů a úplný první bundle, poté inkrementy. Staré špičky mají vlastní reference. | Ověření řetězce, git bundle verify, rekonstrukce čistého bare repozitáře, kontrola mapy a git fsck --full --strict. Závislé balíky se nesmějí samostatně promazat. |
| metadata/objects | Přesné bajty úspěšných odpovědí pod SHA-256, komprese gzip. | Hash je z nekomprimované podoby. Neuchovávat autentizační hlavičky, výpisy chyb ani přesměrování. |
| metadata/journal | Číslované záznamy JSONL.GZ s předchozím hashem, časem, stavem, etagem, identitou stránky, odkazem na původní bajty a kurzorem. | Trvalý zápis před SQL transakcí. Při restartu se přehrají nepotvrzené záznamy. Neúspěšná stránka nepostoupí. |
| metadata/index.sqlite | Odvozené tabulky verzí, identit, pozorování, fronty, mezer a FTS5. | Samostatný přepočet do dočasného souboru, porovnání obsahu a kontroly SQLite. Přestavba může zopakovat některé síťové kontroly. |
| rescue | Binární objekty v karanténě podle SHA-256 a samostatný řetězený deník úloh. | Kontrola deklarovaného hashe, pokud existuje, délky, jinak obálky ZIP. Evidence deduplikace, neúspěchů, osiřelých objektů a odložených přenosů. Žádné rozbalování. |
| dashboard.html, latest.json | Poslední souhrn, kapacity, stav a dostupná historie. | Odvozené výstupy. Soukromý přehled zůstává na zabezpečeném disku. |

## Strategie synchronizace

Nejdřív se načtou nejnovější stránky proměnlivých zdrojů. Poté dostane přednost záchrana originálů podle známého data expirace a starších pokusů o běh. Zbytek požadavků střídá základní seznamy a detailní frontu. Detailní zdroje vycházejí z číselných ID nebo ověřených SHA. Nedostupnost při časovém limitu zastaví další požadavky. Při dalším spuštění se pokračuje podle uložených kurzorů. Překryvy zachovávají pozorování, shodná těla a verze využívají stávající kopii.

Častá změna stránek, neaktuální index, skryté reference a už odstraněná data mohou vytvářet mezery. Po změně Git referencí během přenosu je nutný soulad nové mapy a získaných objektů. Při kolizi názvů na NTFS zachytávání Git bezpečně skončí. Přímé rozdíly řádků se dopočítávají z Git objektů na vyžádání. U merge je nutné určit rodiče, u binárních souborů uchovat objekt. Vyhledávání FTS5 pokrývá vybraná pole metadat včetně patchů, nikoli všechny bajty blobů.

## Při poruše

Chyby a limity se nesmějí zaměnit s nulovým výsledkem. Řetězce a hashe zachytí poškození při zachování důvěryhodné kotvy. Nezaručují ochranu proti někomu, kdo současně ovládá všechny kopie. Hodnotu posledního ověřeného manifestu uchovávat ještě na odděleném médiu. Při neshodě izolovat kopii a obnovovat do prázdného cíle. Z předchozích nezměněných dat se nesmí automaticky nic mazat.
