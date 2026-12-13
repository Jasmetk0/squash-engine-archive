# Matice pokrytí historie

Měření z 13. prosince 2026 jsou výchozí kontrolní body. Aktuální hodnoty jsou ve [snímcích](https://github.com/Jasmetk0/squash-engine-archive/tree/history). U konkrétního commitu čti vždy společně metrics.json, census.json a SHA256SUMS. Lokální archiv na počítači vlastníka není aktivován. Ve sloupci originálů je proto nula, i pokud se při testu podařilo obsah obnovit.

## Druhý veřejný snímek a ověření návaznosti

[Snímek 3330884](https://github.com/Jasmetk0/squash-engine-archive/tree/3330884c0f3e7c89e8f6e33f6569920f53f2cd20) přímo navazuje na první commit. [Druhý běh](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49157350365) proběhl 13. 12. 2026 od 20:06:46 do 20:10:05 UTC. Veřejný výstup má 4 382 428 B včetně kontrolního souboru. Po uložení sedělo 9 z 9 SHA-256. Klient inventury a časové osy zaznamenal 222 požadavků a 125 685 394 B odpovědí mimo přenos Git.

| Oblast | Doložený výsledek | Zbývající nejistota |
| --- | --- | --- |
| Git | 4 680 z 4 680 referencí, 2 321 větví, 20 652 commitů, 149 940 objektů při obnově, 14 557 commitů z buuk | Zaniklé reference před začátkem sběru nelze tímto počtem pokrýt. |
| PR a Issues | 2 149 z 2 149 PR, 23 Issues, žádné prázdné číslo. GraphQL dohledal 1 795 z 1 795 SHA sloučení v 18 dotazech. | V grafu nechyběl žádný rodič, head PR ani dohledané sloučení. Rozdíl tří komentářů mezi součty trvá. |
| Stavové řádky Actions | 9 231 z 36 431, tedy 25,34 %. Zůstalo všech 4 731 předešlých ID, přibylo 4 500. U deseti řádků se změnila verze, devět změnilo stav. | Nejméně 27 200 chybějících ID. Další historická stránka 275. Po přidání nových běhů se může posunout. |
| Artefakty | 8 859 ověřených aktivních identit o objemu 128 426 398 593 B. Počet hlášený API v průběhu čtení kolísal od 8 859 do 8 860. | Průchod je označen jako částečný. Úplné pokrytí všech současně dostupných položek nelze prokázat. |
| Expirace | Do 24 hodin 155 souborů / 3 941 222 627 B, do 7 dní 1 957 / 104 153 140 199 B. Prvních 15 souborů vyprší 13. prosince mezi 23:04 a 23:41 SEČ v [jednom běhu](https://github.com/Jasmetk0/squash-tour-beta/actions/runs/46313646732). | Trvale archivované originály na počítači vlastníka stále 0 B. Při čtyřech bězích denně by jen sedmidenní objem vyžadoval průměrně 3,46 GiB na běh, bez režie, logů a nových přírůstků. |
| Další zdroje | Wiki a projekty povoleny, Discussions a Pages vypnuty, veřejných forků 0 | Existenci a rozsah obsahu wiki a projektů je třeba ověřit odděleně. |

[Nezávislé přehrání](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49157817957) ověřilo uloženou druhou projekci v archivu. Na Linuxu i Windows prošlo 94 testů včetně kopie, obnovy do nového adresáře a detekce poškozeného manifestu. Test ve Windows použil dočasný adresář místo skutečného cíle s BitLockerem. Stav uživatelova zařízení zůstává neověřený.

## První veřejný snímek

[Snímek d4f26db](https://github.com/Jasmetk0/squash-engine-archive/tree/d4f26db92863b5d5ddf42db4d9e2d41a0d337c73) vznikl 13. 12. 2026 od 20:01:21 do 20:05:42 UTC. [Běh v archivu](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49156622993) provedl 203 čtení v klientovi inventury a časové osy, přijal 124 220 205 B odpovědí mimo přenos Git a uložil 3 740 933 B ve veřejných souborech. Po zveřejnění bylo nezávisle načteno a ověřeno 9 z 9 souborů podle SHA-256.

| Oblast | Doložený výsledek | Interpretace |
| --- | --- | --- |
| Graf commitů | 20 652 commitů, 2 155 merge commitů, 1 kořen | Žádný chybějící rodič. Z buuk dosažitelných 14 557 z 14 557. |
| Reference | 4 679 z 4 679 v první mapě, 2 561 různých SHA | 2 320 větví, 2 149 PR head, 210 test merge, bez tagů. Všechny SHA mapy přítomny v grafu. |
| Samostatná zkouška Git v tomto běhu | 4 680 referencí, 149 940 objektů a 58 985 062 B v dočasném balíku | Git běžel později v témže okně. Rozdíl jedné reference zachováváme ve výsledcích. |
| PR a Issues | 2 149 PR, 23 Issues, čísla 1 až 2 172 bez mezery | 1 795 sloučených, 144 uzavřených bez sloučení, 210 otevřených. U všech 1 795 chybělo ve výpisu výsledné SHA. |
| Časová razítka a diskuse | 22 rozdílů mezi údaji Issues a PR, 255 komentářů v součtech záznamů a 258 na samostatném endpointu | PR čerpá stav i data ze seznamu PR. Rychlý počet Issues přes poslední stránku nebyl k dispozici. Celou řadu ověřil samostatný průchod s kurzory. Rozdíl komentářů zůstává otevřený. |
| Actions | 4 731 z 36 431 běhů ve výřezu stavů, dalších nejméně 31 700, další stránka 320 | 48 přečtených stran. Samotná inventura o chvíli dříve hlásila 36 430 běhů a 296 workflow. |
| Živé artefakty | 8 853 z 8 853 ověřených identit a termínů, 128 408 106 072 B nabízených originálů | Nula trvale zachráněných originálů. V tomto průchodu se velikost seznamu nezměnila. |
| Hrozící expirace | Do 6 h 15 souborů / 119 799 B, do 24 h 155 / 3 941 222 627 B, do 7 dní 1 956 / 104 135 042 367 B | Časová okna se překrývají. Dvě položky překračují 1 GiB. Ani 4 GiB každých šest hodin nezaručují zachycení ve špičce. |
| Dostupná metadata | 823 komentářů k revizím, 11 štítků, žádné komentáře commitů, žádné milníky a žádná vydání | Počty v čase průchodu, bez zveřejnění textů nebo identit. |

[Samostatné ověření sběrače](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49157350351) na dočasném disku přehrálo 803 záznamů z REST a GraphQL. Uložilo dočasně 800 044 B komprimovaných dat, získalo 13 záznamů deníku včetně odvozených odpovědí a nezjistilo chybu při obnově. Dva dotázané uzly nevrátily žádné úpravy. To neověřuje úplnost úprav u jiných uzlů.

## Co dokáže aktuální kód

| Kategorie | Veřejná část | Soukromé originály trvale | Meze a způsob ověření |
| --- | --- | --- | --- |
| Git, tagy, boční větve, PR head a test merge | SHA, rodiče, čas a mapy refů | 0 B | Bare obnova ověřena na aktuálně inzerovaných objektech. Bez důkazu o referencích odstraněných před sběrem. |
| Souborové verze, historie řádků a změny architektury | Topologie bez obsahu | 0 B | Stromy a bloby v balíku. Ověřit konkrétní cesty proti rodičům. Vývoj dokumentů a balíčků vyžaduje jejich obsah. |
| PR včetně draftů a uzavření bez merge, Issues | Časy, ID, stav a počty diskusních komentářů | 0 záznamů | PR jsou výrazně odlišené od Issues. Rozdíly lifecycle obou zdrojů počítá samostatná metrika. Zamítnutí nelze odvodit jen z uzavření. |
| Komentáře, reakce, recenze, schválení, inline diskuse | Počty vybraných typů | 0 záznamů | Detailní úlohy REST se doplňují průběžně. Uzavření vláken, skryté a odstraněné verze nemají kompletní pokrytí. |
| Úpravy textů a události | Bez textů | 0 záznamů | GraphQL vrací dostupné souhrny úprav. Čas poslední úpravy není důkazem původního znění. Omezený feed Events je doplněn aktivitou a časovými osami. |
| Actions, běhy a workflow | Stavové řádky a souhrny | 0 záznamů | Průběžné stránkování od nejstarších a nejnovějších běhů. Staré položky mohou zmizet, než se dostanou na řadu. |
| Joby, kroky, logy pokusů, checks, anotace, stavy | Bez textů | 0 B | Detailní REST fronta a karanténa vyžadují první skutečný místní průchod. Chybějící pokus nebo přístup se nesmí vydávat za úspěch. |
| Artefakty a důkazy testů | ID, běh, velikost, expirace | 0 B potvrzeno v místním archivu | Expirované položky nemusí API vůbec vrátit. Skutečné stažení, ověření a druhá kopie jsou samostatné cíle. |
| Benchmarky a regrese | Stav workflow bez publikace měření | 0 B | Git dokumenty a binární přílohy je třeba propojit. Katalog normalizovaných měření dosud není vytvořený. |
| Releases, milníky, štítky | Souhrnné počty | 0 záznamů | Čtení metadat podporováno. Binární přílohy releases potřebují zvláštní přenos. |
| Nastavení a další metadata | Jen bezpečné příznaky a počty | 0 záznamů | Repozitář, forks, rulesets, deployments, environments a čtení retence podle oprávnění. Auditní protokoly ani tajemství nejsou součástí veřejného archivu. |
| Wiki, Projects, Discussions, LFS, submoduly | Neověřený rozsah | 0 B | Příznak povolené funkce neprokazuje existenci obsahu. Nutné oddělené adaptéry a kontrola datového přenosu. |

## Kontrolní vzorek a riziko ztráty

Při prvním auditu v 19:43 UTC hlásil zdroj 14 557 commitů na buuk, 2 317 větví, 2 148 PR, 36 389 běhů a 8 775 artefaktů. Seznam artefaktů se při procházení změnil. Při dalším průchodu v 19:47 UTC bylo ověřeno 8 800 různých aktivních položek o velikosti 127 496 468 613 B. První expirace byla 13. 12. ve 22:04:10 UTC. Mezi průchody nelze předpokládat stejné jmenovatele.

[Samostatný test obnovy](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49155254055) zpracoval 4 675 referencí, 20 645 commitů a 149 854 objektů. Obnovil 59 012 790 B v jednom Git balíku na dočasném disku. Do větve history nepatří žádný bundle.

Ve vzorku osmi běhů bylo na prvních stránkách posledních pokusů 42 jobů, 325 kroků a pět artefaktů. V dostupných souborech workflow byly nalezeny lhůty 2, 7, 14 a 30 dnů. Ty neurčují globální nastavení retence. Čísla se aktualizují novým snímkem, výchozí měření se nepřepisují.
