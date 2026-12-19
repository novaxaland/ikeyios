from iphone_bridge import cli
from iphone_bridge.mirror import MirrorSettings, build_command


def test_mirror_command_low_latency():
    cmd = build_command("uxplay", MirrorSettings(fps=60, fullscreen=True, fixed_ports=True))
    assert cmd[:4] == ["uxplay", "-n", "iPhone Bridge", "-nh"]
    assert "-vsync" in cmd and cmd[cmd.index("-vsync") + 1] == "no"
    assert "-fs" in cmd and "-p" in cmd and "60" in cmd


def test_cli_profiles_and_check(capsys):
    assert cli.main(["profiles"]) == 0
    out = capsys.readouterr().out
    assert "shooter" in out and "INVALID" not in out


def test_cli_mode_dry_run(capsys):
    assert cli.main(["mode", "kbm_ble", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "TX a5 5a 05 01 01" in out


def test_cli_tap_dry_run(capsys, monkeypatch):
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    assert cli.main(["tap", "0.5", "0.5", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "TX a5 5a 08 03" in out and "TX a5 5a 04 07" in out
