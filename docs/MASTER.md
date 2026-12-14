# Squash Engine Archive 1.0

## Poslání

Archiv má umožnit ověřit, co vývojáři kdy změnili, jaké byly výsledky a o které původní záznamy se vysvětlení opírá. Zahrnuje dokončené změny, rozpracované pokusy i odmítnuté varianty. Stav návrhu, implementace a přijetí změny musí jít rozlišit.

Zdroj je veřejný repozitář Jasmetk0/squash-tour-beta s ID 1195215286 a výchozí větví buuk. Platí absolutní zákaz zápisů, aktivace workflow, komentování nebo změn nastavení zdroje. Pro rozšíření oprávnění je nutné nové rozhodnutí vlastníka. Veškerý vývoj, měření a automatizace jsou v Jasmetk0/squash-engine-archive, ID 1495423287. Merge do buuk schvaluje vlastník.

## Co se uchovává

- Veřejná větev history obsahuje ověřené číselné údaje, SHA veřejných commitů, časové osy, odvozené indexy, kontrolní součty a přenositelný dashboard. Z každého přepisu oddělené větve vzniká nový Git commit bez nuceného posunu. Hash názvu větve je pseudonym, nikoli záruka anonymity.
- Soukromá kopie po aktivaci obsahuje Git objekty, názvy referencí, originální HTTP těla úspěšných odpovědí, stavy záznamů a neprůhledné binární soubory. Úložiště smí být pouze na šifrovaném disku s omezeným přístupem. Lokální záloha neodchází na GitHub. Veřejný export se nikdy neodvozuje ze soukromých dat.
- Jeden zdrojový objekt může mít více pozorování i verzí. Čas události a čas prvního pozorování jsou odlišné. Změna A → B → A zachová tři pozorování, dvě různé verze a jejich pořadí. Chybějící položka na stránce se nevykládá jako smazání.
- Rozhodnutí v dokumentech mají původní označení DECIDED, PROVISIONAL, TARGET, OPEN, DEFERRED a LATER. Hodnocení práce vyžaduje samostatný důkaz v kódu či testu. Neúspěšný běh, chybějící výsledek a nedostupný log jsou různé skutečnosti.

## Přijetí změn

Každá nová kategorie dostane definici identity a verze, způsob stránkování a obnovy, retenční riziko a test. Nový veřejný sloupec vyžaduje kontrolu bezpečnosti a explicitně povolený typ. Uživatelský text, názvy souborů ze zdroje, e-maily, profily, surové logy, konfigurace přístupů, dočasné adresy a tajemství do veřejné projekce nepatří. Archivace neposkytuje souhlas k dalšímu šíření obsahu ani herních dat.

Publikovat lze po kontrole testů a integrity. Při zásahu do citlivých údajů se pozastaví dotčená publikace, ověří oprávnění a zasažené kopie, posoudí odstranění včetně záloh a založí neveřejný záznam o nápravě. Opravené záznamy se nesmějí po obnově automaticky znovu zveřejnit. Historická věrnost neospravedlňuje zveřejnění tajemství.

## Provozní pravidla

Žádná AI v pravidelném provozu, žádný placený runner, LFS přenos, placený cloud ani zvyšování rozpočtu. Standardní veřejné GitHub Actions jen v archivu. Žádné self-hosted runnery připojené k soukromé kopii. Nespouštět cizí workflow, kód ze zdroje ani obsah artefaktů. Při chybě zastavit nebezpečnou část, zachovat dosavadní snímky a uvést mezeru. Úplnost se hodnotí per kategorie a časové okno. První snímek neprokazuje existenci všech starších dat.

Viz [architektura](ARCHITECTURE.md), [pokrytí](COVERAGE.md), [plán](ROADMAP.md), [provoz](OPERATIONS.md) a [ověření zdrojů](RESEARCH.md).

## Druhá etapa · pokrytí historie

Vedle hlavní větve history udržujeme samostatné veřejné řady statistics, conversations a events. Význam metrik, vazby na předchozí verze, omezení původních čítačů a obnovu shrnují [pravidla druhé etapy](ARCHIVE_PHASE_2.md). Plánované zápisy jsou omezené na veřejný archiv a schválenou výchozí větev kódu. Změny na zdroji nesmějí být podmínkou provozu.

Dva odlišné výsledky dotazů ze dvou okamžiků uchovej jako dvě pozorování. Úbytek komentářů neoznačuj automaticky jako prokázané smazání. U každého nového zdroje dokládej počet skutečně identifikovaných záznamů, doložitelnou horní nebo dolní mez, prokazatelné výpadky a rozsah dostupných původních dat.

## Třetí etapa · originály a obnova

[Pravidla obnovy](PRESERVATION.md) rozlišují záznam v indexu, dočasně ověřené bajty, soukromou trvalou kopii a obnovu z nezávislé zálohy. Změny referencí neodstraňují dřívější balíky. Rozhodnutí o zapnutí systému na Windows zůstává vlastníkovi. Veřejné běhy nikdy nepřistupují k soukromému úložišti.

## Čtvrtá etapa · paměť projektu

- První trvalá Git kopie má přednost. [Jednorázový postup ve Windows](../windows/GIT_ONLY.md) vyžaduje místní rozhodnutí vlastníka. Může přijít nezávisle na instalaci synchronizace. Balíky potřebují své předchůdce, manifesty a odděleně uložený poslední otisk.
- Pátá veřejná větev attempts doplňuje předchozí pokusy ke známým běhům v history. Datový klíč je dvojice identifikátoru běhu a čísla pokusu. Ztracený přístup k logu, explicitní expirace, nepotvrzená mezera a smazání zůstávají různé stavy.
- [Project Memory](MEMORY_API.md) čte veřejné indexy bez placených služeb. [Kód](GIT_INDEX.md), originální texty, místní názvy cest a úplné důkazy zůstávají v soukromé zóně. [Kontext měření](EXPERIMENTS4.md) se nevytváří z odhadu.
- [Výsledky zkoušek a hranice tvrzení](COVERAGE.md) popisují konkrétní časy pozorování. Soukromá aktivace, zapnutí externího cíle i sloučení změn zůstávají rozhodnutím vlastníka.
