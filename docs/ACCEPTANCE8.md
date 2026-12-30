# Phase 8 · přejímka veřejné paměti

Kandidát ke kontrole vlastníkem, 30. 12. 2026 UTC. [Rozcestník pro agenty](../packets/README.md) · [Přesné odpovědi a lokátory](../acceptance8.py) · [Stav dat](AUDIT8.md).

## První nezávislá zkouška bez executoru

Samostatný agent bez předchozí konverzace dostal šest otázek a jen názvy šesti souborů z [fe50d4e](https://github.com/Jasmetk0/squash-engine-archive/tree/fe50d4ed51afd541c14743d2d0e35dc1accc706b/packets). Šest čtení GitHubem, 13 614 B obsahu, bez přístupu k enginu, originálům a Pythonu. Odpověděl správně na všech šest níže uvedených hlavních rozlišení a uvedl zdrojové identifikátory. Zdroje sám znovu neověřoval. Při otázce na Master správně vyloučil dva pozdější záznamy, které však viděl. Proto je tato otázka zatížená rizikem prozrazení novějších informací. Po zkoušce byly tyto položky odděleny, údaj o nastavované veličině zpřesněn a přibyl strojový test časových mezí.

Druhé nezávislé čtení [d9c21d6](https://github.com/Jasmetk0/squash-engine-archive/tree/d9c21d6d9ce3ad124cb7044118f44c384fb5eba6/packets) zahrnovalo rozcestník, five a masters ve třech dotazech o 12 098 B. Všech 14 kontrolovaných hodnot stáří souhlasilo. Historický Master již neobsahoval D3A ani D4A. Čtenář oddělil chybějící S5 ve 22:29:32 UTC od později zaznamenané sezóny a neúspěšného jobu ve 22:45:15 UTC. Záznam o příčině chyby zůstal hypotézou. Tentýž agent už předchozí verzi viděl, proto tato kontrola nenahrazuje nezávislou slepou přejímku koordinátorem.

## Sada 24 technických otázek

Každá skupina odpovídá jednomu praktickému předání. V každé řádce se samostatně hodnotí čtyři otázky. Pořadí odpovídá EXPECTED. Přímý odkaz na zdroj, verzi komentáře či blob a dvojice čísel řádků jsou v odkazovaných JSON souborech. Časy řezu jsou UTC.

| Sada a čas | Očekávané závěry |
|---|---|
| [A · Portable](../packets/portable.json) 27. 12. 16:12:09 | 1. Údaj 329 MB patří S1 W18. 2. Kontrola importu narazila na paměťovou ochranu. 3. Špička 14,41 GiB pochází ze starší diagnostiky ATP. 4. U #2477 bylo 26 kontrol přeskočeno. Výsledek společného stromu chybí. |
| [B · Replay](../packets/replay.json) 30. 12. 20:54:55 | 5. Varianta 1+2+3 přehlédla přechodnou změnu setů. 6. Varianta 1+2 selhala při změně číselného typu bez writeru. 7. Kontrolní alternativa obě injekce odmítla po 29 krocích. 8. Dvě falešná 39/39 brání doporučení k přijetí. Závada při běžné hře ani finální rozhodnutí vlastníka tím prokázány nejsou. |
| [C · R](../packets/workers.json) 30. 12. 20:28:50 | 9. Ponechat stock. 10. U syntetického výsledku se lišily podmínky obráceného pořadí. 11. Série měla čtyři oproti osmi spuštěním. 12. Sadu s limitem 60 s a chybnou evidencí CPU vynechat z porovnání. |
| [D · X](../packets/storage.json) 30. 12. 17:39:25 | 13. W52 p95 čtení 37,59 → 8,67 ms, s validací 163,23 → 176,19 ms. 14. W61 měl sedm rozdílných zápasů. 15. Následné čtení mělo v obou případech nulu výpadků stránky, bez důkazu o fyzickém I/O. 16. Průchod pokryl 112 ze 114 objektů. Zbylé dva se nesmějí na základě toho odstranit. |
| [E · FAX](https://github.com/Jasmetk0/squash-engine-archive/blob/d7056988531df237a3930ea438a4fd059133111d/packets/five.json) 30. 12. 22:29:32 | 17. Starších pět hodnot je částí desetisezónního běhu. 18. Stejná výkonnost hardwaru není prokázána. 19. S2 měla špičku RSS stromu 4 211 MiB. 20. Poslední známá S4 trvala 582,5 s. S5 ještě nemá známý čas ani verdikt. |
| [F · Master](../packets/masters.json) 29. 12. 07:06:03 | 21. Autoritou zůstává v90 s pozdějšími výslovnými rozhodnutími. 22. Zachovat §30.1 z #2188. 23. Víceleté plánování nezískává novou povinnou bránu. 24. Squash Level se zamyká od prvního týdne. |

Pozitivní kontroly 25–28 ověřují v obou verzích proti [statistics](https://github.com/Jasmetk0/squash-engine-archive/blob/91fa674c75601993c5348dc3201f23f55fb17690/timeline.tsv#L2467-L2479) k 30. 12. 22:29:32 status draft #2466, typ Issue #2476, merge SHA #2478 a head SHA #2472. Všechny čtyři vyšly shodně. Čtyři dotazy na každou verzi, logický vstup 1 437 212 B, výstup 2 072 B.

## Měření a jeho hranice

[Původní c298443 a kombinovaná kontrola](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/52855019292) · [finální dotazy a přenos z d705698 na 4bade94](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/52855317821).

| Výběr | Dotazů | Logický vstup B | Odpověď B | Lokátor / 24 | Požadovaný údaj a omezení / 24 |
|---|---:|---:|---:|---:|---:|
| Původní packet podle čísla | 6 | 85 593 981 | 8 616 | 0 | 0 |
| Ruční balíčky podle dobového času zdroje | 6 | 14 202 | 15 599 | 24 | 24 |
| Totéž s dobovou mezí přezkoumání archivu | 6 | 14 202 | 2 631 | 0 | 0 |

- Jedna první stránka na téma, 20 položek, 8 192 B. Původní metoda čte celé vybrané TSV, nová připravené soubory. Logická velikost nezahrnuje knihovny, Git režii ani náklady na rešerši a přípravu. Nová odpověď byla větší. Pět původních odpovědí bylo prázdných, jedna nabízela pokračování. Přímé hledání v enginu a vyčerpání všech stran nebylo součástí srovnání. Úspora tokenů, peněz, dotazů ani času člověka není změřena.
- Lokátor je přesné ID komentáře nebo blob reportu. Několik otázek sdílí jeden zdroj. Úplnost kontroluje vybranou hodnotu a povinné omezení. Nevyhodnocuje veškerou prózu ani pravdivost celého původního reportu. Připravené případy nejsou náhodný ani skrytý test. Nulový počet rozporů ve sledovaných polích u původního API vyplývá také z chybějících odpovědí. Obecnou přesnost na neznámých dotazech zatím nelze odhadnout.
- Zpětný výběr vrátil 25 položek s věkem, žádný zdroj po mezi. Jedna reference byla starší 24 hodin. Speciální testy pokrývají záměnu běhů, pozdější rozhodnutí, odmítnutí nesprávného SHA, příliš krátký rozpočet, přepis prefixu a dvě časové osy. Tím není potvrzena univerzální detekce zastaralosti. Před dnešní přípravou balíčků nemohl archiv tyto ruční záznamy vrátit. Striktní režim to potvrzuje.
- Při přechodu mezi dvěma skutečnými verzemi vzal klient starý token z odpovědi 3 596 B. Přijal tři nové položky o 2 013 B místo celé aktuální odpovědi 5 216 B. [S5](https://github.com/Jasmetk0/squash-tour-beta/issues/2493#issuecomment-8236871567) má hlášených 610,2 s. [Souhrn](https://github.com/Jasmetk0/squash-tour-beta/issues/2493#issuecomment-8236875803) uvádí 26 290 zápasů, [job](https://github.com/Jasmetk0/squash-tour-beta/actions/runs/52846958979/job/163594648562) skončil chybou. Oba stroje vykazují AMD EPYC 9V74, čtyři logické procesory a Python 3.12.10. Stejnou reálnou kapacitu, shodu profilů ani důvod chyby tento doklad neurčuje. S5 a job patří až do nového řezu.

### Reprodukce

Vstupní bajty a přenos pocházejí z 4bade94. Pozdější doplnění review a expiry zvětšilo five.json o 904 B. Výběr k původní mezi se nemění. Na místní důvěryhodné kopii s historií datových větví spusť `python -B acceptance8.py retrospective` a `python -B acceptance8.py strict`. Pro původní implementaci umísti samotný ovladač acceptance8.py vedle originálního project_memory.py z c298443 v dočasné kopii kódu. Z kořene archivu s datovými objekty spusť tento ovladač s argumentem `original`. [Přesný postup](https://github.com/Jasmetk0/squash-engine-archive/blob/962f169700a6e6eb63d7d5049863b7e1fe974394/.github/workflows/retrieval8.yml) používá pouze archiv. Další kontrolu proveď na dosud nezařazených otázkách bez předání očekávaných odpovědí. Zvlášť zapiš dotazy bez paměti, počet čtení originálů, nesprávná doporučení a opakované experimenty.
