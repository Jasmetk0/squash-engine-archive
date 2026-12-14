# Audit celých analytických řetězců (Phase 6)

Doplňuje audit veřejné větve history. Čtyři analytické větve statistics, conversations, events a attempts prochází od jejich připnutých prvních snímků. Čte pouze místní veřejné Git objekty, kontroluje skutečné rodiče, přesný seznam souborů, jejich typ, velikost, SHA-256 a příslušné stávající validační kontrakty. Pokusy Actions ověřuje proti přesnému snímku history z doloženého historického řetězce, nikoli pouze podle součtu.

## Historické odlišnosti a omezení

- První statistický snímek d8648b4 vznikl před přidáním reports.tsv. Pouze pro tuto připnutou verzi se kontroluje staré schéma, denní součty, časová osa a typované benchmarkové lokátory bez tvrzení, že existuje katalog reportů. Nové snímky nadále vyžadují plný katalog.
- První attempts má rodiče 9df7b94 ve větvi history. Každý další snímek musí navazovat na předchozí attempts a odkazovat na nezpětný doložený snímek history. Ztracená identita v tomto sjednocujícím indexu je chyba.
- Starší neúplné diskuse a události jsou platná historická pozorování. Skutečné počty a vazby musí souhlasit s metadaty; zaznamenané mezery zůstávají viditelné.
- Počítají se sjednocené identifikovatelné záznamy, jejich aktuální viditelnost a opětovné objevení. Anonymní řádky s nulovým ID nejsou stabilními identitami. Benchmarkové lokátory (blob, řádek, pořadí) nejsou počet nezávislých experimentů. Změny parseru mohou měnit pořadí a význam.
- Úplnost řetězce neznamená úplnost původních dat, dostupnost logů ani prokázanou fyzickou kopii.

## Použití

Z důvěryhodné lokální kopie archivačního repozitáře nejprve načti pět veřejných datových referencí, bez checkoutu obsahu. Potom:

```powershell
python -B evidence_chain.py --archive .
```

Audit je offline a neobsahuje žádné automatické publikování. Workflow je pouze ruční nebo PR diagnostika, nikoli nový časovač. Výchozí hranice jsou 128 snímků v každém řetězci, 512 MiB celkem načtených logických dat včetně ověření propojené historie, 40 MiB na soubor, 500 000 identit v každé kategorii. Nepřístupný kořen nebo překročený rozpočet skončí chybou. Objem logických dat není síťový objem ani komprimovaná velikost. Soukromé originály nejsou součástí tohoto auditu.
