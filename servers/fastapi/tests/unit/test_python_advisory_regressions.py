import pytest


def test_authlib_rejects_unsigned_json_jws_and_preserves_signed_messages():
    from authlib.jose import JsonWebSignature
    from authlib.jose.errors import JoseError

    jws = JsonWebSignature(algorithms=["HS256"])
    key = b"presenton-regression-control-key-32-bytes"
    payload = b'{"sub":"security-control"}'
    signed = jws.serialize_compact({"alg": "HS256"}, payload, key)
    assert jws.deserialize_compact(signed, key)["payload"] == payload
    with pytest.raises(JoseError):
        jws.deserialize_compact(signed, b"different-control-key-with-32-bytes")
    with pytest.raises((JoseError, ValueError)):
        jws.deserialize_json({"payload": "eyJyb2xlIjoiYWRtaW4ifQ", "signatures": []}, key)


def test_authlib_rejects_empty_hmac_keys_and_non_loopback_cleartext_urls():
    from authlib.common.security import is_secure_transport
    from authlib.jose import JsonWebSignature
    from authlib.jose.errors import JoseError

    with pytest.raises((JoseError, ValueError)):
        JsonWebSignature(algorithms=["HS256"]).serialize_compact({"alg": "HS256"}, b"payload", b"")
    assert is_secure_transport("https://provider.example/token")
    assert is_secure_transport("http://localhost:8000/token")
    assert is_secure_transport("http://127.0.0.1:8000/token")
    for url in ("http://localhost:80@external.example/callback", "http://127.0.0.1:80@external.example/callback"):
        assert not is_secure_transport(url)


def test_dns_wks_service_numbers_cannot_exceed_the_port_bitmap():
    import dns.exception
    import dns.rdata

    record = dns.rdata.from_text("IN", "WKS", "10.0.0.1 17 53 65535")
    assert record.address == "10.0.0.1"
    assert record.protocol == 17
    assert len(record.bitmap) == 8192
    assert record.bitmap[-1] & 1

    # One past the valid range is enough to exercise the advisory without
    # allocating the unbounded bitmap requested by a malicious zone file.
    with pytest.raises(dns.exception.SyntaxError):
        dns.rdata.from_text("IN", "WKS", "10.0.0.1 17 65536")


def test_trace_context_rejects_oversized_headers_but_preserves_valid_extensions():
    from opentelemetry import trace
    from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

    propagator = TraceContextTextMapPropagator()
    prefix = "01-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    valid = propagator.extract({"traceparent": f"{prefix}-future-extension"})
    assert trace.get_current_span(valid).get_span_context().is_valid

    oversized = propagator.extract({"traceparent": f"{prefix}-" + "x" * 513})
    assert not trace.get_current_span(oversized).get_span_context().is_valid

    malformed = propagator.extract({"traceparent": f"{prefix}-" + " " * 1024 + "\n!"})
    assert not trace.get_current_span(malformed).get_span_context().is_valid
