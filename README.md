# HomeKit Manager · 0.2.0

Bèta voor het bekijken van HomeKit-selecties en het toevoegen van één entiteit per keer aan een bestaande, via de interface ingestelde bridge.

## Installatie (Home Assistant OS / Supervisor)
1. Ga in Home Assistant naar **Instellingen → Apps → App-store**.
2. Open het menu rechtsboven (⋮), kies **Repositories** en voeg deze URL toe:
   `https://github.com/Rentobijl91/Homekit-manager`
3. Zoek de app **HomeKit Manager**, installeer deze, start hem en kies **Open webinterface**.
4. Zet **Tonen in zijbalk** aan indien gewenst. Houd beveiligde modus ingeschakeld. Er moet geen poort worden geopend; de app gebruikt alleen Ingress.

Als alternatief kun je de map `homekit_manager` uit deze repository onder `/addons/` plaatsen als lokale app.

Vereisten: Home Assistant OS of een andere installatie met Supervisor, op amd64 of aarch64. De Docker-build gebruikt de officiële Python 3.13 Alpine-image. Een herstart van Home Assistant Core is niet nodig.

## Gebruik
- Kies een bestaande bridge. Camera's, televisies en sloten kunnen als aparte accessoires verschijnen.
- Zoek op naam of entity_id, selecteer ruimtes, en filter op type, gedeeld, niet gedeeld of dubbele bridge-selectie.
- Maak vóór de praktijktest een volledige Home Assistant-back-up. Open **Niet gedeeld**, selecteer één onbelangrijk apparaat en kies **Controleren**. Bekijk de aantallen en het exacte ID. Alleen **Wijziging toepassen** start de configuratie. De controle vervalt na twee minuten.
- Bestaande apparaten zijn vergrendeld. De app ondersteunt expliciete selecties en het opheffen van één uitsluiting in een gedeeld domein. Bij afwijkende filters, ontbrekende gegevens of onverwachte configuratiestappen stopt de app. Losse accessoires en YAML blijven alleen-lezen.
- Open tijdens toepassen geen andere configuratiesessie. De bridge herlaadt en kan kort onbereikbaar zijn. Controleer ook Apple Woning. De app controleert alleen de opgeslagen Home Assistant-selectie.
- Onderaan kun je het laatste herstelpunt downloaden. Het bevat de oude selectie, filters en de bedoelde toevoeging. Bewaar dit privé. Herstel is handmatig via de bestaande HomeKit Bridge. Het bestand herstelt geen kamers of scènes in Apple Woning.
- Bij een onzekere uitkomst blokkeert de app verder schrijven. **Opnieuw controleren** leest alleen de gegevens en heft de blokkade op als het verwachte resultaat alsnog is bevestigd. Bij blijvende afwijking controleer je de oorspronkelijke bridge handmatig. Verwijder of reset de bridge niet.

## Techniek en veiligheid

De app leest Home Assistant-registers via een alleen-lezen koppeling. De app gebruikt de Supervisor-API met beheerdersrechten voor het ophalen van statussen en de bestaande HomeKit-opties. De app schrijft geen Home Assistant-bestanden. Herstelpunten staan in de private app-map /data/homekit-selection. De configuratiestappen kunnen per Core-versie verschillen. Gelijktijdige wijzigingen vanuit Home Assistant zijn niet volledig uit te sluiten.

Het overzicht is een schatting op basis van de gedocumenteerde filterregels en de lokale entiteitsmetadata. Het is geen uitlezing van de werkelijke Apple Woning-koppeling of online status; ook speciale typen, unieke accessory-ID's, apparaat-triggers, inactieve entiteiten, entity support en nog niet naar schijf geschreven instellingen kunnen afwijken. YAML-bridges tonen de laatst door Home Assistant opgeslagen configuratie. Bij een afwijking is de originele HomeKit-integratie leidend. De navigatie, capaciteit en dubbele selectie zijn bedoeld voor controle.

## Lokale demo (zonder Home Assistant)
Met Python 3, in de map `homekit_manager`:
```sh
python3 server.py --demo --port 8099
```
Open http://127.0.0.1:8099. Demo-data is fictief en wordt duidelijk gemarkeerd.

## Tests
```sh
cd homekit_manager
python3 -m unittest discover -s tests -v
```
De tests gebruiken gesimuleerde configuratiestappen. Een live praktijktest blijft nodig.

Officiële documentatie:
- https://www.home-assistant.io/integrations/homekit/
- https://contributors.home-assistant.io/apps/guides/communication/
- https://contributors.home-assistant.io/apps/guides/ingress/
