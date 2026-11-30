from phantom_sec.domain_checks import _assess_dmarc, _assess_spf, _normalise_domain


def test_domain_normalisation_accepts_case_and_trailing_dot():
    assert _normalise_domain("Example.COM.") == "example.com"


def test_domain_normalisation_rejects_url():
    try:
        _normalise_domain("https://example.com")
    except ValueError as exc:
        assert "valid public domain" in str(exc)
    else:
        raise AssertionError("Expected ValueError")


def test_domain_normalisation_rejects_single_label():
    try:
        _normalise_domain("localhost")
    except ValueError as exc:
        assert "valid public domain" in str(exc)
    else:
        raise AssertionError("Expected ValueError")


def test_spf_assessment_detects_hard_fail_policy():
    result = _assess_spf(["v=spf1 include:mail.example -all"])
    assert result["status"] == "configured"
    assert result["all_mechanism"] == "-all"


def test_spf_assessment_flags_multiple_records():
    result = _assess_spf(["v=spf1 -all", "v=spf1 ~all"])
    assert result["status"] == "multiple"


def test_spf_assessment_flags_permissive_all():
    result = _assess_spf(["v=spf1 +all"])
    assert result["all_mechanism"] == "+all"


def test_dmarc_assessment_reads_policy():
    result = _assess_dmarc(["v=DMARC1; p=reject; pct=100"])
    assert result["status"] == "configured"
    assert result["policy"] == "reject"


def test_dmarc_assessment_flags_monitoring_policy():
    result = _assess_dmarc(["v=DMARC1; p=none"])
    assert result["policy"] == "none"


def test_dmarc_assessment_rejects_invalid_policy():
    result = _assess_dmarc(["v=DMARC1; p=unknown"])
    assert result["status"] == "invalid"


def test_email_posture_tool_is_registered():
    from phantom_sec.modules import get_modules

    assert "domain.email-posture" in {item.module_id for item in get_modules()}


def test_ip_rdap_rejects_private_addresses():
    from phantom_sec.domain_checks import ip_registration_lookup

    try:
        ip_registration_lookup(address="192.168.1.1")
    except ValueError as exc:
        assert "globally routable" in str(exc)
    else:
        raise AssertionError("Expected private address to be rejected")


def test_ip_rdap_returns_only_public_network_metadata(monkeypatch):
    from phantom_sec import domain_checks

    monkeypatch.setattr(domain_checks, "_get_json", lambda *args, **kwargs: {
        "name": "Example Network",
        "handle": "NET-EXAMPLE",
        "startAddress": "8.8.8.0",
        "endAddress": "8.8.8.255",
        "ipVersion": "v4",
        "country": "US",
        "entities": [{"roles": ["registrant"], "vcardArray": ["private contact"]}],
    })
    result = domain_checks.ip_registration_lookup(address="8.8.8.8")
    assert result["network_name"] == "Example Network"
    assert result["country"] == "US"
    assert "vcardArray" not in str(result)


def test_subdomain_discovery_only_returns_in_scope_names(monkeypatch):
    from phantom_sec import domain_checks

    monkeypatch.setattr(domain_checks, "_get_json", lambda *args, **kwargs: [
        {"name_value": "www.example.com\n*.mail.example.com"},
        {"name_value": "notexample.com\\nother.test"},
    ])
    result = domain_checks.discover_subdomains(domain="example.com")
    assert result["hostnames"] == ["mail.example.com", "www.example.com"]



def test_dnssec_record_check_reports_visibility_without_claiming_validation(monkeypatch):
    from phantom_sec import domain_checks

    class FakeAnswer:
        rrset = object()

        def __len__(self):
            return 2

    class FakeResolver:
        timeout = 0
        lifetime = 0

        def use_edns(self, **kwargs):
            return None

        def resolve(self, *args, **kwargs):
            return FakeAnswer()

    monkeypatch.setattr(domain_checks.dns.resolver, "Resolver", FakeResolver)
    result = domain_checks.inspect_dnssec_records(domain="example.com")
    assert result["status"] == "records-visible"
    assert result["visible_record_types"] == ["DNSKEY", "DS", "RRSIG"]
    assert "does not perform full cryptographic chain validation" in result["note"]


def test_asn_lookup_rejects_private_ip():
    from phantom_sec.domain_checks import lookup_asn

    with pytest.raises(ValueError, match="globally routable"):
        lookup_asn(address="192.168.1.1")


def test_asn_lookup_returns_public_routing_metadata(monkeypatch):
    from phantom_sec import domain_checks

    monkeypatch.setattr(domain_checks, "_get_json", lambda *args, **kwargs: {
        "data": {"asns": [15169], "prefix": "8.8.8.0/24"}
    })
    result = domain_checks.lookup_asn(address="8.8.8.8")
    assert result["asns"] == ["15169"]
    assert result["announced_prefix"] == "8.8.8.0/24"
    assert "physical location" in result["note"]
