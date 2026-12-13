"""Smoke test: verify the offscreen harness can load a real sheet."""
import pytest


def test_loads_test_character(loaded_character):
    c = loaded_character
    assert c.name == 'Test Character'
    assert c.class_name == 'Demo 1, Test 3'
    assert c.stats['MAXHP'] == 25
    assert len(c.abilitylist) > 0
    assert len(c.equiplist) > 0
    assert len(c.featurelist) > 0
    assert len(c.inventorylist) > 0
    # GUI was built
    assert c.gui is not None


def test_blank_character_blank(character):
    c = character
    assert c.name == 'NAME'
    assert c.abilitylist == []
    assert c.equiplist == []


def test_the_suite_cannot_reach_the_network():
    # the conftest _no_network guard is load-bearing: a real request must fail loudly
    # with instructions, not silently consume GitHub's rate limit or go flaky offline
    import requests
    with pytest.raises(AssertionError) as excinfo:
        requests.get('https://api.github.com/repos/AT1555/Py5e/releases/latest', timeout=1)
    assert 'hermetic' in str(excinfo.value)
