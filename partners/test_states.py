from django.test import SimpleTestCase

from .states import (
    PriceImportStateError,
    PriceImportStatus,
    can_transition,
    validate_transition,
)


class PriceImportStatusTests(SimpleTestCase):
    def test_codes(self):
        self.assertEqual(PriceImportStatus.values, ["pending", "running", "succeeded", "failed"])

    def test_all_transitions(self):
        allowed = {
            ("pending", "running"), ("pending", "failed"),
            ("running", "succeeded"), ("running", "failed"),
        }
        for source in PriceImportStatus:
            for target in PriceImportStatus:
                with self.subTest(source=source, target=target):
                    self.assertEqual(can_transition(source, target), (source, target) in allowed)
                    if (source, target) in allowed:
                        validate_transition(source.value, target.value)
                    else:
                        with self.assertRaises(PriceImportStateError):
                            validate_transition(source.value, target.value)

    def test_unknown_codes(self):
        for code in (None, "", "new", "RUNNING"):
            with self.subTest(code=code):
                self.assertFalse(can_transition(code, "running"))
                self.assertFalse(can_transition("running", code))
