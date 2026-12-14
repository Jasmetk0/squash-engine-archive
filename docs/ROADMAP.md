# Plán rozvoje

| Etapa | Stav | Kritérium dokončení |
| --- | --- | --- |
| A · Bezpečná inventura | Implementováno, průběžně ověřovat | Zdroj bez zápisu, rozlišené časové řezy, ověřitelný stav expirací a limitů. |
| B · Git a historie změn | Jádro ověřeno na reálných datech | Nezávislá obnova balíků a všech inzerovaných refů. Před aktivací ověřit místní disk a případné kolize. |
| C · Historická metadata | Rozpracováno | Dosáhnout alespoň jednoho průchodu všemi podporovanými stránkami včetně detailů. Zvlášť doložit verze, mezery a výsledky porovnání při dalším cyklu. |
| D · Karanténa | Připraveno pro budoucí připojení | Prověřit disk, práva a přímé stahování z privátního hostu. Doložit podíl uložených z dostupných originálů, validní hashe a zálohu. |
| E · Vyhledávání a statistiky | Základ realizován | Přidat propojení konkrétního řádku, commitu, PR, měření a schváleného rozhodnutí. Oddělit prokázaný vztah od hypotézy. |
| F · Dlouhodobá odolnost | Otevřeno | Druhá kopie na odděleném šifrovaném disku, plná obnova a pravidelný kontrolní běh. Ověřit výpadek napájení i růst po 90 dnech. |

## Nejbližší pořadí podle rizika

1. Kontrolovat nejbližší termíny a případné výpadky automatiky. Po schválení místního připojení dopočítat potřebnou kapacitu pro přírůstky, logy a druhou kopii. Nespouštět lokální sběr před schválením.
2. Dokončit audit časových mezer a starších úprav, doplnit zaniklé špičky z dostupných odkazů a vyhodnotit anonymizované využití veřejných historických událostí. Nepokoušet se odhalovat redigovaný obsah.
3. Prověřit wiki, Projects V2, Discussions, LFS, submoduly, data release assets, oprávnění k dalšímu čtení i další číselníky. Nepoužívat placený přenos ani zvyšovat oprávnění bez rozhodnutí vlastníka.
4. Definovat typované metriky výkonu s jednotkou, počtem hráčů, týdnem, verzí enginu, charakteristikou hostitele, velikostí vzorku a odkazem na původní důkaz. Nesrovnávat neslučitelné scénáře. Bezpečné zveřejnění každého nového sloupce prověřit samostatně.
5. Změřit cenu v čase a na disku. Při růstu počtu snímků doplnit kontrolované základní balíky a dílčí přehrání deníků. Před jakoukoli změnou formátu udělat obnovu do prázdného adresáře a porovnat všechny identity.

## Po druhé etapě

- Úplný průchod dostupných Actions, denní řada a veřejná rekonstrukce diskusí proběhly. Dál sleduj chybějící či pozdě zveřejněné položky podle samostatných snímků.
- Rozšiřuj čtečky dalších ověřených reportů podle katalogu. Nepřeváděj neurčené jednotky a nedopočítávej měření z procent bez původního základu.
- Po schválené aktivaci odděleně ověř první stažení, součet originálů, obnovu obsahu ze zahashované kopie, historii jednotlivých pokusů a reálnou velikost záloh. Wiki a obsah projektů zůstávají otevřené.
