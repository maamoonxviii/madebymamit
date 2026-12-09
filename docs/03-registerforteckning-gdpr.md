# Registerförteckning enligt artikel 30 i dataskyddsförordningen

**Övning i en labbmiljö.** Madebymam Handel AB finns inte och alla
"registrerade" nedan är påhittade personer. Förteckningen är skriven så som den
skulle se ut för ett verkligt företag av samma slag, med samma system.
Sista avsnittet beskriver vilka verkliga personuppgifter labbet behandlar.

Senast uppdaterad: 2026-12-09.

**Personuppgiftsansvarig (fiktiv):** Madebymam Handel AB, genom VD.
**Kontakt i dataskyddsfrågor (fiktiv):** ekonomichefen.
**Dataskyddsombud:** inget krav på ombud för en verksamhet av den här storleken och arten.

## Behandling 1: Konton och behörigheter

| | |
|---|---|
| Ändamål | Ge anställda åtkomst till datorer, filer och system; spåra vem som gjort vad |
| Rättslig grund | Avtal (anställningsavtalet) och berättigat intresse (säkerhet) |
| Registrerade | Anställda |
| Uppgifter | Namn, användarnamn, avdelning, roll, chef, gruppmedlemskap, tidpunkt för lösenordsbyte, kontostatus |
| System | Active Directory, Keycloak |
| Mottagare | Inga utanför företaget |
| Överföring till tredjeland | Nej |
| Gallring | Kontot stängs sista anställningsdag och raderas efter 12 månader |
| Skydd | Lösenordsregler och kontolåsning, delegerade rättigheter, krypterad LDAP |

## Behandling 2: IT-ärenden

| | |
|---|---|
| Ändamål | Ta emot och lösa anställdas IT-problem; följa upp supportens kvalitet |
| Rättslig grund | Berättigat intresse |
| Registrerade | Anställda |
| Uppgifter | Namn, användarnamn, ärendetext i fritext, tidpunkter, vidtagna åtgärder |
| System | GLPI, labbets databas |
| Mottagare | Leverantören av språkmodellen (Anthropic), som personuppgiftsbiträde, får ärendetexten och uppgifter om kontots status |
| Överföring till tredjeland | Ja, USA. Kräver standardavtalsklausuler eller motsvarande och en konsekvensbedömning av överföringen |
| Gallring | Ärenden gallras efter 24 månader |
| Skydd | Behörighetsstyrd åtkomst; lösenord skrivs aldrig i ärenden eller loggar |
| Särskilt | Automatiserad hantering: en AI-agent utför rutinåtgärder. Inget beslut med rättslig eller liknande betydande verkan fattas automatiskt. Anställda ska informeras om att en AI-agent läser ärendena och uppmanas att inte skriva känsliga uppgifter i dem |

## Behandling 3: Granskningslogg över åtgärder

| | |
|---|---|
| Ändamål | Kunna visa i efterhand vem som begärt och utfört varje åtgärd på ett konto |
| Rättslig grund | Berättigat intresse (säkerhet och spårbarhet) |
| Registrerade | Anställda |
| Uppgifter | Användarnamn för den som begärt och den som berörs, åtgärd, tidpunkt, utfall |
| System | Labbets databas (`lab.audit_log`) |
| Mottagare | Inga |
| Gallring | 24 månader. **Observera:** loggen är byggd så att rader inte kan raderas. Gallring måste därför göras genom att en ny logg påbörjas och den gamla arkiveras och förstörs. Rutin för detta saknas och är en öppen punkt |
| Skydd | Kan inte ändras eller raderas; kedja av kontrollsummor |

## Behandling 4: Affärssystemets användare

| | |
|---|---|
| Ändamål | Ge anställda åtkomst till order, kunder och priser |
| Rättslig grund | Avtal |
| Registrerade | Anställda; kontaktpersoner hos kunder och leverantörer |
| Uppgifter | Namn, e-postadress, inloggning; för kontaktpersoner namn, e-post och telefon i tjänsten |
| System | Odoo |
| Gallring | Användare arkiveras vid avslut; kontaktpersoner gallras när affärsrelationen upphört och bokföringslagens tid gått ut |

## Behandling 5: Inventarier

| | |
|---|---|
| Ändamål | Veta vilken utrustning som finns och vem som har den |
| Rättslig grund | Berättigat intresse |
| Registrerade | Anställda |
| Uppgifter | Namn kopplat till utrustning |
| System | GLPI |
| Gallring | Kopplingen tas bort när utrustningen lämnas tillbaka |

## Behandling 6: Säkerhetskopior

| | |
|---|---|
| Ändamål | Kunna återställa systemen efter fel |
| Uppgifter | Allt ovan |
| System | restic-arkiv, krypterat |
| Gallring | 7 dagliga, 4 veckovisa, 6 månatliga kopior |

## Verkliga personuppgifter i labbet

Det här avsnittet gäller på riktigt, eftersom webbplatsen är publik.

| Vem | Uppgift | Var | Varför | Lagringstid |
|---|---|---|---|---|
| Labbets ägare | Telegram-ID för ägarens chatt | `.env` på VPS:en | Bara ägaren ska kunna godkänna åtgärder | Så länge labbet körs |
| Labbets ägare | IP-adress i SSH-loggar | VPS:en | Följer av administrationen | Enligt serverns loggrotation |
| Besökare som skriver ett ärende | Ärendets text | Skickas till språkmodellens leverantör (Anthropic, USA). **Sparas inte av labbet** | För att IT-agenten ska kunna svara | Ingen lagring i labbet; leverantörens egna villkor gäller |
| Besökare som skriver ett ärende | IP-adress | Bara i minnet hos `lab-public` för hastighetsgräns, och som kontrollsumma med dagligt salt i `lab.visitor_tickets` | Hindra missbruk | Minnet: en timme. Kontrollsumman kan inte kopplas till en adress efter dygnsskiftet |
| Besökare som skriver ett ärende | Ärendets längd, utfall, kostnad, tidpunkt | `lab.visitor_tickets` | Gränser och statistik | Tills vidare. Innehåller ingen text och ingen adress |

**Rättslig grund för besöksärenden:** berättigat intresse (visa ett arbetsprov;
hindra missbruk). Besökaren informeras i formuläret, innan något skickas, om att
texten går till en AI-modell och inte sparas.

**Öppna punkter:** webbplatsens integritetstext nämner inte besöksärenden ännu.
En bedömning av överföringen till USA är inte gjord.

## Summary in English

This is a practice record of processing activities for a fictional company,
written as it would be for a real small business using the same systems:
accounts and access, IT tickets, the audit log, business system users, the
asset register and backups. It notes that ticket text goes to the language
model provider in the United States, which a real company would need transfer
safeguards for, and that an append-only audit log needs a retention routine
that does not yet exist. Real personal data: the owner's Telegram chat ID and IP address,
and, for website visitors who file a ticket, the ticket text (sent to the model
provider and not stored by the lab) and a daily-salted hash of their IP address.
