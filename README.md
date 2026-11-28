# XCC PLC pro Home Assistant

Vlastní integrace pro čtení stavů regulátoru XCC přes jeho HTTP JSON API. Data se obnovují každých 10 sekund.

Integrace vytváří zařízení pro každou komponentu PLC a automaticky vystaví její skalární hodnoty jako senzory. U komponenty TUV čte také stav `externalRun` a vystaví jej jako binární senzor **Externí ohřev** (aktivní/neaktivní). Přidává také systémové senzory a senzory jednotlivých tepelných čerpadel, včetně teplot, proudu, výkonu a otáček. Booleovské hodnoty se zobrazí jako binární senzory. Integrace je pouze pro čtení.

### Odhad příkonu a spotřeby

Integrace sčítá proudy `curr` dostupné pro jednotky TČ a odhaduje příkon třífázového zapojení podle vzorce `P = √3 × U × I × cos φ`. Výchozí hodnoty jsou 400 V mezi fázemi a účiník 0,9. Upravíš je v **Nastavení → Zařízení a služby → XCC PLC → Konfigurovat**. Protože XCC neuvádí napětí a účiník ani nepotvrzuje, že `curr` je síťový proud, jde o odhad, nikoli fakturační měření.

Integrace vytváří senzory odhadovaného příkonu v kW, celkové energie v kWh a aktuální denní, týdenní, měsíční a roční energie. Energie se integruje z desetisekundových vzorků výkonu a průběžné čítače se obnoví po restartu Home Assistantu. Grafy čerpají z dlouhodobých statistik Home Assistantu, které se začnou tvořit po instalaci této verze.

Příklady čtyř vestavěných sloupcových grafů jsou v [`examples/xcc_energy_dashboard.yaml`](examples/xcc_energy_dashboard.yaml). Dashboard se kvůli bezpečnosti neupravuje automaticky; YAML karty vlož do pohledu ručně. Grafy zobrazují denní, týdenní, měsíční a roční změnu celkové energie.

## Instalace přes HACS

1. V Home Assistantu otevřete **HACS → Integrace**.
2. V nabídce vpravo nahoře zvolte **Vlastní repozitáře**.
3. Vložte URL GitHub repozitáře, ve kterém je tato integrace publikovaná, a jako kategorii vyberte **Integration**.
4. Vyhledejte **XCC PLC**, nainstalujte ji a restartujte Home Assistant.
5. Otevřete **Nastavení → Zařízení a služby → Přidat integraci**, vyhledejte **XCC PLC** a zadejte adresu regulátoru, uživatelské jméno a heslo.

Ve složce repozitáře musí být `hacs.json` a `custom_components/xcc/`. Aby šel repozitář přidat do HACS, musí být veřejný na GitHubu. Poté vložte jeho URL jako vlastní repozitář typu **Integration**.

## Lokální instalace pro vývoj

Zkopírujte `custom_components/xcc` do `<config>/custom_components/xcc` a restartujte Home Assistant. Poté přidejte integraci přes obrazovku **Zařízení a služby**.

## Poznámka k API

Integrace se přihlašuje přes `POST /login.json` a načítá data z `GET /functions.json?status&extended`. Výchozí adresa je `http://192.168.0.122`; lze ji změnit v průvodci nastavením.
