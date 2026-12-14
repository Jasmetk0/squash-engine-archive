# Soukromá metadata a navazování po výpadku

Tato část se používá až po schválené aktivaci soukromého archivu. Přístup zůstává omezený na čtení. Živý sběr uvedených rozšíření na zařízení vlastníka dosud není ověřený. Veřejný index o dostupnosti jejich původních odpovědí nic nedokazuje.

## Rozšířené kategorie

| Kategorie | Identita a vazba | Stránkování a omezení |
| --- | --- | --- |
| [Jazyky a témata](https://docs.github.com/en/rest/repos/repos) a [komunitní profil](https://docs.github.com/en/rest/metrics/community) | Jedno URI pro každou kategorii. Změna obsahu vytvoří verzi. | Jednotlivé odpovědi. Starší stav před první archivací z nich nelze určit. |
| [Stav nasazení](https://docs.github.com/en/rest/deployments/statuses) | ID nasazení a ID události. | Všechny odkazované stránky. Obsah může být omezen oprávněními. |
| [Reakce na vydání](https://docs.github.com/en/rest/reactions/reactions) | Cesta k vydání a ID reakce. | Stránkovaný seznam, bez přenosu příloh. |
| [Komentáře konkrétní recenze](https://docs.github.com/en/rest/pulls/reviews) | Číslo PR a ID recenze tvoří cestu. ID komentáře se shoduje s ostatními výpisy. | Samostatná kontrola nad dříve pozorovanými recenzemi. Stejná verze se nepřidává podruhé. |
| [Schválení běhu](https://docs.github.com/en/rest/actions/workflow-runs) | Cesta běhu a ID záznamu nebo otisk vráceného objektu. | Jedna odpověď na běh. Jde o schválení související s během, oddělené od review PR. |

U prázdné úspěšné odpovědi se uchová i samotné tělo. Kód 403 nebo 404 zůstává evidovanou mezerou. Oprávnění se automaticky nezvyšují. Skutečné podíly čekají na dokončení živého průchodu. Není zajištěna obnova odstraněných záznamů, skrytých verzí ani historie před prvním čtením.

## Jak číst kontrolu stránek

U výpisů běhů, artefaktů, jobů, sad kontrol a jednotlivých kontrol se sleduje vrácený údaj total_count, pokud ho odpověď obsahuje. Každá fronta a cesta má samostatný kurzor. Po přerušení se obnoví předchozí počet i množina již přečtených identit z deníku. Pole v oddílu `pagination` jsou počty průchodů podle posledního stavu každé sledované cesty a fronty.

- `tracked` počítá sledované průchody a `finished` ty, u nichž došly odkazy na další stránku.
- `total_changed` zachycuje změnu hlášeného počtu i v rozpracované sadě.
- `drift` zachycuje ukončené průchody s pohybem hlášeného počtu, duplicitami nebo chybějícími či nadpočetnými ID. Ve frontě work se další průchod naplánuje nejdříve za deset minut, skutečná doba závisí na spuštění a rozpočtu. Fronta záchrany po skončení začíná znovu od první stránky. Starší ID zůstávají zachovaná.

Ani shoda počtu a absence duplicit nevylučují současnou výměnu dvou položek. U ostatních kategorií zůstává důkazem průchodu posloupnost odpovědí, kurzory a mezery. Požadavky s chybou nebo výpadkem sítě nepotvrdí další stránku.

## Rozpočet a kontrola

Často čtené stránky ponechávají poslední volný požadavek další práci. Řazení detailů postupuje i při opakovaném spuštění. Limit jednoho požadavku v celé synchronizaci stačí jen na kontrolu identity. Při větším rozpočtu lze z téže první stránky naplnit různé fronty bez dalšího přenosu. Záznam `cached` reprodukuje již známou odpověď v témže cyklu bez nového síťového pozorování.

Při podmíněném čtení se respektuje ETag a odkaz na další stránku. Úplná poslední stránka se stovkou položek se ověří i bez podmínky, aby odpověď 304 bez odkazů neskryla novou stránku. Při obnově binárních dat se rozsah bajtů posílá pouze na povolený cíl přesměrování bez autorizační hlavičky GitHubu. Ověření vráceného rozsahu a otisku zůstává na příjemci.

Testy v `tests/test_metadata4.py` nepoužívají síť. Ověřují výpadky, posun stránek, změny počtů, souběh front, přehrání deníku, bezpečnou hlavičku rozsahu a odmítnutí neplatných dat ještě před zveřejněním lokálního záznamu.
