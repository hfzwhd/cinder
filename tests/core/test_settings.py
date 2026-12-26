import pytest

from cinder.core.settings import dns_settings, is_hostname


@pytest.mark.parametrize("host", ["dns.example.com", "abc123.dns.example.io", "a-b.io"])
def test_host_names(host):
    assert is_hostname(host)


@pytest.mark.parametrize(
    "host",
    [
        *("", "localhost", "1.1.1.1", "https://dns.example.com", "dns.example.com."),
        *("-a.com", "a-.com", "a..com", "a b.com", "a.com;reboot", "a.com\n"),
        "a" * 64 + ".com",
    ],
)
def test_not_host_names(host):
    assert not is_hostname(host)
    with pytest.raises(ValueError, match="not a host name"):
        dns_settings(host)


def test_automatic():
    assert dns_settings(None) == {"private_dns_mode": "opportunistic"}
