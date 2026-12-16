from django.http import JsonResponse
from extensions import serializers
from extensions.middlewares import log

from .health import all_readiness_checks, probe_response, run_checks
from .services import registered_choices


@log.whitelist
def liveness(_request):
    return JsonResponse({"success": True})


@log.whitelist
def readiness(_request):
    checks = run_checks(all_readiness_checks())
    return probe_response(checks)


def choices(_request):
    """Every registered enum as ``[{value, label, color}]``, labels in the request's language."""
    return JsonResponse(
        {
            key: serializers.BaseChoiceSerializer(members, many=True).data
            for key, members in registered_choices().items()
        }
    )
