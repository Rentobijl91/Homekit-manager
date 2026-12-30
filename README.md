# HomeKit Manager · 0.1.1

Een zelfstandige, lokale Home Assistant-app (voorheen add-on) die de bestaande **HomeKit Bridge**-integratie intact laat. Versie 0.1 is een veilige proefversie: inventarisatie en een wijzigingsconcept, niet automatisch configureren.

## Installatie (Home Assistant OS / Supervisor)
1. Ga in Home Assistant naar **Instellingen → Apps → App-store**.
2. Open het menu rechtsboven (⋮), kies **Repositories** en voeg deze URL toe:
   `https://github.com/Rentobijl91/Homekit-manager`
3. Zoek de app **HomeKit Manager**, installeer deze, start hem en kies **Open webinterface**.
4. Zet **Tonen in zijbalk** aan indien gewenst. Houd beveiligde modus ingeschakeld. Er moet geen poort worden geopend; de app gebruikt alleen Ingress.

Als alternatief kun je de map `homekit_manager` uit deze repository onder `/addons/` plaatsen als lokale app.

Vereisten: Home Assistant OS of een andere installatie met Supervisor, op amd64 of aarch64. De Docker-build haalt de officiële Home Assistant-basisimage en Python op. Een herstart van Home Assistant Core is niet nodig.

## Gebruik
- Kies een bestaande bridge. Camera's, televisies en sloten kunnen als aparte accessoires verschijnen.
- Zoek op naam of entity_id, selecteer ruimtes, en filter op type, gedeeld, niet gedeeld of dubbele bridge-selectie.
- De aan/uit-schakelaars bereiden uitsluitend lokale conceptwijzigingen voor. Zij bedienen geen apparaat.
- Bekijk het verschil en exporteer een JSON-wijzigingsplan. Het plan is geen importbestand en wijzigt niets automatisch.
- De selectie van losse accessoires is alleen informatief. Verversen, wisselen van bridge of sluiten kan een concept wissen.
- Voeg het plan desgewenst handmatig toe aan de bestaande HomeKit Bridge via de officiële configuratie. Maak geen nieuwe bridge aan om een bestaande UI-bridge te wijzigen.

## Techniek en veiligheid

De app leest actuele entiteitsmetadata via de Supervisor REST-proxy en leest uitsluitend de benodigde Home Assistant-registerbestanden in een **read-only** configuratiemount. De app heeft wel toegang tot de configuratiemap en een Supervisor-token; die rechten zijn gevoelig. De backend biedt alleen vaste GET-routes en deelt nooit ruwe registers, configuraties, codes, toestanden of het token met de browser. Er worden geen Home Assistant-configuraties of pairingbestanden geschreven. Er is geen externe netwerkverbinding behalve de interne Supervisor-proxy tijdens normaal gebruik. De webserver accepteert uitsluitend Supervisor Ingress (172.30.32.2); het zijbalkpaneel is voor admins.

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
De v0.1 is lokaal getest met demo-inventaris en unit tests. Docker-build en live Home Assistant Ingress zijn nog niet getest op een echte Home Assistant-installatie.

## Volgende stap
Na een succesvolle proef op de echte installatie: gecontroleerd toepassen via de Home Assistant options flow, met voorvertoning, conflictcontrole, behoud van bestaande bridge-ID's, waarschuwing voor gevolgen voor Apple Woning en bevestiging. Geen directe schrijfbewerkingen aan .storage-bestanden.

Officiële documentatie:
- https://www.home-assistant.io/integrations/homekit/
- https://contributors.home-assistant.io/apps/guides/communication/
- https://contributors.home-assistant.io/apps/guides/ingress/
