class SuperuserOnlyAdminMixin:
    """
    Ограничивает управление объектами в административной панели.

    Просмотр, создание, изменение и удаление объектов доступны
    только активным суперпользователям с правом доступа
    в административную панель Django.
    """

    @staticmethod
    def _can_manage_objects(request):
        """
        Проверяет право управления объектами.
        """
        return (
            request.user.is_active
            and request.user.is_staff
            and request.user.is_superuser
        )

    def has_module_permission(self, request):
        """
        Ограничивает доступ к разделу административной панели.
        """
        return self._can_manage_objects(request)

    def has_view_permission(self, request, obj=None):
        """
        Ограничивает просмотр объектов.
        """
        return self._can_manage_objects(request)

    def has_add_permission(self, request):
        """
        Ограничивает создание объектов.
        """
        return self._can_manage_objects(request)

    def has_change_permission(self, request, obj=None):
        """
        Ограничивает изменение объектов.
        """
        return self._can_manage_objects(request)

    def has_delete_permission(self, request, obj=None):
        """
        Ограничивает удаление объектов.
        """
        return self._can_manage_objects(request)