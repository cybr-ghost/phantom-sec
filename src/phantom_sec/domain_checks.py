"""Public domain intelligence checks with bounded requests and no account access."""

from __future__ import annotations

import ipaddress
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

import dns.exception
import dns.flags
import dns.resolver

_DOMAIN_LABEL = re.compile(r"^(?=.{1,63}$)[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?$")
_RECORD_TYPES = ("A", "AAAA", "MX", "TXT", "NS", "SOA", "CAA")


def _normalise_domain(domain: str | None) -> str:
    if not domain:
        raise ValueError("Provide --domain with a domain name.")
    value = domain.strip().rstrip(".").encode("idna").decode("ascii").lower()
    if len(value) > 253 or "." not in value or any(
        not _DOMAIN_LABEL.fullmatch(label) for label in value.split(".")
    ):
        raise ValueError("Enter a valid public domain name, not a URL or IP address.")
    return value


def inspect_dns_records(domain: str | None = None, **_: object) -> dict[str, object]:
    """Query common DNS record types and return independent results."""
    name = _normalise_domain(domain)
    resolver = dns.resolver.Resolver()
    resolver.timeout = 3
    resolver.lifetime = 5
    records: dict[str, list[str]] = {}
    errors: dict[str, str] = {}
    for record_type in _RECORD_TYPES:
        try:
            answer = resolver.resolve(name, record_type, raise_on_no_answer=False)
            records[record_type] = [item.to_text() for item in answer] if answer.rrset else []
        except dns.resolver.NXDOMAIN:
            raise ValueError(f"The domain {name} does not exist.") from None
        except (dns.resolver.NoAnswer, dns.resolver.NoNameservers, dns.exception.Timeout) as exc:
            records[record_type] = []
            errors[record_type] = type(exc).__name__
    return {
        "domain": name,
        "records": records,
        "lookup_errors": errors,
        "record_types_checked": list(_RECORD_TYPES),
        "note": "Queries public DNS records through the configured resolver. Missing records are not automatically a security issue.",
    }


def _get_json(url: str, *, user_agent: str) -> object:
    request = Request(url, headers={
        "Accept": "application/json",
        "User-Agent": user_agent,
    })
    try:
        with urlopen(request, timeout=8) as response:
            if response.status != 200:
                raise ValueError(f"Service returned HTTP {response.status}.")
            payload = response.read(1_500_001)
    except HTTPError as exc:
        raise ValueError(f"Public data service returned HTTP {exc.code}.") from exc
    except (URLError, OSError, TimeoutError) as exc:
        raise ValueError(f"Could not reach the public data service: {exc}") from exc
    if len(payload) > 1_500_000:
        raise ValueError("The response was larger than the allowed 1.5 MB limit.")
    try:
        return json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("The public data service returned invalid JSON.") from exc


def domain_registration(domain: str | None = None, **_: object) -> dict[str, object]:
    """Retrieve public domain registration metadata from the RDAP aggregator."""
    name = _normalise_domain(domain)
    data = _get_json(
        f"https://rdap.org/domain/{quote(name, safe='.-')}",
        user_agent="PhantomSec-DomainResearch/1.0",
    )
    if not isinstance(data, dict):
        raise ValueError("The RDAP service returned an unexpected response.")
    events = [
        {"action": event.get("eventAction"), "date": event.get("eventDate")}
        for event in data.get("events", [])
        if isinstance(event, dict)
    ]
    nameservers = [
        item.get("ldhName") for item in data.get("nameservers", [])
        if isinstance(item, dict) and item.get("ldhName")
    ]
    statuses = data.get("status", [])
    return {
        "domain": name,
        "handle": data.get("handle"),
        "status": statuses if isinstance(statuses, list) else [],
        "events": events,
        "nameservers": nameservers,
        "rdap_conformance": data.get("rdapConformance", []),
        "source": "rdap.org",
        "note": "Uses public registration data. Registrant contact details may be redacted or unavailable.",
    }


def certificate_transparency_search(domain: str | None = None, **_: object) -> dict[str, object]:
    """Search public Certificate Transparency entries for a domain and its subdomains."""
    name = _normalise_domain(domain)
    data = _get_json(
        f"https://crt.sh/?q={quote('%.' + name, safe='.*-')}&output=json",
        user_agent="PhantomSec-CertificateResearch/1.0",
    )
    if not isinstance(data, list):
        raise ValueError("The certificate transparency service returned an unexpected response.")
    unique: dict[tuple[object, object], dict[str, object]] = {}
    for item in data[:5000]:
        if not isinstance(item, dict):
            continue
        key = (item.get("id"), item.get("serial_number"))
        unique[key] = {
            "id": item.get("id"),
            "common_name": item.get("common_name"),
            "name_value": item.get("name_value"),
            "issuer": item.get("issuer_name"),
            "not_before": item.get("not_before"),
            "not_after": item.get("not_after"),
        }
    entries = list(unique.values())
    return {
        "domain": name,
        "entries_returned": len(data),
        "unique_certificates": len(entries),
        "certificates": entries[:100],
        "truncated": len(entries) > 100 or len(data) > 5000,
        "source": "crt.sh (public Certificate Transparency logs)",
        "note": "Certificate issuance records are public transparency data. A listed certificate does not prove that a hostname is currently active or trustworthy.",
    }



def _assess_spf(records: list[str]) -> dict[str, object]:
    """Summarise SPF TXT record count and its terminal all mechanism."""
    if not records:
        return {"status": "missing", "record_count": 0, "all_mechanism": None,
                "assessment": "No SPF record was found."}
    if len(records) != 1:
        return {"status": "multiple", "record_count": len(records), "all_mechanism": None,
                "assessment": "Multiple SPF records were found; publish one SPF record per domain."}
    mechanisms = [part.lower() for part in records[0].split()]
    terminal = next((part for part in reversed(mechanisms)
                     if part in {"-all", "~all", "?all", "+all", "all"}), None)
    descriptions = {
        "-all": "The record ends with a hard-fail policy.",
        "~all": "The record ends with a soft-fail policy.",
        "?all": "The record ends with a neutral policy.",
        "+all": "The record explicitly permits all senders and is overly permissive.",
        "all": "The record uses an unqualified all mechanism.",
    }
    return {
        "status": "configured",
        "record_count": 1,
        "all_mechanism": terminal,
        "assessment": descriptions.get(terminal, "No terminal all mechanism was found."),
    }


def _assess_dmarc(records: list[str]) -> dict[str, object]:
    """Summarise DMARC policy without exposing reporting mailbox addresses."""
    if not records:
        return {"status": "missing", "record_count": 0, "policy": None,
                "assessment": "No DMARC record was found."}
    if len(records) != 1:
        return {"status": "multiple", "record_count": len(records), "policy": None,
                "assessment": "Multiple DMARC records were found; publish one DMARC record."}
    tags = {}
    for part in records[0].split(";"):
        if "=" in part:
            key, value = part.split("=", 1)
            tags[key.strip().lower()] = value.strip().lower()
    policy = tags.get("p")
    descriptions = {
        "none": "Monitoring policy only; messages are not requested to be quarantined or rejected.",
        "quarantine": "The policy requests suspicious messages to be quarantined.",
        "reject": "The policy requests failing messages to be rejected.",
    }
    if tags.get("v") != "dmarc1" or policy not in descriptions:
        return {"status": "invalid", "record_count": 1, "policy": policy,
                "assessment": "The DMARC record is missing a valid version or policy tag."}
    return {"status": "configured", "record_count": 1, "policy": policy,
            "assessment": descriptions[policy]}


def email_domain_posture(domain: str | None = None, **_: object) -> dict[str, object]:
    """Check public MX, SPF, and DMARC DNS configuration for an email domain."""
    name = _normalise_domain(domain)
    resolver = dns.resolver.Resolver()
    resolver.timeout = 3
    resolver.lifetime = 5

    def query_txt(owner: str) -> list[str]:
        try:
            answer = resolver.resolve(owner, "TXT", raise_on_no_answer=False)
            if not answer.rrset:
                return []
            values = []
            for item in answer:
                parts = getattr(item, "strings", ())
                if parts:
                    values.append(b"".join(parts).decode("utf-8", "replace"))
                else:
                    values.append(item.to_text().strip('"'))
            return values
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer,
                dns.resolver.NoNameservers, dns.exception.Timeout):
            return []

    try:
        mx_answer = resolver.resolve(name, "MX", raise_on_no_answer=False)
        mx_records = [item.to_text() for item in mx_answer] if mx_answer.rrset else []
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer,
            dns.resolver.NoNameservers, dns.exception.Timeout):
        mx_records = []

    txt_records = query_txt(name)
    dmarc_records = query_txt(f"_dmarc.{name}")
    spf = _assess_spf([record for record in txt_records
                       if record.strip().lower().startswith("v=spf1")])
    dmarc = _assess_dmarc([record for record in dmarc_records
                           if record.strip().lower().startswith("v=dmarc1")])
    recommendations = []
    if spf["status"] == "missing":
        recommendations.append("Add an SPF record if this domain sends email.")
    elif spf["status"] == "multiple":
        recommendations.append("Combine SPF rules into a single SPF record.")
    elif spf["all_mechanism"] in {"+all", "all", "?all"}:
        recommendations.append("Review the SPF all mechanism; the current policy is permissive or neutral.")
    if dmarc["status"] == "missing":
        recommendations.append("Add a DMARC record and begin with a policy appropriate to your mail setup.")
    elif dmarc["status"] in {"multiple", "invalid"}:
        recommendations.append("Correct the DMARC record so there is exactly one valid policy.")
    elif dmarc["policy"] == "none":
        recommendations.append("Review DMARC reports before considering a stricter enforcement policy.")
    if not mx_records:
        recommendations.append("No MX record was found; confirm whether this domain is intended to receive email.")
    return {
        "domain": name,
        "mx_records": mx_records,
        "spf": spf,
        "dmarc": dmarc,
        "recommendations": recommendations,
        "source": "Public DNS records",
        "note": "This is a DNS configuration snapshot, not a mail-delivery test or a guarantee against spoofing. DNS answers may be cached or delayed.",
    }



def ip_registration_lookup(address: str | None = None, **_: object) -> dict[str, object]:
    """Retrieve public RDAP network metadata for a globally routable IP address."""
    if not address:
        raise ValueError("Provide --address with a public IP address.")
    try:
        ip = ipaddress.ip_address(address.strip())
    except ValueError as exc:
        raise ValueError("Enter a valid IPv4 or IPv6 address.") from exc
    if not ip.is_global:
        raise ValueError("Only globally routable public IP addresses can be queried.")
    data = _get_json(
        f"https://rdap.org/ip/{quote(str(ip), safe=':')}",
        user_agent="PhantomSec-IPResearch/1.0",
    )
    if not isinstance(data, dict):
        raise ValueError("The RDAP service returned an unexpected response.")
    events = [
        {"action": event.get("eventAction"), "date": event.get("eventDate")}
        for event in data.get("events", [])
        if isinstance(event, dict)
    ]
    entities = []
    for entity in data.get("entities", []):
        if isinstance(entity, dict):
            roles = entity.get("roles", [])
            entities.append({"roles": roles if isinstance(roles, list) else []})
    return {
        "address": str(ip),
        "network_name": data.get("name"),
        "handle": data.get("handle"),
        "start_address": data.get("startAddress"),
        "end_address": data.get("endAddress"),
        "ip_version": data.get("ipVersion"),
        "country": data.get("country"),
        "network_type": data.get("type"),
        "status": data.get("status", []),
        "events": events,
        "entity_roles": entities,
        "source": "rdap.org",
        "note": "Public IP allocation metadata only. This does not identify a person, device, or exact location.",
    }


def discover_subdomains(domain: str | None = None, **_: object) -> dict[str, object]:
    """Collect hostnames visible in public Certificate Transparency logs."""
    name = _normalise_domain(domain)
    data = _get_json(
        f"https://crt.sh/?q={quote('%.' + name, safe='.*-')}&output=json",
        user_agent="PhantomSec-SubdomainResearch/1.0",
    )
    if not isinstance(data, list):
        raise ValueError("The certificate transparency service returned an unexpected response.")
    hosts: set[str] = set()
    for item in data[:10000]:
        if not isinstance(item, dict):
            continue
        for raw_name in str(item.get("name_value") or "").splitlines():
            host = raw_name.strip().lower().rstrip(".")
            if host.startswith("*."):
                host = host[2:]
            try:
                host = host.encode("idna").decode("ascii")
            except UnicodeError:
                continue
            if host == name or host.endswith("." + name):
                hosts.add(host)
    results = sorted(hosts)
    return {
        "domain": name,
        "hostnames_found": len(results),
        "hostnames": results[:500],
        "truncated": len(results) > 500 or len(data) > 10000,
        "source": "crt.sh (public Certificate Transparency logs)",
        "method": "passive collection; no host probing or port scanning",
        "note": "A certificate entry does not prove a hostname is active, owned by the same party today, or safe to visit.",
    }



def inspect_dnssec_records(domain: str | None = None, **_: object) -> dict[str, object]:
    """Report public DNSSEC record visibility without claiming cryptographic validation."""
    name = _normalise_domain(domain)
    resolver = dns.resolver.Resolver()
    resolver.timeout = 3
    resolver.lifetime = 5
    try:
        resolver.use_edns(edns=0, ednsflags=dns.flags.DO, payload=1232)
    except (AttributeError, ValueError):
        pass

    counts: dict[str, int | None] = {}
    errors: dict[str, str] = {}
    for record_type in ("DNSKEY", "DS", "RRSIG"):
        try:
            answer = resolver.resolve(name, record_type, raise_on_no_answer=False)
            counts[record_type] = len(answer) if answer.rrset else 0
        except dns.resolver.NXDOMAIN:
            raise ValueError(f"The domain {name} does not exist.") from None
        except (dns.resolver.NoAnswer, dns.resolver.NoNameservers,
                dns.exception.Timeout, OSError) as exc:
            counts[record_type] = None
            errors[record_type] = type(exc).__name__

    visible = [record_type for record_type, count in counts.items() if count]
    status = "incomplete" if errors else "records-visible" if visible else "no-records-visible"
    return {
        "domain": name,
        "record_counts": counts,
        "visible_record_types": visible,
        "status": status,
        "lookup_errors": errors,
        "source": "public DNS via configured resolver",
        "note": (
            "This is a DNSSEC record-visibility check only. It does not perform "
            "full cryptographic chain validation; visible records do not prove "
            "that DNSSEC validation succeeds."
        ),
    }


def lookup_asn(address: str | None = None, **_: object) -> dict[str, object]:
    """Look up public ASN and announced prefix metadata for a global IP address."""
    if not address:
        raise ValueError("Provide --address with a public IP address.")
    try:
        ip = ipaddress.ip_address(address.strip())
    except ValueError as exc:
        raise ValueError("Enter a valid IPv4 or IPv6 address.") from exc
    if not ip.is_global:
        raise ValueError("Only globally routable public IP addresses can be queried.")

    response = _get_json(
        "https://stat.ripe.net/data/network-info/data.json?"
        f"resource={quote(str(ip), safe=':')}",
        user_agent="PhantomSec-ASNResearch/1.0",
    )
    if not isinstance(response, dict) or not isinstance(response.get("data"), dict):
        raise ValueError("The public ASN service returned an unexpected response.")
    data = response["data"]
    raw_asns = data.get("asns", [])
    asns = [str(value) for value in raw_asns if isinstance(value, (str, int))]
    prefix = data.get("prefix")
    if not asns and not prefix:
        raise ValueError("No ASN or announced-prefix information was returned for this address.")
    return {
        "address": str(ip),
        "asns": asns,
        "announced_prefix": prefix,
        "source": "RIPEstat network-info",
        "note": (
            "Public routing metadata only. ASN and prefix data describe network "
            "announcements, not a person, device, or exact physical location."
        ),
    }
