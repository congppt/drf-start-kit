from django.http import JsonResponse
from extensions import serializers
from extensions.middlewares import log

from . import registries


@log.whitelist
def liveness(_request):
    return JsonResponse({"success": True})


@log.whitelist
def readiness(_request):
    checks = registries.run_checks()
    healthy = all(value is not False for value in checks.values())
    return JsonResponse(
        {"success": healthy, "checks": checks},
        status=200 if healthy else 503,
    )



def choices(_request):
    """Every registered enum as ``[{value, label, color}]``, labels in the request's language."""
    return JsonResponse(
        {
            key: serializers.BaseChoiceSerializer(members, many=True).data
            for key, members in registered_choices().items()
            for key, members in registries.registered_choices().items()
        }
    )
