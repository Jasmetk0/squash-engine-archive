# Provozní důkaz plánovaného publikování

Rozlišujeme tři věci: spuštění s event=schedule, úspěšné dokončení workflow a skutečně pozorovaný publikovaný snímek. Ručně spuštěný běh se nezapočítává do důkazu plánovaného provozu.

Monitor archive_health.py nyní použije již načtené ID posledního dokončeného úspěšného plánovaného běhu a vyhledá přesný commit publikace v očekávané datové větvi. History a Reconcile vyžadují history; Historical evidence vyžaduje všechna čtyři data statistics, conversations, events, attempts. Ověří přesný formát zprávy commitu s ID běhu, typy a seznam souborů, jejich SHA-256 a to, že čas pozorování odpovídá běhu. Pro Reconcile je rozhodující čas aktualizace běhů, nikoli starší čas grafu. Kontrola nemá další API požadavky, čte jen již stažený veřejný Git řetězec.

Výstup scheduled_publications rozlišuje verified, unproven, no_completed_schedule_observed a latest_completed_schedule_failed. Jednotlivý chybějící důkaz má stav not_in_window; není důkazem smazání ani jistého selhání publikace. Nesouhlasící čas je timestamp_inconsistent. Integritní chyba manifestu je nadále chyba i v režimu report-only. Přesná vazba na číslo run_attempt není součástí stávajících zpráv commitů, proto jde o doložení na úrovni ID běhu, nikoli kryptografický podpis nebo potvrzení každého opakování. Přítomnost starého snímku nepřebíjí chyby čerstvosti.

Rozpočet: nejvýše 40 snímků history a 16 snímků ostatních větví, historie attempts se zastaví u jejího známého prvního snímku. Časovač může mít výpadek; mimo omezené okno nelze prokázat absenci dřívějšího běhu. Nepřidáváme nový časovač, zápis ani nárok na soukromé originály. Pravidelný provoz lze uznat až po odpovídajících skutečných plánovaných publikacích. Soukromé ukládání zůstává samostatným rozhodnutím vlastníka.
