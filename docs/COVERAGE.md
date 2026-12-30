# Matice pokrytí historie

Novější [audit pěti větví k 30. 12. 2026](AUDIT8.md) odděluje stáří grafu od aktualizace běhů. [Přejímka Project Memory](ACCEPTANCE8.md) používá explicitní časové řezy.

Měření z 13. prosince 2026 jsou výchozí kontrolní body. Aktuální hodnoty jsou ve [snímcích](https://github.com/Jasmetk0/squash-engine-archive/tree/history). U konkrétního commitu čti vždy společně metrics.json, census.json a SHA256SUMS. Lokální archiv na počítači vlastníka není aktivován. Ve sloupci originálů je proto nula, i pokud se při testu podařilo obsah obnovit.

## Etapa 4 · časové řezy 13. prosince 2026

**Soukromá část zatím nemá schválený cíl.** U všech kategorií je potvrzeno 0 B trvale uložených originálů a 0 nezávislých fyzických záloh. Nové větve obsahují typované záznamy. Indexy zahrnují jiné okamžiky než vzorky API. Objem je součet logických velikostí souborů jednoho snímku z každé větve, bez starších verzí a fyzické komprese Git.

| Oblast | Nové měření | Omezení |
| --- | --- | --- |
| [history](https://github.com/Jasmetk0/squash-engine-archive/tree/9df7b9448f8dbb9d2c419f453b154fb0c266b276) | 36 671 ID oproti 36 481. Pět stránek s překryvem poskytlo 400 různých pozorování, 190 nových ID a 17 změn stavů. Čtyři navazující snímky 4 731 → 9 231 → 36 481 → 36 671. | Přírůstkové čtení. 36 271 starších ID tentokrát nepřečteno. [Přehrání řetězce](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49173617186) potvrdilo integritu a zachování všech starších ID. |
| [attempts](https://github.com/Jasmetk0/squash-engine-archive/tree/c93837e663d42583b6ed48844f201ca9d5e8252b) | U 67 opakovaných běhů bylo samostatně přečteno 71/71 dřívějších pokusů. 40 skončilo chybou a 31 zrušením. Dohromady 36 742 dvojic se snímkem history. U 23 běhů po chybě následoval konečný úspěch. | První zachycení ve 22:46:56 UTC. Poslední pokusy jsou ze seznamu běhů, starší ze samostatných detailů. Objem 906 738 B po normalizaci odpovědí. Žádná původní těla nejsou v těchto větvích. |
| [Sběr kategorií](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49173617186) | Ve 22:38 UTC hlášeno 36 673 běhů, 323 workflow, 334 položek cache. Ve čtyřech pokusech vzorku 20 jobů a 56 kroků. Na zdrojovém buuk 4 kontroly, 5 sad kontrol, 0 samostatných stavů a 0 hlášených anotací. | Stav buuk není historický součet kontrol. Dostupnost logů a jobů pro každý starší pokus nebyla ověřena. Opakování zdrojových workflow je zakázané. |
| Artefakty | 9 141 jedinečných z 9 145 hlášených, dohromady 136 802 687 128 B. Do 24 hodin 152 položek s 4 179 730 391 B, do týdne 2 092 s 111 989 003 099 B. Dvě položky nad 1 GiB. | Neúplný pohyblivý výběr. Nelze potvrdit ztrátu čtyř ID. Kód 4 inventury signalizuje změny při stránkování. Zmíněné lhůty se vztahují k 22:38:01 UTC. |
| PR, Issues a diskuse | Zjištěno 2 158 PR, 210 otevřených, 1 948 uzavřených, 1 804 sloučených podle vyhledávání. Issues podle vyhledávání 23. REST vrátil počty 258 běžných, 763 inline a 0 commitových komentářů. 5 605 událostí Issues, 11 štítků. | Kombinovaný počet Issues a PR nebyl průkazný. Starší uložené conversations evidují 2 153 PR a 784 inline komentářů. Změny mezi zdroji nejsou důkazem smazání. U pěti nedávných PR GraphQL uvedlo 8 reviews, 6 položek editací, žádnou reakci ani vlákno. |
| Repozitář | 0 dostupných releases, milníků, forků a nasazení, 1 prostředí a 1 ruleset. GraphQL vrátil 0 přístupných Projects V2 a Discussions. Wiki je povolená, anonymní čtení jejích Git referencí selhalo. | Z obsahu wiki ani nepřístupných projektů nelze odvodit neexistenci. Nebyla rozšiřována oprávnění. Přístupný seznam událostí má 300 položek, je časově omezený. |
| [Git a kód](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49173758921) | 4 729 referencí, 2 368 PR referencí, 0 tagů. Ze známých 21 084 SHA získáno všech 21 084, 397 dodatečně. Zpracováno 21 131 commitů a 128 985 změn souborů. 11 358 verzí Python souborů, 22 nezpracovaných, 318 028 záznamů definic. | Dočasný pracovní Git 65 488 311 B. Index 183 173 120 B, první výpočet 161,373 s, opakování bez nových commitů 0,526 s. Definice počítají verze. Nešlo o trvalou zálohu. |
| Vedlejší objekty | Nenalezen gitlink, změna .gitmodules ani standardní ukazatel LFS v 5 828 blobech do 1 024 B. 323 cest workflow s 1 285 změnami, 3 rozpoznané cesty závislostí s 33 změnami. | Příznaky jsou omezené dostupným grafem a vzory. Bez externího přenosu dat LFS a submodulů. |
| [Dokumentace a měření](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49174421221) | Pozdější průchod zahrnul 21 132 commitů, 8 743 verzí dokumentů, 647 kandidátních reportů a 8 318 měření ze 223 reportů. | Rozšířený výpočet je dočasný. Ve statistics zůstává dříve publikovaných 4 396 měření. [Metoda](EXPERIMENTS4.md) rozlišuje zmínku od rozhodnutí a srovnatelného experimentu. |

### Objemy a automatizace

Pět snímků má 7 817 426 B history, 11 185 B attempts, 1 016 173 B statistics, 402 235 B conversations a 4 799 777 B events. Celkem **14 046 796 B**. U páté větve se dřívější pokusy doplňují denním plánem evidence teprve po integraci. Čtení historie a inventura nevyžadují model. Prokázaný ruční běh kontrol ani časovač v souboru nejsou důkazem pravidelného publikování.

[Soukromá Git kopie](../windows/GIT_ONLY.md) · [Přenosy a ruční záchrana v #5](https://github.com/Jasmetk0/squash-engine-archive/pull/5) · [Project Memory](MEMORY_API.md)

## Etapa 3 · obnova 13. prosince 2026

| Oblast | Důkaz o dočasném získání | Trvale uložené originály a nezávislé zálohy |
| --- | --- | --- |
| [První zkouška Git](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49171363154) | 4 722 referencí, 21 106 commitů, 152 487 objektů, 59 594 266 B v balíku. Přímý přenos 382 dodatečných commitů jednou žádostí. | 0 potvrzených B, žádný trvalý disk. |
| [Úplná zkouška s kopií a obnovou](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49171886381) | 4 723 referencí, 21 123 commitů, 94 133 stromů, 37 292 blobů. Celkem 152 548 objektů, balík 59 935 639 B. Po odstranění pracovního originálu souhlasí záložní manifest. | 0 potvrzených B. Druhá pracovní složka na jednom dočasném stroji nepředstavuje nezávislé úložiště. |
| Srovnání obnovy | Obnoveno 20 652/20 652 původních SHA, 382/382 dříve chybějících a 50/50 pozdějších. Celkem 21 084/21 084, včetně 397 dodatečně získaných nad rámec aktuálně staženého grafu. Zbytek grafu tvoří 39 dalších commitů. | Žádná známá mezera v této konkrétní množině. Rozsah dříve nedokumentovaných a nedostupných revizí je neznámý. |
| Soubory a integrita | Úplný Git fsck po obnově. Z 432 cílených revizí přečteno 421 různých kořenových stromů a po jednom souboru z každé revize, ve vzorku tři různé bloby. | Nepotvrzuje obsah LFS, externích submodulů ani samostatných příloh. |
| Původní metadata, logy a artefakty | Rozšířené odvození pokusů, kroků a vazeb, obnovení fronty a adaptivní rozpočet ověřují syntetické testy. Dosavadní číselné indexy se nemění. | Počet potvrzených trvale uložených originálů 0, záloh 0. Dostupnost každého logu a redigovaných úprav není doložená. |

Obě zkoušky proběhly v různých časech, jejich počty se nesčítají. [Metoda a lokální dotazy](PRESERVATION.md) · [Původní odpovědi](ORIGINS3.md) · [Windows](../windows/PHASE3.md)

## Etapa 2 · ověřené průchody 13. prosince 2026

Rozlišujeme indexované identity, obnovené dočasné kopie a trvale uchované originály. Veřejné větve obsahují bezpečně omezené projekce. Na počítači vlastníka nebylo nic aktivováno, počet potvrzených soukromých originálů je 0 a objem 0 B. Konkrétní časy jsou v UTC. U každé položky platí její vlastní snímek.

| Oblast | Doložený výsledek | Co chybí nebo jak číst výsledek |
| --- | --- | --- |
| [Actions](https://github.com/Jasmetk0/squash-engine-archive/tree/49c0954d7801f53fa2b9f410601c28a0d39c3c23) | K 21:06:01 evidováno 36 481 různých ID, API při posledním čtení hlásilo 36 481. Zachováno 9 231 starších ID, přibylo 27 250. | Počet během průchodu vzrostl z 36 439. Shoda k času měření nezahrnuje dříve odstraněné běhy ani pozdější přírůstky. 30 záznamů změnilo verzi, u 10 se změnil stav. |
| Výsledky posledního pozorovaného pokusu | 20 087 úspěšných, 1 823 s chybou, 5 808 zrušených, 8 746 přeskočených, 11 běžících a 6 ve frontě | Samostatná historie všech jednotlivých pokusů, jobů, kroků, logů a binárních artefaktů není součástí tohoto indexu. |
| [Denní historie](https://github.com/Jasmetk0/squash-engine-archive/tree/7d25bea5fb3480d17a6221bc762a29066fbd54a4) | 260 dní bez mezery od 29. 3. do 13. 12., 168 dní s commity. 20 702 commitů napříč větvemi, z toho 14 585 dosažitelných z buuk. 150 512 objektů při dočasné Git obnově. | Větev buuk na e8fb488, poslední den je otevřený. Commity počítáme podle data committera, nikoli podle data merge. |
| Změny souborů a řádků | 87 000 výskytů cest, 68 binárních. V souborech kódu +1 461 576 / −540 950 řádků, na buuk +1 197 309 / −513 406. | Z objemu změn je vynecháno 2 163 merge commitů. Všechen text včetně dat a dokumentace představuje +19 865 737 / −9 397 473. Podrobnosti viz metodika. |
| [Konverzace](https://github.com/Jasmetk0/squash-engine-archive/tree/6fb004e98c30e91f8ae0aedd8077d179c24b97c0) | 2 153 PR a 23 Issues. Všech 2 176 čísel a stavů souhlasí s časovou osou. 1 804 sloučených PR, 144 uzavřených bez sloučení, 205 otevřených. | Bez zveřejnění textů, jmen nebo přihlašovacích údajů. Na nových a změněných kořenech se znovu načetl celý podstrom. |
| Diskuse a schválení | 258 komentářů, 463 recenzí včetně 229 schválení a 234 vyjádření. 784 vláken, 44 vyřešených a 740 nevyřešených. 784 komentářů u řádků. | [Předchozí snímek](https://github.com/Jasmetk0/squash-engine-archive/tree/5c3bbc2b6220dd4161b1981223e035db66cb6cff) zachoval 828 vláken a 828 komentářů. U PR 2169 se dostupnost změnila ze 76 na 32 vláken. Samostatné čtení potvrdilo 32. Příčina není prokázána. |
| Historie úprav | 3 172 viditelných záznamů historie úprav. Součet počtů na sledovaných uzlech souhlasí s počtem řádků. | Záznam změny nemusí umožnit obnovu textu. Může zahrnovat vznik obsahu. Redigované, skryté a dříve odstraněné verze nelze považovat za uložené. |
| [Benchmarky](https://github.com/Jasmetk0/squash-engine-archive/blob/7d25bea5fb3480d17a6221bc762a29066fbd54a4/benchmarks.tsv) | Prověřeno 643 ze 643 rozpoznaných kandidátních blobů, 16 460 911 B. 4 396 měření má jednoznačnou vazbu na 87 verzí reportů včetně 14 Markdown tabulek či dokumentů. | 556 kandidátů bez průkazně přečtené hodnoty, 6 nevalidních záznamů. U 2 072 měření neznáme přesnou operaci. Nejde o počet samostatných experimentů. |
| Vývoj oblastí | Dokumentace v 7 416 commitech, architektonické dokumenty ve 130, data ve 3 268, testy v 7 326, workflow v 1 014 a benchmarkové podklady v 503. | Skupiny podle cest se překrývají. Zde se počítá změna proti prvnímu rodiči včetně merge. Tyto počty nedokládají schválení rozhodnutí. |
| [Události po opravě](https://github.com/Jasmetk0/squash-engine-archive/tree/6d80b7e564a3ec39d8099e13de5ba91c0ebec382) | 22 573 záznamů aktivity, z toho 18 425 pushů, 23 force pushů, 2 353 založení a jedno odstranění větve, 1 771 sloučení. Samostatně 5 601 událostí Issues a PR a 161 událostí z krátkodobého feedu. | Celkem 28 335 různých dvojic zdroj a ID, bez chyby nebo nevyčerpaného kurzoru ve třech rozhraních. Mohou popisovat stejné dění. Počet merge v aktivitě není totožný s počtem sloučených PR. První průchod aktivitu odmítl kvůli poli timestamp místo pushed_at, opravný průchod ji přečetl ze všech 226 stránek. |
| Záchrana před expirací | Přímým čtením 43 známých běhů před 21:00 UTC bylo potvrzeno všech 156 určených položek se SHA-256 a celkem 3 983 009 797 B v okně následujících 24 hodin. | První dávka 18 souborů / 474 512 B má [návod a offline kontrolu](../windows/URGENT.md). Originály zůstávají nepotvrzené. |

**Rozpor z první etapy je lokalizovaný.** Součet čítačů komentářů v seznamu Issues byl 255. GraphQL a samostatný REST seznam uvádějí 258. U PR 1656, 1659 a 1665 byl čítač nulový, přesto přímé čtení každého z nich vrátilo jeden komentář s odpovídajícím ID i časem. Archiv zachovává obě pozorování.

### Důkazy a spotřeba

- [Úplný průchod Actions](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49162508102) přečetl 368 stránek, provedl 370 požadavků a přijal 467 915 972 B. Snímek ve větvi history má 7 793 806 B.
- [Denní statistiky a benchmarky](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49164651296) zaznamenaly 69 požadavků a 57 621 654 B mimo Git. Výstup ve větvi statistics má 1 016 173 B.
- [Doplnění dlouhých vláken](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49164033070) obnovilo 34 podstromů z prvního částečného sběru. [Kontrola populace](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49164454688) poté přečetla všechny kořeny a znovu získala šest podstromů. Snímek ve větvi conversations má 402 235 B.
- [Opravený sběr událostí](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49165242966) provedl 288 čtení, přijal 80 303 075 B a uložil 4 799 777 B. Aktivita sahá od 29. března 11:45 UTC. Ve třech zdrojích bylo 226, 57 a 3 stran.
- **Kontrola historických referencí** zachytila 20 655 různých nenulových SHA před a po změnách větví. Proti dřívějšímu [grafu z 20:01 až 20:05 UTC](https://github.com/Jasmetk0/squash-engine-archive/tree/d4f26db92863b5d5ddf42db4d9e2d41a0d337c73) chybí 432 SHA, z toho 382 se objevilo již před začátkem tohoto snímku. Identifikátory jsou zachycené v events.tsv. Není prokázána dosažitelnost jejich objektů ani trvalá ztráta. Při místním připojení porovnat s aktuálním mirrorem a prověřit čitelnost chybějících veřejných objektů odděleně.
- U čtyř výše uvedených snímků bylo po uložení ověřeno 21 z 21 souborů podle SHA-256. Dohromady mají včetně kontrolních souborů 14 011 991 B.
- [Metodika, provoz a krátké dotazy](ARCHIVE_PHASE_2.md). Součty zahrnují soubory aktuálního snímku s kontrolními součty, nikoli fyzickou velikost sbaleného repozitáře. Starší měření níže zůstávají historickým dokladem.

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
