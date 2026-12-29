"""Account recipe for the dhis2-58142 server (DHIS2 2.40.3): the account and the program of the report's kind.

A new DHIS2 has the well-known administrator admin / district. As in the crawl repository's proof (docker/seed.py there) he makes one
organisation unit, a program for persons and their visits, and the category 'Implementing partner' with two partners, which every visit of
the program needs. The test's account gets his roles and the organisation unit. DHIS2 wants a special character in a password that is
set over its API; the tool's passwords have none, so the account's own is written into the database. The probes go to adapter.py, which
holds the account itself; the tool wants a token, so it gets a random word nothing uses."""

import base64
import secrets
import time
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ADAPTER = "http://127.0.0.1:16640"
ADMIN = {"Authorization": "Basic " + base64.b64encode(b"admin:district").decode()}  # the factory account of every new server, no secret
UNIT, COMBO, CATEGORY, PERSON, PROGRAM, STAGE = "ParityOU581", "ParityCC581", "ParityCat58", "ParityTET58", "ParityPrg58", "ParityStg58"
PARTNERS = {"ParityPA581": "Parity Partner A", "ParityPB581": "Parity Partner B"}
ATTRIBUTES = (("ParityFN581", "First name", "TEXT"), ("ParityLN581", "Last name", "TEXT"), ("ParityAge58", "Age years", "NUMBER"),
              ("ParityVil58", "Village", "TEXT"))
QUESTIONS = (("ParityDE158", "Visit reason", "TEXT"), ("ParityDE258", "Weight kg", "NUMBER"), ("ParityDE358", "Temperature", "NUMBER"),
             ("ParityDE458", "Visit notes", "TEXT"))
SHARED = {"publicAccess": "rwrw----", "externalAccess": False}


def _named(uid: str, name: str, **more: Any) -> dict[str, Any]:
    return {"id": uid, "name": name, "shortName": name, **more}


def _program() -> dict[str, Any]:
    asked = [{"id": f"ParityPT{i}58", "trackedEntityAttribute": {"id": uid}, "mandatory": True, "searchable": True, "displayInList": True,
              "sortOrder": i} for i, (uid, _, _) in enumerate(ATTRIBUTES, 1)]
    answered = [{"id": f"ParityPS{i}58", "dataElement": {"id": uid}, "compulsory": True, "displayInReports": True, "sortOrder": i}
                for i, (uid, _, _) in enumerate(QUESTIONS, 1)]
    return {
        "organisationUnits": [_named(UNIT, "Parity Org Unit", openingDate="2020-01-01")],
        "categoryOptions": [{**_named(uid, name), "shortName": name.removeprefix("Parity "), **SHARED} for uid, name in PARTNERS.items()],
        "categories": [_named(CATEGORY, "Implementing partner", dataDimensionType="ATTRIBUTE", categoryOptions=[{"id": uid} for uid in PARTNERS], **SHARED)],
        "categoryCombos": [{"id": COMBO, "name": "Parity Partner Combo", "dataDimensionType": "ATTRIBUTE", "categories": [{"id": CATEGORY}], **SHARED}],
        "trackedEntityTypes": [_named(PERSON, "Parity Person", allowAuditLog=False, **SHARED)],
        "trackedEntityAttributes": [_named(uid, name, valueType=kind, aggregationType="NONE", unique=False, orgunitScope=False,
                                           displayInListNoProgram=True, confidential=False, **SHARED) for uid, name, kind in ATTRIBUTES],
        "dataElements": [_named(uid, name, valueType=kind, domainType="TRACKER", aggregationType="NONE", **SHARED) for uid, name, kind in QUESTIONS],
        "programs": [_named(PROGRAM, "Parity Tracker 58142", programType="WITH_REGISTRATION", accessLevel="OPEN", trackedEntityType={"id": PERSON},
                            categoryCombo={"id": COMBO}, organisationUnits=[{"id": UNIT}], programTrackedEntityAttributes=asked,
                            programStages=[{"id": STAGE}], displayIncidentDate=False, selectEnrollmentDatesInFuture=True,
                            selectIncidentDatesInFuture=True, onlyEnrollOnce=False, useFirstStageDuringRegistration=False,
                            minAttributesRequiredToSearch=0, maxTeiCountToReturn=50, enrollmentDateLabel="Enrollment date", **SHARED)],
        "programStages": [{"id": STAGE, "name": "Parity Visit", "program": {"id": PROGRAM}, "sortOrder": 1, "repeatable": False,
                           "autoGenerateEvent": False, "openAfterEnrollment": False, "validationStrategy": "ON_UPDATE_AND_INSERT",
                           "programStageDataElements": answered, **SHARED}],
    }


def _import(ctx: SiteContext, what: str, metadata: dict[str, Any]) -> None:
    status, answer = ctx.http("POST", ctx.base_url.rstrip("/") + "/api/metadata?importStrategy=CREATE_AND_UPDATE&atomicMode=ALL", ADMIN, metadata)
    said = answer.get("response", answer) if isinstance(answer, dict) else {}
    if status not in (200, 201) or said.get("status") != "OK":
        raise EnvError(f"DHIS2 did not take {what} (HTTP {status}: {str(answer)[:600]})")


def _get(ctx: SiteContext, path: str) -> Any:
    status, answer = ctx.http("GET", ctx.base_url.rstrip("/") + "/api/" + path, ADMIN)
    if status != 200:
        raise EnvError(f"DHIS2 did not answer {path.split('?')[0]} (HTTP {status}: {str(answer)[:200]})")
    return answer


def make_account(ctx: SiteContext) -> str:
    base, deadline = ctx.base_url.rstrip("/"), time.monotonic() + 600
    while True:  # the first start makes the tables and the administrator
        try:
            status = ctx.http("GET", base + "/api/system/info", ADMIN)[0]
        except EnvError:
            status = 0
        if status == 200:
            break
        if time.monotonic() > deadline:
            raise EnvError(f"DHIS2 did not start (HTTP {status}); see: ./servers.sh logs {ctx.name}")
        time.sleep(5)
    _import(ctx, "the program", _program())
    ctx.http("POST", base + "/api/maintenance/categoryOptionComboUpdate", ADMIN)
    combos = _get(ctx, f"categoryOptionCombos?filter=categoryCombo.id:eq:{COMBO}&fields=name&paging=false")["categoryOptionCombos"]
    if sorted(combo["name"] for combo in combos) != sorted(PARTNERS.values()):
        raise EnvError(f"DHIS2 did not make a choice for each partner: {combos}")
    roles = _get(ctx, "me?fields=userRoles[id]")["userRoles"]
    unit = [{"id": UNIT}]
    _import(ctx, "the account", {"users": [{
        "id": "ParityUser5", "username": ctx.username, "firstName": "Test", "surname": "Tester", "password": "First-" + secrets.token_hex(6) + "A1",
        "userRoles": roles, "organisationUnits": unit, "dataViewOrganisationUnits": unit, "teiSearchOrganisationUnits": unit}]})
    ctx.run("db", "psql", "-q", "-v", "ON_ERROR_STOP=1", "-U", "dhis", "-d", "dhis", "-c",
            "CREATE SCHEMA IF NOT EXISTS parity_crypto; CREATE EXTENSION IF NOT EXISTS pgcrypto SCHEMA parity_crypto; "
            "SET search_path = public, parity_crypto; UPDATE userinfo SET password = crypt('" + ctx.password + "', gen_salt('bf', 10)) "
            "WHERE username = '" + ctx.username + "'")
    ctx.http("POST", base + "/api/maintenance/cacheClear", ADMIN)
    ctx.wait_for(ADAPTER + "/health", 60)
    status, cases = ctx.http("GET", ADAPTER + "/cases", {})
    if status != 200 or cases != []:
        raise EnvError(f"DHIS2 does not start with an empty program (HTTP {status}: {str(cases)[:200]})")
    ctx.log(f"  made the account '{ctx.username}' and the empty program 'Parity Tracker 58142' in 'Parity Org Unit'")
    return "unused-" + secrets.token_hex(8)


SITES["dhis2-58142"] = DockerSite(
    name="dhis2-58142", ready_path="/api/system/info", first_start_s=900, make_account=make_account,
    sign_in="the server http://10.0.2.2:16140, the user name 'tester' and the password",
)
