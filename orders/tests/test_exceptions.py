from inspect import isclass

from orders import exceptions as domain_exceptions


def get_domain_exceptions():
    """Возвращает все исключения, объявленные в orders.exceptions."""
    result = []

    for name, exception_class in vars(domain_exceptions).items():
        if name.startswith("_"):
            continue

        if not isclass(exception_class):
            continue

        if exception_class.__module__ != domain_exceptions.__name__:
            continue

        if not issubclass(exception_class, Exception):
            continue

        result.append(exception_class)

    return tuple(result)


def test_all_domain_exceptions_have_required_attributes():
    exceptions = get_domain_exceptions()

    assert exceptions, "Доменные исключения не найдены"

    for exception_class in exceptions:
        assert isinstance(exception_class.code, str)
        assert exception_class.code.strip()

        assert isinstance(exception_class.default_message, str)
        assert exception_class.default_message.strip()


def test_domain_exception_codes_are_unique():
    exceptions = get_domain_exceptions()
    codes = [exception_class.code for exception_class in exceptions]

    assert len(codes) == len(set(codes))


def test_default_exception_message():
    exceptions = get_domain_exceptions()

    for exception_class in exceptions:
        exception = exception_class()

        assert exception.message == exception_class.default_message
        assert exception.args == (exception_class.default_message,)


def test_custom_exception_message():
    exceptions = get_domain_exceptions()
    custom_message = "Тестовое пользовательское сообщение"

    for exception_class in exceptions:
        exception = exception_class(custom_message)

        assert exception.message == custom_message
        assert exception.args == (custom_message,)


def test_basket_error_is_order_error():
    assert issubclass(
        domain_exceptions.BasketError,
        domain_exceptions.OrderError,
    )


def test_supplier_order_error_is_order_error():
    assert issubclass(
        domain_exceptions.SupplierOrderError,
        domain_exceptions.OrderError,
    )


def test_basket_and_supplier_exceptions_have_correct_hierarchy():
    exceptions = get_domain_exceptions()

    basket_exceptions = [
        exception_class
        for exception_class in exceptions
        if issubclass(exception_class, domain_exceptions.BasketError)
    ]

    supplier_exceptions = [
        exception_class
        for exception_class in exceptions
        if issubclass(exception_class, domain_exceptions.SupplierOrderError)
    ]

    assert basket_exceptions, "Исключения корзины не найдены"
    assert supplier_exceptions, "Исключения поставщика не найдены"

    for exception_class in basket_exceptions:
        assert issubclass(exception_class, domain_exceptions.OrderError)

    for exception_class in supplier_exceptions:
        assert issubclass(exception_class, domain_exceptions.OrderError)