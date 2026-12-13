# Originální stránky a jejich souvislosti ve Windows

Soukromá synchronizace zůstává vypnutá do aktivace vlastníkem. Soubory a texty zde popsaného indexu nesmějí do veřejného archivu ani do veřejných logů. Vstupy testů jsou zcela syntetické.

## Posloupnost

1. Soukromý sběrač zaznamená tělo úspěšné odpovědi v původních bajtech, SHA-256, URI a čas pozorování. Odpověď 304 znovu použije již ověřené bajty. Předchozí verze zůstávají dohledatelné přes deník. Neúspěšný přístup je samostatná mezera.
2. Vedle všech běhů, samostatných detailů pokusů a výpisu jobů s filtrem `all` doplní sběrač pro opakované běhy [samostatné stránky jobů každého pokusu](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run-attempt). Nevyžaduje duplicitní seznam u jednorázových běhů. Zachovává globální seznamy komentářů a přidá cílené čtení vláken s nenulovými počty. Chybějící či nepřesné čítače mohou stále skrývat rozdíly.
3. Detailní fronta přednostně pokračuje na nedokončené stránce. Střídá pokusy, joby, PR, recenze, soubory, časové osy a další čekající záznamy. Limity a odklad požadavků zůstávají společné. Rozpracované položky přežijí restart. Po obnově lze frontu znovu odvodit z originálů a kurzorů.
4. Odvozená rodina `origin_links` propojí řádky s PR nebo Issue, explicitními SHA, běhy a kroky. Ukládá i hodnotu `merge_commit_sha` u otevřeného PR, aniž by ji vydávala za důkaz sloučení. Krok identifikuje číslo jobu a pořadí kroku. Odkaz na zdrojovou stránku je v URI odvozeného záznamu jako `origin-links:N`, kde N je pořadí původního záznamu deníku. Přerušenou indexaci lze dokončit offline. Restart využívá poslední potvrzené pořadí, bez nového stahování již uložených stránek.
5. Ve vyhledávání místního archivu lze použít například `item 17`, `run 123`, cestu k souboru nebo celé SHA. Záznamy o souborech a commitech ve stejném PR nedokládají, že konkrétní commit upravil každý uvedený soubor. Tento vztah ověř proti obnovenému Git grafu. Přímá vazba na benchmark nebo konkrétní rozhodnutí vyžaduje další důkaz v reportu či dokumentaci.

## Interpretace stavu

`origins.expected_attempts` sčítá nejvyšší pozorovaná čísla pokusů za běh. `attempts` počítá samostatně uložené odpovědi na podrobnosti pokusů. `missing_attempt_records` je rozdíl těchto počtů v rámci indexovaných běhů. `jobs_without_step_list` odlišuje chybějící pole od explicitně prázdného seznamu. `unread_details` počítá dosud nevyřízené detailní požadavky vybraných kategorií. Zvlášť zkontroluj také `partial`, `gaps` a čekající binární soubory. Úspěšně indexovaný job sám nedokládá dostupnost logu, úplnost kroků či obnovitelnost z nezávislé zálohy.

[Zdroje pro běhy](https://docs.github.com/en/rest/actions/workflow-runs) · [Recenze](https://docs.github.com/en/rest/pulls/reviews)
