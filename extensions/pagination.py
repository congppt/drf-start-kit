from collections import OrderedDict

from rest_framework.pagination import CursorPagination, LimitOffsetPagination, PageNumberPagination
from rest_framework.response import Response

__CACHE = {}


def limit_offset_class(maximum_limit: int | None):
    """
    Create a custom limit offset pagination class with a maximum limit.
    Arguments:
        maximum_limit: The maximum limit for the pagination.
        If None, there is no maximum limit.`
    Returns:
        A custom limit offset pagination class.
    """
    class_name = f"Max{maximum_limit}LimitOffsetPagination"
    if class_name in __CACHE:
        return __CACHE[class_name]

    class CustomLimitOffsetPagination(LimitOffsetPagination):
        max_limit = maximum_limit

    CustomLimitOffsetPagination.__name__ = class_name
    CustomLimitOffsetPagination.__qualname__ = class_name
    __CACHE[class_name] = CustomLimitOffsetPagination
    return CustomLimitOffsetPagination

Max100LimitOffsetPagination = limit_offset_class(100)

class FullDataLimitOffsetPagination(LimitOffsetPagination):
    """
    Full queryset, still LimitOffset envelope.

    Ignores client `limit`/`offset`. Response shape matches LimitOffset:
    `{ count, next, previous, results }` with `next`/`previous` always null.
    """

    def paginate_queryset(self, queryset, request, view=None):
        self.request = request
        self.offset = 0
        self.count = self.get_count(queryset)
        self.limit = self.count
        return list(queryset)

    def get_paginated_response(self, data):
        return Response(
            OrderedDict(
                [
                    ("count", self.count),
                    ("next", None),
                    ("previous", None),
                    ("results", data),
                ]
            )
        )