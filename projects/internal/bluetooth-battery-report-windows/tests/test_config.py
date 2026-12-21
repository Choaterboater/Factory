"""AC19: configuration rules."""

from pathlib import Path

import pytest

from btbattery.cli import main
from btbattery.config import PASSWORD_ENV, ConfigError, apply_overrides, load_config

FIXTURE = str(Path(__file__).parent / "fixtures" / "three_devices.json")


def write(tmp_path, text):
    p = tmp_path / "config.toml"
    p.write_text(text, encoding="utf-8")
    return p


def test_ac19_password_in_toml_is_error(tmp_path, capsys):
    p = write(tmp_path, '[mqtt]\nhost = "h"\npassword = "x"\n')
    with pytest.raises(ConfigError, match=PASSWORD_ENV):
        load_config(p)
    rc = main(["publish", "--config", str(p), "--fake-devices", FIXTURE])
    assert rc == 2
    assert "BTBATTERY_MQTT_PASSWORD" in capsys.readouterr().err


def test_ac19_unknown_key_is_named(tmp_path, capsys):
    p = write(tmp_path, '[agent]\nfoo = 1\n')
    rc = main(["publish", "--dry-run", "--config", str(p), "--fake-devices", FIXTURE])
    assert rc == 2
    assert "foo" in capsys.readouterr().err
    with pytest.raises(ConfigError, match="foo"):
        load_config(write(tmp_path, "foo = 1\n"))


@pytest.mark.parametrize("key", ["poll_s", "heartbeat_s", "stale_after_s"])
@pytest.mark.parametrize("value", ["0", "-5", "1.5", '"60"', "true"])
def test_ac19_intervals_must_be_positive_ints(tmp_path, key, value):
    p = write(tmp_path, f"[agent]\n{key} = {value}\n")
    with pytest.raises(ConfigError, match=key):
        load_config(p)


def test_ac19_poll_s_zero_exits_2(tmp_path):
    p = write(tmp_path, "[agent]\npoll_s = 0\n")
    assert main(["run", "--dry-run", "--config", str(p), "--fake-devices", FIXTURE]) == 2


def test_ac19_cli_host_overrides_toml(tmp_path):
    p = write(tmp_path, '[mqtt]\nhost = "from-file"\nport = 1884\n')
    cfg = load_config(p)
    assert cfg.mqtt.host == "from-file"
    apply_overrides(cfg, host="from-cli", port=None)
    assert cfg.mqtt.host == "from-cli" and cfg.mqtt.port == 1884


def test_ac19_host_required(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))  # no default config file
    assert main(["publish", "--fake-devices", FIXTURE]) == 2
    assert "--host is required" in capsys.readouterr().err
    assert main(["run", "--fake-devices", FIXTURE]) == 2


def test_password_only_from_env(tmp_path):
    p = write(tmp_path, '[mqtt]\nhost = "h"\nusername = "u"\n')
    assert load_config(p, env={PASSWORD_ENV: "s3cret"}).mqtt.password == "s3cret"
    assert load_config(p, env={}).mqtt.password is None


def test_default_config_path_used_when_present(tmp_path, monkeypatch):
    d = tmp_path / "btbattery"
    d.mkdir()
    (d / "config.toml").write_text('[agent]\nnode_id = "From-File"\n', encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert load_config().agent.node_id == "from_file"


def test_full_config_round_trip(tmp_path):
    p = write(tmp_path, """
[mqtt]
host = "b"
port = 8883
username = "u"
client_id = "c"
tls = true

[agent]
node_id = "n"
base_topic = "bt"
poll_s = 30
poll_s_on_battery = 600
heartbeat_s = 120
stale_after_s = 7200
discovery_prefix = "ha"
""")
    cfg = load_config(p, env={})
    assert (cfg.mqtt.port, cfg.mqtt.tls, cfg.agent.poll_s_on_battery, cfg.agent.discovery_prefix) == (
        8883, True, 600, "ha")


def test_invalid_toml(tmp_path):
    with pytest.raises(ConfigError, match="invalid TOML"):
        load_config(write(tmp_path, "[mqtt\n"))
