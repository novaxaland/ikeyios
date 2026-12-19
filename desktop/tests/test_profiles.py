import json

import pytest

from iphone_bridge.profile import BUILTIN_DIR, Profile, ProfileError, load_profile, save_profile


@pytest.mark.parametrize("path", sorted(BUILTIN_DIR.glob("*.json")), ids=lambda p: p.stem)
def test_builtin_profiles_are_valid(path):
    prof = load_profile(path)
    assert prof.name
    # round trip through JSON keeps everything
    again = Profile.from_dict(json.loads(json.dumps(prof.to_dict())))
    assert again == prof


def test_key_names_are_normalised():
    p = Profile.from_dict({"name": "t", "buttons": {"space": "a", "lmb": "rt"}})
    assert p.buttons == {"Space": "A", "MouseLeft": "RT"}


def test_bad_profile_reports_every_problem():
    with pytest.raises(ProfileError) as e:
        Profile.from_dict({"name": "bad", "mode": "nope", "buttons": {"Space": "ZZ", "NotAKey": "A"},
                           "taps": [{"key": "E", "x": 2, "y": 0.5}]})
    msg = str(e.value)
    assert "unknown mode" in msg and "ZZ" in msg and "NotAKey" in msg and "0..1" in msg


def test_hotkey_cannot_be_mapped():
    with pytest.raises(ProfileError):
        Profile.from_dict({"name": "t", "buttons": {"F8": "A"}})


def test_save_and_load(tmp_path):
    p = Profile.from_dict({"name": "Mine", "buttons": {"J": "Y"}})
    path = save_profile(p, tmp_path / "mine.json")
    assert load_profile(path) == p
