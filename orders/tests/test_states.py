"""Контракт статусов покупательского заказа и заказов поставщиков."""

from itertools import permutations

from django.test import SimpleTestCase

from orders import states
from orders.states import (
    OrderStatus,
    SupplierOrderStatus,
    can_cancel_supplier_order,
)


# Коды из задания задаём независимо от проверяемых перечислений.
# При добавлении статуса нужно дополнить и матрицу переходов.
COMMON_CODES = frozenset(
    {"new", "confirmed", "assembled", "sent", "delivered", "canceled"}
)


class OrderStatusTests(SimpleTestCase):
    """Проверки кодов, сохраняемых в заказах."""

    def test_order_supports_required_codes(self):
        """Заказ покупателя поддерживает корзину и основные статусы из ТЗ."""
        for code in sorted(COMMON_CODES | {"basket"}):
            with self.subTest(code=code):
                self.assertEqual(OrderStatus(code).value, code)

    def test_supplier_order_supports_required_codes(self):
        """Заказ поставщика поддерживает основные этапы выполнения заказа."""
        for code in sorted(COMMON_CODES):
            with self.subTest(code=code):
                self.assertEqual(SupplierOrderStatus(code).value, code)

    def test_initial_codes_are_stable(self):
        """Начальные статусы из фабрик соответствуют ожидаемым кодам."""
        self.assertEqual(OrderStatus.BASKET.value, "basket")
        self.assertEqual(OrderStatus.NEW.value, "new")
        self.assertEqual(SupplierOrderStatus.NEW.value, "new")

    def test_supplier_order_has_no_basket(self):
        """Корзина существует только на стороне покупателя."""
        with self.assertRaises(ValueError):
            SupplierOrderStatus("basket")

    def test_invalid_status_codes_are_rejected(self):
        """Перечисления отклоняют пустой и неизвестный коды."""
        for status_type in (OrderStatus, SupplierOrderStatus):
            for code in ("", "__invalid_status__"):
                with self.subTest(enum=status_type.__name__, code=code):
                    with self.assertRaises(ValueError):
                        status_type(code)


class SupplierOrderCancellationTests(SimpleTestCase):
    """Граничные случаи отмены заказа поставщика."""

    def test_new_supplier_order_can_be_canceled(self):
        """Новый заказ поставщика допускает отмену."""
        self.assertIs(can_cancel_supplier_order(SupplierOrderStatus.NEW), True)

    def test_delivered_supplier_order_cannot_be_canceled(self):
        """Доставленный заказ поставщика отменять нельзя."""
        status = SupplierOrderStatus("delivered")
        self.assertIs(can_cancel_supplier_order(status), False)

    def test_canceled_supplier_order_cannot_be_canceled_again(self):
        """Уже отменённый заказ не допускает повторной отмены."""
        status = SupplierOrderStatus("canceled")
        self.assertIs(can_cancel_supplier_order(status), False)


# Ожидаемые переходы задаём независимо от таблиц orders.states.
SUPPLIER_ROUTES = {
    "new": {"confirmed", "canceled"},
    "confirmed": {"assembled", "canceled"},
    "assembled": {"sent", "canceled"},
    "sent": {"delivered"},
    "delivered": set(),
    "canceled": set(),
}
ORDER_ROUTES = {"basket": {"new"}, **SUPPLIER_ROUTES}
FINAL_CODES = {"delivered", "canceled"}
CANCELABLE_CODES = {"new", "confirmed", "assembled"}


class TransitionTests(SimpleTestCase):
    """Разрешённые и запрещённые прямые переходы."""

    def check_matrix(self, enum, routes, table, get_allowed, can_move):
        self.assertEqual(set(enum.values), set(routes))
        self.assertEqual(set(table), set(routes))
        for source, targets in routes.items():
            with self.subTest(source=source):
                self.assertEqual(table[enum(source)], targets)
                self.assertEqual(get_allowed(source), targets)
                self.assertEqual(get_allowed(enum(source)), targets)
            for target in routes:
                with self.subTest(source=source, target=target):
                    expected = target in targets
                    self.assertIs(can_move(source, target), expected)
                    self.assertIs(can_move(enum(source), enum(target)), expected)

    def test_order_matrix(self):
        """Все пары статусов покупателя, включая переход в себя."""
        self.check_matrix(
            OrderStatus,
            ORDER_ROUTES,
            states.ALLOWED_ORDER_TRANSITIONS,
            states.get_allowed_order_transitions,
            states.can_transition_order_status,
        )

    def test_supplier_matrix(self):
        """Все пары статусов поставщика, включая переход в себя."""
        self.check_matrix(
            SupplierOrderStatus,
            SUPPLIER_ROUTES,
            states.ALLOWED_SUPPLIER_ORDER_TRANSITIONS,
            states.get_allowed_supplier_order_transitions,
            states.can_transition_supplier_order_status,
        )

    def test_final_statuses(self):
        """Конечны только доставка и отмена."""
        self.assertEqual(states.FINAL_ORDER_STATUSES, FINAL_CODES)
        self.assertEqual(states.FINAL_SUPPLIER_ORDER_STATUSES, FINAL_CODES)
        for code in ORDER_ROUTES:
            with self.subTest(code=code):
                expected = code in FINAL_CODES
                self.assertIs(states.is_final_order_status(code), expected)
                self.assertIs(states.is_final_supplier_order_status(code), expected)

    def test_cancelable_statuses(self):
        """Проверка отмены по одному статусу, без агрегации."""
        self.assertEqual(states.CANCELABLE_ORDER_STATUSES, CANCELABLE_CODES)
        self.assertEqual(states.CANCELABLE_SUPPLIER_ORDER_STATUSES, CANCELABLE_CODES)
        for code in ORDER_ROUTES:
            with self.subTest(code=code):
                expected = code in CANCELABLE_CODES
                self.assertIs(states.can_cancel_order(code), expected)
                self.assertIs(can_cancel_supplier_order(code), expected)

    def test_unknown_codes(self):
        """Неизвестный код не даёт прав на переход или отмену."""
        for code in ("", "unknown", "NEW", " new "):
            with self.subTest(code=code):
                for get_allowed in (
                    states.get_allowed_order_transitions,
                    states.get_allowed_supplier_order_transitions,
                ):
                    result = get_allowed(code)
                    self.assertIsInstance(result, frozenset)
                    self.assertFalse(result)
                for can_move in (
                    states.can_transition_order_status,
                    states.can_transition_supplier_order_status,
                ):
                    self.assertIs(can_move(code, "confirmed"), False)
                    self.assertIs(can_move("new", code), False)
                for predicate in (
                    states.is_final_order_status,
                    states.is_final_supplier_order_status,
                    states.can_cancel_order,
                    can_cancel_supplier_order,
                ):
                    self.assertIs(predicate(code), False)

    def test_supplier_basket_has_no_transitions(self):
        allowed = states.get_allowed_supplier_order_transitions("basket")
        self.assertEqual(allowed, frozenset())
        for code in SUPPLIER_ROUTES:
            with self.subTest(code=code):
                move = states.can_transition_supplier_order_status
                self.assertIs(move("basket", code), False)
                self.assertIs(move(code, "basket"), False)


class StateCollectionTests(SimpleTestCase):
    """Таблицы и вложенные наборы защищены от изменения."""

    def test_read_only_tables(self):
        for table in (
            states.ALLOWED_ORDER_TRANSITIONS,
            states.ALLOWED_SUPPLIER_ORDER_TRANSITIONS,
        ):
            with self.subTest(status_type=type(next(iter(table))).__name__):
                with self.assertRaises(TypeError):
                    table["new"] = table["new"]
                for targets in table.values():
                    self.assertIsInstance(targets, frozenset)

    def test_frozen_status_sets(self):
        for collection in (
            states.FINAL_ORDER_STATUSES,
            states.FINAL_SUPPLIER_ORDER_STATUSES,
            states.CANCELABLE_ORDER_STATUSES,
            states.CANCELABLE_SUPPLIER_ORDER_STATUSES,
        ):
            self.assertIsInstance(collection, frozenset)

    def test_progress_order(self):
        self.assertEqual(
            states.SUPPLIER_ORDER_PROGRESS,
            ("new", "confirmed", "assembled", "sent", "delivered"),
        )


class OrderStatusSummaryTests(SimpleTestCase):
    """Итоговый статус и оба признака отмены проверяем вместе."""

    def check_summary(self, codes, expected, partial, cancel_all):
        result = states.summarize_supplier_order_statuses(codes)
        self.assertIsInstance(result, states.OrderStatusSummary)
        self.assertIs(result.status, OrderStatus(expected))
        self.assertIs(result.is_partially_canceled, partial)
        self.assertIs(result.can_cancel_all, cancel_all)

    def test_single_supplier(self):
        for code in SUPPLIER_ROUTES:
            with self.subTest(code=code):
                self.check_summary([code], code, False, code in CANCELABLE_CODES)

    def test_equal_statuses(self):
        for code in SUPPLIER_ROUTES:
            with self.subTest(code=code):
                self.check_summary([code] * 3, code, False, code in CANCELABLE_CODES)

    def test_least_advanced_active_status(self):
        for codes, expected, cancel_all in (
            (("confirmed", "assembled", "new"), "new", True),
            (("assembled", "confirmed"), "confirmed", True),
            (("delivered", "assembled"), "assembled", False),
            (("sent", "delivered"), "sent", False),
        ):
            with self.subTest(codes=codes):
                self.check_summary(codes, expected, False, cancel_all)

    def test_advanced_supplier_blocks_full_cancellation(self):
        self.assertIs(states.can_cancel_order("new"), True)
        for advanced in ("sent", "delivered"):
            with self.subTest(advanced=advanced):
                self.check_summary(["new", advanced], "new", False, False)

    def test_partial_cancellation(self):
        self.check_summary(["canceled", "confirmed"], "confirmed", True, True)
        codes = ["assembled", "canceled", "canceled"]
        self.check_summary(codes, "assembled", True, True)
        self.check_summary(["canceled", "delivered"], "delivered", True, False)

    def test_all_canceled(self):
        self.check_summary(["canceled", "canceled"], "canceled", False, False)

    def test_input_order_does_not_matter(self):
        for codes in permutations(("confirmed", "sent", "canceled")):
            with self.subTest(codes=codes):
                self.check_summary(codes, "confirmed", True, False)

    def test_one_shot_iterable_and_mixed_input(self):
        codes = (SupplierOrderStatus.CONFIRMED, "assembled", "canceled")
        self.check_summary(iter(codes), "confirmed", True, True)

    def test_empty_input(self):
        for codes in ([], iter(())):
            with self.assertRaises(ValueError):
                states.summarize_supplier_order_statuses(codes)

    def test_invalid_code_among_valid_codes(self):
        for code in ("basket", "", "unknown", "NEW", " sent "):
            with self.subTest(code=code):
                with self.assertRaises(ValueError):
                    states.summarize_supplier_order_statuses(["new", code])
