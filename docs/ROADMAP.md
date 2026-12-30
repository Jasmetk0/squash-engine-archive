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

## Po třetí etapě

1. Po integraci ověř první skutečné plánované běhy v archivu a návaznost všech čtyř větví. Sleduj neuzavřené mezery a dobu od posledního ověřeného snímku.
2. Jen po souhlasu vlastníka zapni chráněný [místní sběr](../windows/PHASE3.md). Změř objem po prvním cyklu, ověř druhý fyzický disk a obnovu bez sítě. Převzetí už stažené nouzové sady řeš samostatně podle otisků.
3. Vyhodnoť skutečnou rychlost vyřizování front, dostupnost logů a mezeru mezi příchodem a zpracováním. Ověř dlouhodobý růst a doplň další veřejně doložené odkazy při změnách historie. Git LFS a externí obsah zůstávají oddělené.

## Po čtvrté etapě

1. Integrovat v pořadí #2, #3, #4. Poté jsou #5 a #6 vzájemně nezávislé. #7 používá #6. Při změně základu vždy ověřit rozdíl, předky a obě platformy. Žádné automatické sloučení.
2. Uložit první soukromý Git až po rozhodnutí vlastníka. Zkontrolovat baseline_ids, missing, SHA-256, duplikaci do odděleného fyzického cíle a obnovu bez sítě. Ověřit volné místo před připojením dalších kategorií a potvrdit přístup Windows k cílovému disku.
3. Po #5 prověřit skutečné chování přenosů Range na chráněném zařízení a porovnat ručně zachráněné soubory s údaji dodavatele. První cyklus změřit po kategoriích. Přezkoušet přerušení a následné přihlášení do Windows.
4. Po aktivaci veřejných plánů sledovat každý první výsledek schedule, návaznost rodičů a stav kurzorů. U attempts ověřit počet párů vůči přesnému snímku history. Neznámé položky znovu dočítat a nahradit pouze odvozené pohledy.
5. Prozkoumat odmítnuté Python bloby a zbývající formáty reportů. Doložit platformu, konfiguraci a měřenou revizi před prohlášením dvou výsledků za srovnatelné. Sledovat růst času přehrání a doměřit celé úložiště po 30 a 90 dnech.

## Etapa 8 · nezávislá přejímka

1. Prioritně posoudit [opravu rozpočtu #23](https://github.com/Jasmetk0/squash-engine-archive/pull/23). Po případném sloučení doložit obnovu plánu, mezeru běhů a stáří obou hodin. [Audit](AUDIT8.md).
2. Samostatně posoudit #22 a [veřejné balíčky](../packets/README.md). Nezávisle zopakovat [přejímku](ACCEPTANCE8.md) nad dosud nepoužitými otázkami. Měřit i počet opakovaných experimentů a čtení originálů při běžné práci.
3. Pro prioritní experimenty doplňovat ručně ověřené podmínky, přesné revize a dřívější negativní výsledky. Bez nové dvojice plně kompatibilních dokladů nehodnotit zrychlení. Dále omezit objem opakovaného průchodu pr_history.
4. Odložit embeddingy, další vizualizace, znalostní graf a MCP do ověření přínosu pro vývojové agenty. Soukromá aktivace i změna publikačních pravidel vyžadují zvláštní rozhodnutí vlastníka.
