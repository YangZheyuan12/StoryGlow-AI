from scripts.verify_delivery import validate_delivery


def test_phase_seven_delivery_package_is_complete() -> None:
    checks = validate_delivery()

    assert len(checks) == 6
