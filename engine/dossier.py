"""Private, pre-forecast document checks. No worker output is publishable here."""
import re

from engine import documents, relations
from engine import evidence as ev

FILINGS = ("annual", "quarter_latest", "quarter_previous")
SLOTS = ev.BUSINESS_DOCS


def inputs(cases, archive):
    ev.require(set(archive) == set(cases))
    return {t: dict(case, dossier=archive[t]) for t, case in cases.items()}


def operating_input(role, case):
    """Never pass worker opinions, private paths, quotes or history across roles."""
    identity = {k: case[k] for k in ("name", "theme", "aliases") if k in case}
    if "dossier" not in case:
        return identity
    refs = case["dossier"]["documents"]
    if role != "challenger":
        identity["filings"] = {
            k: {field: ref[field] for field in ("url", "date", "period", "form") if field in ref}
            for k, ref in refs.items() if k in FILINGS
        }
    if role == "reader":
        if case["dossier"].get("investor_relations"):
            identity["investor_relations"] = relations.hints(case["dossier"]["investor_relations"])
        if case["dossier"].get("source_guide"):
            identity["source_guide"] = case["dossier"]["source_guide"]
        for k, item in identity["filings"].items():
            if refs[k].get("text"):
                item.update(locator=refs[k]["locator"], text=refs[k]["text"])
    if role != "reader":
        record = case.get("reading", {})
        identity["ready"] = record.get("ready") is True
        if "receipt" in record:
            identity["receipt"] = record["receipt"]
        if role == "analyst":
            identity["document_index"] = record.get("index", {})
            identity["gaps"] = record.get("missing", list(SLOTS))
            if record.get("omitted_calls"):
                identity["omitted_calls"] = record["omitted_calls"]
    return identity


def check_reader(work, case, row, entries):
    """Bind each dated citation to a short passage. No opinion enters the index."""
    valid, missing, stored = {}, [], {}
    for k in SLOTS:
        entry = entries[k]
        passage = row.get(k + "_passage", "")
        if (entry["status"] != "cited" or not isinstance(passage, str) or
                not 16 <= len(passage.strip()) <= 240 or not re.search(r"[^\W\d_]", passage) or
                re.search(r"https?://|\b(?:consensus|earnings per share|price target|guidance)\b|[%$€£]", passage, re.I)):
            missing.append(k)
            continue
        ref = case["dossier"]["documents"].get(k)
        if k in FILINGS and entry["url"].startswith(documents.ARCHIVE) and not documents.FILING.fullmatch(entry["url"]):
            missing.append(k)
            continue
        if k in FILINGS and ref:
            label = row[k].split("|")[3]
            kind = "Q4 results" if k != "annual" and ref["form"] in documents.ANNUAL else ref["form"]
            if (kind.casefold() not in label.casefold() or
                    any(entry[f] != ref[f] for f in ("url", "period", "date")) or
                    not documents.matches(work, ref, passage)):
                missing.append(k)
                continue
            stored[k] = ref["sha256"][:24]
        if k == "presentation" or k.startswith("call_"):
            match = relations.proof(work, dict(case, ticker=row["ticker"]), k, entry, passage, row[k].split("|")[3])
            if match is False:
                missing.append(k)
                continue
            if match:
                stored[k] = match
        valid[k] = {f: entry[f] for f in ("date", "period", "locator", "url")}
    return dict(index=valid, missing=missing, stored=stored)


def separate_calls(row, check):
    """After retry, quarantine unusable calls before the independent reading.

    Keep the raw attempts in the work directory. A failed call citation cannot
    become a source, hide a missing core document, or be counted as recovered.
    """
    omitted = [k for k in check["missing"] if k in ev.OPTIONAL_CALLS]
    if not omitted:
        return row
    check["omitted_calls"] = omitted
    check["missing"] = [k for k in check["missing"] if k not in omitted]
    clean = dict(row)
    for key in omitted:
        clean[key] = clean[key+"_passage"] = ""
    retained = {v["url"] for v in check["index"].values()}
    clean["sources"] = [url for url in row["sources"] if url in retained]
    return clean


def batch(cutoff, cases):
    payload = dict(cutoff=cutoff, cases=cases)
    return dict(payload, batch=ev.digest(payload))


def decisions(packet, answers):
    ev.require(set(answers) == {"batch", "rows"} and answers["batch"] == packet["batch"]
               and isinstance(answers["rows"], list))
    out = {}
    for row in answers["rows"]:
        ev.require(set(row) == {"ticker", "accepted", "reason"} and type(row["accepted"]) is bool
                   and isinstance(row["reason"], str) and row["reason"].strip())
        t = row["ticker"]
        ev.require(t in packet["cases"] and t not in out)
        out[t] = row
    ev.require(set(out) == set(packet["cases"]))
    return out


def seal(cutoff, cases, raw, checks, verdicts):
    sealed = {}
    for t, case in cases.items():
        check = checks[t]
        verified = verdicts.get(t, {}).get("accepted") is True
        receipt = ev.digest([cutoff, t, case, raw[t], check, verdicts.get(t)])
        sealed[t] = dict(case, reading=dict(check, ready=verified and not check["missing"], receipt=receipt))
    return sealed


def intake_audit(sealed, retry, batch_id):
    """Reproducible, local-only counts. An independent rejection is not a missing link."""
    gaps = {t:row["reading"]["missing"] for t,row in sealed.items() if row["reading"]["missing"]}
    rejected = sorted(t for t,row in sealed.items() if t not in gaps and not row["reading"]["ready"])
    before = {k:sum(k in r["retry_materials"] for r in retry.values()) for k in SLOTS}
    after = {k:sum(k in items for items in gaps.values()) for k in SLOTS}
    ev.require(all(before[k] >= after[k] for k in SLOTS))
    omitted = {t:r["reading"]["omitted_calls"] for t,r in sealed.items() if r["reading"].get("omitted_calls")}
    recovered = sum(before.values()) - sum(after.values()) - sum(map(len, omitted.values()))
    ev.require(recovered >= 0)
    return dict(batch=batch_id, issuers=len(sealed), retried=len(retry), before=before,
                after=after, recovered=recovered, omitted_calls=omitted,
                ready=len(sealed)-len(gaps)-len(rejected), unresolved=gaps, rejected=rejected)


def bind(role, inputs, rows, parsed):
    """A gap-only response can surface a lead but cannot originate a thesis."""
    ev.require(set(rows) == set(inputs))
    gaps = set()
    for t, row in rows.items():
        record = inputs[t]["reading"]
        blocked = set(record["missing"])
        if role == "analyst":
            # Never introduce a call that was absent from the pre-forecast review.
            blocked.update(k for k in ev.OPTIONAL_CALLS if k not in record["index"]
                           and parsed[t][k]["status"] == "cited")
        if row.get("receipt") != record["receipt"]:
            blocked.update(SLOTS)
        for key, ref in record["index"].items():
            # The analyst must use the documents read before forming the claim.
            # The independent challenger can use different primary sources.
            if role == "analyst":
                if any(parsed[t][key].get(k) != ref[k] for k in ("url", "date", "period", "locator")):
                    blocked.add(key)
        if blocked or not record["ready"]:
            gaps.add(t)
            row["gap"] = True
            if role == "analyst":
                row["claim"] = ""
        row["unsubstantiated"] = sorted(blocked)
    return gaps
